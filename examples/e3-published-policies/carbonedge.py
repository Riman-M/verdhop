"""CarbonEdge placement, written against verdhop's policy interface.

Wu, Hanafy, Souza, Nguyen, Harkes, Irwin, Satyanarayanan and Shenoy, "CarbonEdge:
Leveraging Mesoscale Spatial Carbon-Intensity Variations for Low Carbon Edge
Computing", HPDC 2025, doi 10.1145/3731545.3731576, Section 4.2, Equations 1 to 7
and Algorithm 1, placed one task per batch.

A policy is called once per task, in arrival order, as
    policy(world, tasks, k, ok) -> site index, or -1 to reject,
where ok marks the sites that meet task k's latency budget and have capacity left.
It runs on the plain Python version of the slotted model:
    verdhop.policies.run(world, tasks, CarbonEdge(), engine="reference")

The changes made to fit verdhop's model are listed in
studies/published-policies/PLAN.md.
"""

import math

import numpy as np

from verdhop.engine import J_PER_KWH


class CarbonEdge:
    """CarbonEdge's integer programme for a batch of one task.

    For each feasible site the objective is
        operational = E * I + switch-on = n_new * idle_W * slot_s * PUE * I,
    where E is the task's dynamic energy at the site (PUE included), I is the
    time-weighted mean carbon intensity at the site over the slots the task would
    occupy, and n_new is the number of slots in which the task would raise the
    site's count of active hosts. The site with the least objective wins; with one
    task, evaluating every feasible site gives the programme's exact optimum.
    """

    name = "carbonedge"

    def objective(self, world, tasks, k, s) -> float:
        """Grams of CO2 that the programme assigns to placing task k at site s."""
        site = world.sites[s]
        t0 = int(tasks.slot[k])
        e = world.exec_s(tasks.work_s[k], s)
        chunks = world.parts(t0, e)
        slots = np.arange(t0, t0 + len(chunks))
        ci = np.array([world.ci_at(s, int(t)) for t in slots])
        mean_ci = float(np.dot(chunks, ci) / chunks.sum())
        energy_j = e * site.host.marginal_watts_per_core() * site.pue
        host_cs = site.host.cores * world.slot_s
        before = world.used[s, slots]
        n_new = int(np.sum(np.ceil((before + chunks) / host_cs - 1e-12)
                           > np.ceil(before / host_cs - 1e-12)))
        switch_on_j = n_new * site.host.idle_watts * world.slot_s * site.pue
        return (energy_j + switch_on_j) * mean_ci / J_PER_KWH

    def __call__(self, world, tasks, k, ok):
        best, best_value = -1, math.inf
        for s in np.nonzero(ok)[0]:
            value = self.objective(world, tasks, k, int(s))
            if value < best_value:
                best, best_value = int(s), value
        return best
