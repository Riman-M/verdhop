"""Example E3: two published policies, written as user policies, against the exact solver.

Places the tasks of scenario.toml with carbon-greedy, CarbonEdge and both versions
of GreenWhisk, solves the same instance exactly, and prints for each policy the
rejected tasks, the carbon estimate, its excess over the solver's placement and
whether it respects the solver's lower bounds.

Usage, from the repository root:

    python examples/e3-published-policies/run_example.py
"""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from carbonedge import CarbonEdge  # noqa: E402
from greenwhisk import GreenWhisk  # noqa: E402

from verdhop.config import load_scenario  # noqa: E402
from verdhop.engine import account  # noqa: E402
from verdhop.exact import estimate_matrix, place_full  # noqa: E402
from verdhop.policies import run  # noqa: E402


def main():
    sc = load_scenario(HERE / "scenario.toml")
    tasks = sc.tasks
    est = estimate_matrix(sc.world(), tasks)
    exact_world = sc.world()
    exact_choice, status, _, info = place_full(exact_world, tasks, time_limit_s=60.0)
    print(f"{len(tasks)} tasks; exact solver: {status}, {info['rejected']} rejected, "
          f"carbon estimate {info['carbon_g']:.4f} g, lower bound {info['carbon_lower_bound_g']:.4f} g")
    policies = [("carbon-greedy", None), ("CarbonEdge", CarbonEdge()),
                ("GreenWhisk (text)", GreenWhisk("text")),
                ("GreenWhisk (pseudocode)", GreenWhisk("pseudocode"))]
    print(f"{'policy':<26}{'rejected':>9}{'carbon g':>11}{'excess %':>10}  bounds")
    for name, policy in policies:
        world = sc.world()
        choice = run(world, tasks, "carbon-greedy") if policy is None else \
            run(world, tasks, policy, engine="reference")
        account(world, tasks, choice)   # stops on any capacity overrun
        rejected = int(np.sum(choice < 0))
        placed = choice >= 0
        carbon = float(est[np.nonzero(placed)[0], choice[placed]].sum())
        if rejected == info["rejected"]:
            excess = f"{100.0 * (carbon / info['carbon_g'] - 1.0):.1f}"
        else:
            excess = "more rej."
        ok = rejected >= info["rejection_lower_bound"] and not (
            rejected <= info["rejected"] and carbon < info["carbon_lower_bound_g"] * (1 - 1e-6))
        print(f"{name:<26}{rejected:>9}{carbon:>11.4f}{excess:>10}  {'respected' if ok else 'VIOLATED'}")


if __name__ == "__main__":
    main()
