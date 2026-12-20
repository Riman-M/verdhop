"""Compiled placement kernel (numba) for the sweep.

It follows verdhop.engine.place exactly, task by task in arrival order, for the
online policies: local-only, cloud-only, latency-greedy, carbon-greedy and
drift-plus-penalty. tests/test_fast.py checks that both give identical
placements. The exact (MILP) policies stay in verdhop.exact.
"""

import math

import numpy as np
from numba import njit

from .engine import J_PER_KWH

CODES = {"local-only": 0, "cloud-only": 1, "latency-greedy": 2, "carbon-greedy": 3,
         "drift-plus-penalty": 4}


@njit(cache=True)
def _fits(used, cap, s, slot, e, horizon, slot_s):
    if math.isinf(cap[s]):
        return True
    k = int(math.ceil(e / slot_s))
    if slot + k > horizon:
        raise ValueError("a task runs past the horizon")
    for i in range(k):
        c = slot_s if i < k - 1 else e - slot_s * (k - 1)
        if used[s, slot + i] + c > cap[s] + 1e-9:
            return False
    return True


@njit(cache=True)
def _add(used, s, slot, e, horizon, slot_s):
    k = int(math.ceil(e / slot_s))
    if slot + k > horizon:
        raise ValueError("a task runs past the horizon")
    for i in range(k):
        c = slot_s if i < k - 1 else e - slot_s * (k - 1)
        used[s, slot + i] += c


@njit(cache=True)
def _kernel(slot, home, work, nbytes, budget, rtt, speed, cap, pue, mwpc, region,
            is_cloud, ci, jpb, used, code, v, target, slot_s, slots_per_hour):
    n, m = slot.shape[0], speed.shape[0]
    horizon = used.shape[1]
    choice = np.full(n, -1, dtype=np.int64)
    ok = np.zeros(m, dtype=np.bool_)
    est = np.zeros(m)
    z = np.zeros(m)
    next_slot = 0
    for k in range(n):
        h, t = home[k], slot[k]
        hour = t // slots_per_hour
        if hour >= ci.shape[1]:
            raise ValueError("a task is beyond the carbon-intensity window")
        any_ok = False
        for s in range(m):
            e = work[k] / speed[s]
            ok[s] = False
            if rtt[h, s] + e * 1000.0 <= budget[k]:
                ok[s] = _fits(used, cap, s, t, e, horizon, slot_s)
            if ok[s]:
                any_ok = True
        if not any_ok:
            continue
        if code == 3 or code == 4:
            for s in range(m):
                e = work[k] / speed[s]
                joules = e * mwpc[s] * pue[s]
                est[s] = joules * ci[region[s], hour] / J_PER_KWH
                if s != h:
                    est[s] += nbytes[k] * jpb * ci[region[h], hour] / J_PER_KWH
        chosen = -1
        if code == 0:
            if ok[h]:
                chosen = h
        elif code == 1:
            best = np.inf
            for s in range(m):
                if is_cloud[s] and ok[s] and rtt[h, s] < best:
                    best, chosen = rtt[h, s], s
        elif code == 2:
            best = np.inf
            for s in range(m):
                if ok[s] and rtt[h, s] < best:
                    best, chosen = rtt[h, s], s
        elif code == 3:
            best = np.inf
            for s in range(m):
                if ok[s] and est[s] < best:
                    best, chosen = est[s], s
        else:
            while next_slot < t:
                for s in range(m):
                    if not math.isinf(cap[s]):
                        u = used[s, next_slot] / cap[s]
                        z[s] = max(z[s] + u - target, 0.0)
                next_slot += 1
            best = np.inf
            for s in range(m):
                if ok[s]:
                    load = 0.0 if math.isinf(cap[s]) else (work[k] / speed[s]) / cap[s]
                    score = v * est[s] + z[s] * load
                    if score < best:
                        best, chosen = score, s
        if chosen < 0:
            continue
        _add(used, chosen, t, work[k] / speed[chosen], horizon, slot_s)
        choice[k] = chosen
    return choice


def place_fast(world, tasks, policy, v=1.0, target=1.0):
    """Place tasks with the compiled kernel; updates world.used like engine.place."""
    if policy not in CODES:
        raise ValueError(f"unknown policy for the fast kernel: {policy}")
    if policy == "drift-plus-penalty" and (v <= 0 or not 0 < target <= 1):
        raise ValueError("V must be positive and the target in (0, 1]")
    tasks.check(len(world.sites))
    sites = world.sites
    return _kernel(
        np.ascontiguousarray(tasks.slot, dtype=np.int64),
        np.ascontiguousarray(tasks.home, dtype=np.int64),
        np.ascontiguousarray(tasks.work_s, dtype=np.float64),
        np.ascontiguousarray(tasks.nbytes, dtype=np.float64),
        np.ascontiguousarray(tasks.budget_ms, dtype=np.float64),
        np.ascontiguousarray(world.rtt_ms, dtype=np.float64),
        np.array([s.speed for s in sites], dtype=np.float64),
        np.array([world.capacity(i) for i in range(len(sites))], dtype=np.float64),
        np.array([s.pue for s in sites], dtype=np.float64),
        np.array([s.host.marginal_watts_per_core() for s in sites], dtype=np.float64),
        np.array([s.region for s in sites], dtype=np.int64),
        np.array([s.role == "cloud" for s in sites], dtype=np.bool_),
        np.ascontiguousarray(world.ci, dtype=np.float64),
        float(world.net_j_per_byte),
        world.used,
        CODES[policy], float(v), float(target),
        float(world.slot_s), int(world.slots_per_hour),
    )
