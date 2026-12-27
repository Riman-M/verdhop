"""Published policies against the exact solver (studies/published-policies/PLAN.md).

For each of the 300 bound check instances, the script rebuilds the instance, checks it
against results/verification/bound-check.csv with a carbon-greedy run, and places the
tasks with CarbonEdge and both versions of GreenWhisk on the plain Python version of
the slotted model. One row per instance and policy (carbon-greedy included) goes to
results/published-policies/runs.csv, with the solver's values from bound-check.csv.

Rows are written as each instance finishes; an instance already in the file is skipped.
Delete the file to start from the beginning.

Usage, from the repository root:

    python studies/published-policies/run_published.py
"""

import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "studies" / "verification"))
sys.path.insert(0, str(ROOT / "examples" / "e3-published-policies"))

import bound_check  # noqa: E402
import common  # noqa: E402
from carbonedge import CarbonEdge  # noqa: E402
from greenwhisk import GreenWhisk  # noqa: E402

from verdhop.engine import account  # noqa: E402
from verdhop.exact import estimate_matrix  # noqa: E402
from verdhop.policies import run  # noqa: E402

OUT = ROOT / "results" / "published-policies" / "runs.csv"
BOUND = ROOT / "results" / "verification" / "bound-check.csv"
TOL = bound_check.TOL
CHECK_TOL = 1e-9
COLUMNS = ["load", "seed", "policy", "tasks", "solver_rejected", "rejection_lower_bound",
           "solver_carbon_g", "carbon_lower_bound_g", "solver_status_carbon",
           "policy_rejected", "policy_carbon_g", "extra_rejections", "excess_over_exact_pct",
           "excess_over_bound_pct", "violation_rejections", "violation_carbon", "violation",
           "carbon_dynamic_g", "carbon_attributed_g", "carbon_attributed_edge_always_on_g",
           "share_local", "share_peer_edge", "share_cloud", "place_s",
           "machine", "processor", "logical_cpus", "python", "numpy", "numba", "scipy", "pandas"]


def solver_rows():
    if not BOUND.is_file():
        sys.exit(f"ERROR: {BOUND} not found")
    df = pd.read_csv(BOUND)
    return df[df["policy"] == "carbon-greedy"].set_index(["load", "seed"])


def score(row, policy, tasks, est, choice, result, place_s):
    rejected = int(np.sum(choice < 0))
    placed = choice >= 0
    carbon = float(est[np.nonzero(placed)[0], choice[placed]].sum())
    same = rejected == row["exact_rejected"]
    v_rej = rejected < row["rejection_lower_bound"]
    v_carbon = rejected <= row["exact_rejected"] and carbon < row["carbon_lower_bound_g"] * (1.0 - TOL)
    pct = lambda value, ref: 100.0 * (value / ref - 1.0) if same and ref > 0 else float("nan")
    out = {"policy": policy, "tasks": len(tasks), "solver_rejected": int(row["exact_rejected"]),
           "rejection_lower_bound": int(row["rejection_lower_bound"]),
           "solver_carbon_g": float(row["exact_carbon_g"]),
           "carbon_lower_bound_g": float(row["carbon_lower_bound_g"]),
           "solver_status_carbon": row["exact_status_carbon"],
           "policy_rejected": rejected, "policy_carbon_g": carbon,
           "extra_rejections": rejected - int(row["exact_rejected"]),
           "excess_over_exact_pct": pct(carbon, row["exact_carbon_g"]),
           "excess_over_bound_pct": pct(carbon, row["carbon_lower_bound_g"]),
           "violation_rejections": bool(v_rej), "violation_carbon": bool(v_carbon),
           "violation": bool(v_rej or v_carbon), "place_s": place_s}
    for key in ("carbon_dynamic_g", "carbon_attributed_g", "carbon_attributed_edge_always_on_g",
                "share_local", "share_peer_edge", "share_cloud"):
        out[key] = float(result[key])
    return out


def run_instance(load, seed, row):
    sc = bound_check.scenario(load, seed)
    tasks = sc.tasks
    if len(tasks) != row["tasks"]:
        sys.exit(f"ERROR: load {load} seed {seed}: {len(tasks)} tasks, bound-check.csv has {row['tasks']}")
    est = estimate_matrix(sc.world(), tasks)
    rows = []
    versions = [("carbon-greedy", None), ("carbonedge", CarbonEdge),
                ("greenwhisk-text", lambda: GreenWhisk("text")),
                ("greenwhisk-pseudocode", lambda: GreenWhisk("pseudocode"))]
    for name, make in versions:
        world = sc.world()
        t = time.perf_counter()
        choice = run(world, tasks, "carbon-greedy") if make is None else \
            run(world, tasks, make(), engine="reference")
        place_s = time.perf_counter() - t
        result = account(world, tasks, choice)   # stops on any capacity overrun
        r = score(row, name, tasks, est, choice, result, place_s)
        if make is None:
            if r["policy_rejected"] != row["policy_rejected"] or not math.isclose(
                    r["policy_carbon_g"], row["policy_carbon_g"], rel_tol=CHECK_TOL, abs_tol=0.0):
                sys.exit(f"ERROR: load {load} seed {seed}: carbon-greedy gives {r['policy_rejected']} "
                         f"rejected and {r['policy_carbon_g']} g, bound-check.csv has "
                         f"{row['policy_rejected']} and {row['policy_carbon_g']}; not the same instance")
        r.update({"load": load, "seed": seed, **common.machine()})
        rows.append(r)
    return rows


def main():
    common.cells.check_carbon_files()
    solver = solver_rows()
    keys = [(l, s) for l in bound_check.LOADS for s in bound_check.SEEDS]
    missing = [k for k in keys if k not in solver.index]
    if missing:
        sys.exit(f"ERROR: bound-check.csv lacks {len(missing)} instances, first {missing[0]}")
    done = common.done_keys(OUT, ["load", "seed"])
    todo = [k for k in keys if k not in done]
    print(f"{len(done)} instances done, {len(todo)} to run")
    for i, (load, seed) in enumerate(todo, 1):
        t = time.perf_counter()
        rows = run_instance(load, seed, solver.loc[(load, seed)])
        common.append_rows(OUT, rows, COLUMNS)
        print(f"[{i}/{len(todo)}] load {load} seed {seed}: {rows[0]['tasks']} tasks, "
              + ", ".join(f"{r['policy']} {r['policy_rejected']} rej" for r in rows)
              + f", violations {sum(r['violation'] for r in rows)}, {time.perf_counter() - t:.1f} s",
              flush=True)
    df = pd.read_csv(OUT)
    if len(df) != 4 * len(keys):
        sys.exit(f"ERROR: {OUT} has {len(df)} rows, expected {4 * len(keys)}")
    print(f"{int(df['violation'].sum())} violations in {len(df)} policy runs; written to {OUT}")


if __name__ == "__main__":
    main()
