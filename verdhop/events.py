"""Event-level reference model, for measuring what the slotted model changes.

Each task runs on one core of the chosen site from its exact arrival time
until it completes; there is no queueing. A bounded site accepts a task only
if fewer tasks are running there at that instant than it has cores. Power is
constant between events (a task starting or ending, or the carbon-intensity
hour changing): with b busy cores on hosts of c cores, ceil(b / c) hosts are
on and share the load evenly, and energy is power times the length of the
interval, so nothing is averaged over a slot.

This module shares only the input classes with the slotted engine (sites,
host power curves, tasks, latency matrix and carbon intensity). The placement
loop, the capacity rule and the energy accounting are written here
separately. The built-in stateless policies run unchanged, because they read
only latency, execution time and the carbon estimate, which this world
computes in the same way as the slotted one.
"""

import heapq
from dataclasses import dataclass, field

import numpy as np

from .engine import J_PER_KWH, S_PER_HOUR, Tasks


@dataclass
class EventWorld:
    sites: list
    rtt_ms: np.ndarray        # [site, site]
    ci: np.ndarray            # [region, hour] gCO2 per kWh
    net_j_per_byte: float
    window_s: float           # every task must end within [0, window_s]
    running: list = field(init=False)
    intervals: list = field(init=False)

    def __post_init__(self):
        n = len(self.sites)
        if self.rtt_ms.shape != (n, n) or np.any(np.isnan(self.rtt_ms)):
            raise ValueError("rtt matrix does not match the site list or has gaps")
        if np.any(np.isnan(self.ci)):
            raise ValueError("carbon intensity has missing hours")
        if self.window_s <= 0 or self.window_s > self.ci.shape[1] * S_PER_HOUR:
            raise ValueError("the window must be positive and covered by the carbon intensity")
        self.running = [[] for _ in range(n)]     # end times of running tasks (min-heaps)
        self.intervals = [[] for _ in range(n)]   # (start, end) of every placed task

    def exec_s(self, work_s: float, site: int) -> float:
        return work_s / self.sites[site].speed

    def ci_at_time(self, site: int, t: float) -> float:
        hour = int(t // S_PER_HOUR)
        if hour >= self.ci.shape[1]:
            raise ValueError(f"time {t} s is beyond the carbon-intensity window")
        return float(self.ci[self.sites[site].region, hour])

    def busy(self, site: int, t: float) -> int:
        """Tasks running at a site at time t; a task ending exactly at t has freed its core."""
        heap = self.running[site]
        while heap and heap[0] <= t:
            heapq.heappop(heap)
        return len(heap)

    def has_core(self, site: int, t: float) -> bool:
        cores = self.sites[site].installed_cores
        return bool(np.isinf(cores) or self.busy(site, t) < cores)

    def feasible(self, tasks: Tasks, k: int) -> np.ndarray:
        """Sites that meet task k's latency budget and have a free core at its arrival."""
        out = np.zeros(len(self.sites), dtype=bool)
        h, t = tasks.home[k], tasks.arrival_s[k]
        for s in range(len(self.sites)):
            e = self.exec_s(tasks.work_s[k], s)
            if self.rtt_ms[h, s] + e * 1000.0 <= tasks.budget_ms[k]:
                out[s] = self.has_core(s, t)
        return out

    def carbon_estimate(self, tasks: Tasks, k: int) -> np.ndarray:
        """Linearised grams of CO2 for running task k at each site, at its arrival hour."""
        h, t = tasks.home[k], tasks.arrival_s[k]
        est = np.empty(len(self.sites))
        for s, site in enumerate(self.sites):
            e = self.exec_s(tasks.work_s[k], s)
            joules = e * site.host.marginal_watts_per_core() * site.pue
            est[s] = joules * self.ci_at_time(s, t) / J_PER_KWH
            if s != h:
                est[s] += tasks.nbytes[k] * self.net_j_per_byte * self.ci_at_time(h, t) / J_PER_KWH
        return est

    def start(self, site: int, t: float, seconds: float):
        end = t + seconds
        if end > self.window_s + 1e-9:
            raise ValueError(f"a task starting at {t} s runs past the window")
        heapq.heappush(self.running[site], end)
        self.intervals[site].append((t, end))


def place_events(world: EventWorld, tasks: Tasks, policy) -> np.ndarray:
    """Place tasks one by one in arrival order. Returns the site per task, -1 if rejected."""
    if tasks.arrival_s is None:
        raise ValueError("the event-level model needs exact arrival times (tasks.arrival_s)")
    if hasattr(policy, "_advance"):
        raise ValueError("drift-plus-penalty keeps per-slot queues and has no event-level form")
    tasks.check(len(world.sites))
    if np.any(np.diff(tasks.arrival_s) < 0):
        raise ValueError("tasks must be in order of arrival time")
    choice = np.full(len(tasks), -1, dtype=int)
    for k in range(len(tasks)):
        ok = world.feasible(tasks, k)
        if not ok.any():
            continue
        s = policy(world, tasks, k, ok)
        if s < 0:
            continue
        if not ok[s]:
            raise RuntimeError(f"policy chose infeasible site {s} for task {k}")
        world.start(s, tasks.arrival_s[k], world.exec_s(tasks.work_s[k], s))
        choice[k] = s
    return choice


def _site_energy(site, spans, ci_row, window_s):
    """Dynamic and idle IT energy (J) and their carbon (g, PUE included) at one site."""
    hours = np.arange(1, int(np.ceil(window_s / S_PER_HOUR))) * S_PER_HOUR
    if spans:
        starts, ends = np.array(spans).T
    else:
        starts = ends = np.empty(0)
    edges = np.unique(np.concatenate([[0.0, window_s], starts, ends, hours[hours < window_s]]))
    left, dt = edges[:-1], np.diff(edges)
    busy = (np.searchsorted(np.sort(starts), left, side="right")
            - np.searchsorted(np.sort(ends), left, side="right"))
    if np.any(busy < 0) or (site.hosts is not None and np.any(busy > site.installed_cores)):
        raise RuntimeError(f"core count out of range at {site.name}")
    cores = site.host.cores
    active = np.ceil(busy / cores).astype(int)
    util = np.divide(busy, active * cores, out=np.zeros(len(busy)), where=active > 0)
    power = site.host.power(util)
    dyn_j = active * (power - site.host.idle_watts) * dt
    idle_j = active * site.host.idle_watts * dt
    ci = ci_row[(left // S_PER_HOUR).astype(int)]
    return (float(dyn_j.sum()), float(idle_j.sum()),
            float(np.sum(dyn_j * site.pue * ci) / J_PER_KWH),
            float(np.sum(idle_j * site.pue * ci) / J_PER_KWH))


def account_events(world: EventWorld, tasks: Tasks, choice: np.ndarray) -> dict:
    """Energy and carbon of a finished event-level placement, on the same bases as engine.account."""
    dyn_g = idle_g = always_on_idle_g = 0.0
    rows = []
    for s, site in enumerate(world.sites):
        ci_row = world.ci[site.region]
        dyn_j, idle_j, d, i = _site_energy(site, world.intervals[s], ci_row, world.window_s)
        dyn_g += d
        idle_g += i
        if site.role == "edge" and site.hosts is not None:
            edges = np.append(np.arange(0.0, world.window_s, S_PER_HOUR), world.window_s)
            ci = ci_row[np.arange(len(edges) - 1)]
            always_on_idle_g += float(np.sum(site.hosts * site.host.idle_watts * np.diff(edges)
                                             * site.pue * ci) / J_PER_KWH)
        else:
            always_on_idle_g += i
        rows.append({"site": site.name, "dynamic_it_j": dyn_j, "idle_it_j": idle_j,
                     "dynamic_g": d, "idle_g": i})
    placed = choice >= 0
    moved = np.nonzero(placed & (choice != tasks.home))[0]
    trans_g = sum(tasks.nbytes[k] * world.net_j_per_byte
                  * world.ci_at_time(tasks.home[k], tasks.arrival_s[k]) / J_PER_KWH for k in moved)
    trans_j = np.bincount(tasks.home[moved], weights=tasks.nbytes[moved] * world.net_j_per_byte,
                          minlength=len(world.sites))
    for s, row in enumerate(rows):
        row["transmission_from_j"] = float(trans_j[s])
    n = len(tasks)
    return {
        "tasks": n,
        "placed": int(placed.sum()),
        "violation_rate": float((~placed).mean()) if n else 0.0,
        "carbon_dynamic_g": dyn_g + trans_g,
        "carbon_attributed_g": dyn_g + idle_g + trans_g,
        "carbon_attributed_edge_always_on_g": dyn_g + always_on_idle_g + trans_g,
        "carbon_transmission_g": float(trans_g),
        "sites": rows,
    }
