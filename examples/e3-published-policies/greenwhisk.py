"""GreenWhisk's carbon-aware load balancer, grid-connected mode, written against
verdhop's policy interface.

Serenari, Sreekumar, Zhao, Sarkar and Lee, "GreenWhisk: Emission-Aware Computing
for Serverless Platform", IC2E 2024, doi 10.1109/IC2E61754.2024.00012, Section III-B
and Algorithm 1, in two versions of the carbon weight.

A policy is called once per task, in arrival order, as
    policy(world, tasks, k, ok) -> site index, or -1 to reject,
where ok marks the sites that meet task k's latency budget and have capacity left.
It runs on the plain Python version of the slotted model:
    verdhop.policies.run(world, tasks, GreenWhisk("text"), engine="reference")

The changes made to fit verdhop's model are listed in
studies/published-policies/PLAN.md.
"""

import hashlib
import math

import numpy as np


def ring_point(text: str) -> float:
    """A point in [0, 1): the first 8 bytes of BLAKE2b(text) over 2**64."""
    digest = hashlib.blake2b(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / 2.0 ** 64


def ring_distance(server: float, function: float) -> float:
    """Algorithm 1, line 2: -ln((1 - (server - function)) mod 1)."""
    gap = (1.0 - (server - function)) % 1.0
    return math.inf if gap == 0.0 else -math.log(gap)


class GreenWhisk:
    """GreenWhisk's carbon-aware load balancer, grid-connected mode.

    weight="text": adjusted distance = distance * (CI of site / sum of CI over sites),
    the reading of Section III-B, which lengthens distances to sites of higher intensity.
    weight="pseudocode": adjusted distance = distance / (-(CI of site / sum of CI)),
    Algorithm 1, line 8, as written.
    Sites are sorted by adjusted distance, ascending, and the first feasible one wins.
    """

    def __init__(self, weight: str):
        if weight not in ("text", "pseudocode"):
            raise ValueError('weight must be "text" or "pseudocode"')
        self.weight = weight
        self.name = f"greenwhisk-{weight}"
        self._points = None

    def __call__(self, world, tasks, k, ok):
        if self._points is None:
            self._points = [ring_point(site.name) for site in world.sites]
        t0 = int(tasks.slot[k])
        ci = np.array([world.ci_at(s, t0) for s in range(len(world.sites))])
        if np.any(ci <= 0):
            raise ValueError("GreenWhisk's weight needs a positive carbon intensity at every site")
        share = ci / ci.sum()
        q = ring_point(f"task-{k}")
        scores = []
        for s in range(len(world.sites)):
            d = ring_distance(self._points[s], q)
            if self.weight == "text":
                scores.append(d * share[s])
            else:
                scores.append(d / -share[s])
        for s in sorted(range(len(world.sites)), key=lambda s: (scores[s], s)):
            if ok[s]:
                return s
        return -1
