"""Placement policies and the one function that runs them.

A policy is called once per task, in arrival order, as
    policy(world, tasks, k, ok) -> site index, or -1 to reject,
where ok marks the sites that meet the task's latency budget and have
capacity left. It must choose a site with ok True.

Five policies are built in. Each runs on the reference engine (engine.place)
and on the compiled kernel (fast.place_fast); the tests check that both give
identical placements. A policy written by a user runs on the reference
engine.

    run(world, tasks, "carbon-greedy")
    run(world, tasks, "drift-plus-penalty", v=50.0, target=0.6)
    run(world, tasks, my_policy, engine="reference")
"""

import numpy as np

from .engine import place


def local_only(world, tasks, k, ok):
    h = tasks.home[k]
    return h if ok[h] else -1


def cloud_only(world, tasks, k, ok):
    clouds = [s for s, site in enumerate(world.sites) if site.role == "cloud" and ok[s]]
    if not clouds:
        return -1
    h = tasks.home[k]
    return min(clouds, key=lambda s: world.rtt_ms[h, s])


def latency_greedy(world, tasks, k, ok):
    h = tasks.home[k]
    idx = np.nonzero(ok)[0]
    return int(idx[np.argmin(world.rtt_ms[h, idx])])


def carbon_greedy(world, tasks, k, ok):
    idx = np.nonzero(ok)[0]
    est = world.carbon_estimate(tasks, k)
    return int(idx[np.argmin(est[idx])])


class DriftPlusPenalty:
    """Lyapunov drift-plus-penalty placement (Neely, 2010), adapted per task.

    Each bounded site keeps a virtual queue Z that grows when the site's
    utilisation in a finished slot exceeds the target and shrinks otherwise:
        Z(t+1) = max(Z(t) + u(t) - target, 0).
    A task goes to the feasible site minimising
        V * carbon estimate + Z * (task core-seconds / site capacity per slot).
    Larger V weights carbon more; smaller V keeps utilisation nearer the target.
    The queues are state: use a new instance for every run.
    """

    def __init__(self, v: float, target_utilisation: float):
        if v <= 0 or not 0 < target_utilisation <= 1:
            raise ValueError("V must be positive and the target in (0, 1]")
        self.v, self.target = v, target_utilisation
        self.z = None
        self.next_slot = 0

    def _advance(self, world, slot):
        if self.z is None:
            self.z = np.zeros(len(world.sites))
        while self.next_slot < slot:
            for s in range(len(world.sites)):
                cap = world.capacity(s)
                if np.isfinite(cap):
                    u = world.used[s, self.next_slot] / cap
                    self.z[s] = max(self.z[s] + u - self.target, 0.0)
            self.next_slot += 1

    def __call__(self, world, tasks, k, ok):
        self._advance(world, tasks.slot[k])
        est = world.carbon_estimate(tasks, k)
        score = np.full(len(world.sites), np.inf)
        for s in np.nonzero(ok)[0]:
            cap = world.capacity(s)
            load = 0.0 if np.isinf(cap) else world.exec_s(tasks.work_s[k], s) / cap
            score[s] = self.v * est[s] + self.z[s] * load
        return int(np.argmin(score))


# The stateless built-in policies, by name.
POLICIES = {
    "local-only": local_only,
    "cloud-only": cloud_only,
    "latency-greedy": latency_greedy,
    "carbon-greedy": carbon_greedy,
}

BUILT_IN = tuple(POLICIES) + ("drift-plus-penalty",)
PARAMETERS = {name: () for name in POLICIES} | {"drift-plus-penalty": ("v", "target")}
ENGINES = ("compiled", "reference")


def _check_parameters(name, params):
    expected = PARAMETERS[name]
    unknown = sorted(set(params) - set(expected))
    if unknown:
        given = ", ".join(expected) if expected else "none"
        raise ValueError(f"{name}: unknown parameter(s) {unknown}; it takes: {given}")
    missing = [p for p in expected if p not in params]
    if missing:
        raise ValueError(f"{name}: missing parameter(s) {missing}")


def make_policy(name: str, **params):
    """A fresh reference-engine policy for a built-in name."""
    if name not in BUILT_IN:
        raise ValueError(f"unknown policy {name!r}; built in: {', '.join(BUILT_IN)}")
    _check_parameters(name, params)
    if name == "drift-plus-penalty":
        return DriftPlusPenalty(v=params["v"], target_utilisation=params["target"])
    return POLICIES[name]


def run(world, tasks, policy, engine: str = "compiled", **params) -> np.ndarray:
    """Place tasks with a built-in policy (by name) or a user policy (a callable).

    Returns the site per task, -1 where rejected, and fills world.used. The
    compiled engine runs built-in policies only.
    """
    if engine not in ENGINES:
        raise ValueError(f"engine must be one of {ENGINES}, got {engine!r}")
    if callable(policy):
        if engine != "reference":
            raise ValueError("a user policy runs on the reference engine: pass engine=\"reference\"")
        if params:
            raise ValueError("parameters belong to the user policy itself, not to run()")
        return place(world, tasks, policy)
    if engine == "reference":
        return place(world, tasks, make_policy(policy, **params))
    if policy not in BUILT_IN:
        raise ValueError(f"unknown policy {policy!r}; built in: {', '.join(BUILT_IN)}")
    _check_parameters(policy, params)
    from .fast import place_fast
    return place_fast(world, tasks, policy, **params)
