"""Part 2 of the verification study (PLAN.md): online policies against the exact solver.

Each instance (load, seed) uses the ten sites of the slot accuracy study, ten-second
tasks over an arrival window of three mean task lengths, 10 s slots and a one-hour
carbon window. The exact solver (place_full, 60 s per stage) and every built-in
policy place the same tasks. Each policy gives one row of
results/verification/bound-check.csv with the solver's result beside it and the
two violation tests of PLAN.md.

Rows are written as each instance finishes; an instance already in the file is
skipped. Delete the file to start from the beginning.

Usage, from the repository root:

    python studies/verification/bound_check.py
"""

import math
import sys
import time

import numpy as np
import pandas as pd

import common
from common import cells

from verdhop.config import load_scenario
from verdhop.engine import account
from verdhop.exact import estimate_matrix, place_full
from verdhop.policies import run

OUT = common.OUT / "bound-check.csv"
SCENARIOS = common.DATA / "bound-scenarios"
FAMILY = "ten-second"
LOADS = (0.3, 0.6, 0.9)
SEEDS = tuple(range(100))
SLOT_S = 10
HOURS = 1
LENGTHS = 3
STAGE_LIMIT_S = 60.0
TOL = 1e-6
COLUMNS = ["load", "seed", "policy", "tasks", "exact_status", "exact_status_rejections",
           "exact_status_carbon", "exact_rejected", "rejection_lower_bound", "exact_carbon_g",
           "carbon_lower_bound_g", "mip_gap", "exact_build_s", "exact_solve_s", "variables",
           "policy_rejected", "policy_carbon_g", "extra_rejections", "excess_over_exact_pct",
           "excess_over_bound_pct", "violation_rejections", "violation_carbon", "violation",
           "machine", "processor", "logical_cpus", "python", "numpy", "numba", "scipy", "pandas"]


def window_s() -> float:
    """Three mean task lengths: 3 x median x exp(sigma^2 / 2)."""
    return LENGTHS * cells.MEDIAN_S[FAMILY] * math.exp(cells.SIGMA ** 2 / 2)


def scenario(load, seed):
    SCENARIOS.mkdir(parents=True, exist_ok=True)
    path = SCENARIOS / f"{FAMILY}-load{load:g}-seed{seed}.toml"
    path.write_text(cells.scenario_text(FAMILY, load, seed, SLOT_S, arrival_s=window_s(), hours=HOURS),
                    encoding="utf-8")
    return load_scenario(path)


def carbon_of(est, choice) -> float:
    placed = choice >= 0
    return float(est[np.nonzero(placed)[0], choice[placed]].sum())


def pct(value, reference):
    return 100.0 * (value / reference - 1.0) if reference > 0 else float("nan")


def run_instance(load, seed):
    sc = scenario(load, seed)
    tasks = sc.tasks
    if len(tasks) == 0:
        sys.exit(f"ERROR: load {load} seed {seed}: no tasks")
    est = estimate_matrix(sc.world(), tasks)
    world = sc.world()
    choice_x, status, _, info = place_full(world, tasks, time_limit_s=STAGE_LIMIT_S)
    account(world, tasks, choice_x)   # stops on any capacity overrun
    exact_carbon = carbon_of(est, choice_x)
    if not math.isclose(exact_carbon, info["carbon_g"], rel_tol=1e-9, abs_tol=1e-12):
        sys.exit(f"ERROR: load {load} seed {seed}: the solver's carbon {info['carbon_g']} "
                 f"differs from the rescored {exact_carbon}")
    base = {"load": load, "seed": seed, "tasks": len(tasks), "exact_status": status,
            "exact_status_rejections": info["status_rejections"],
            "exact_status_carbon": info["status_carbon"], "exact_rejected": info["rejected"],
            "rejection_lower_bound": info["rejection_lower_bound"], "exact_carbon_g": exact_carbon,
            "carbon_lower_bound_g": info["carbon_lower_bound_g"], "mip_gap": info["mip_gap"],
            "exact_build_s": info["build_s"], "exact_solve_s": info["solve_s"],
            "variables": info["variables"]}
    rows = []
    for policy in common.POLICIES:
        w = sc.world()
        choice = run(w, tasks, policy, **common.PARAMS.get(policy, {}))
        account(w, tasks, choice)
        rejected = int(np.sum(choice < 0))
        carbon = carbon_of(est, choice)
        comparable = rejected <= info["rejected"]
        bound = info["carbon_lower_bound_g"]
        v_rej = rejected < info["rejection_lower_bound"]
        v_carbon = comparable and carbon < bound * (1.0 - TOL)
        same = rejected == info["rejected"]
        row = dict(base)
        row.update({"policy": policy, "policy_rejected": rejected, "policy_carbon_g": carbon,
                    "extra_rejections": rejected - info["rejected"],
                    "excess_over_exact_pct": pct(carbon, exact_carbon) if same else float("nan"),
                    "excess_over_bound_pct": pct(carbon, bound) if same else float("nan"),
                    "violation_rejections": v_rej, "violation_carbon": v_carbon,
                    "violation": v_rej or v_carbon})
        row.update(common.machine())
        rows.append(row)
    return rows


def main():
    cells.check_carbon_files()
    done = common.done_keys(OUT, ["load", "seed"])
    todo = [(l, s) for l in LOADS for s in SEEDS if (l, s) not in done]
    print(f"{len(done)} instances done, {len(todo)} to run; arrival window {window_s():.2f} s")
    for i, (load, seed) in enumerate(todo, 1):
        t = time.perf_counter()
        rows = run_instance(load, seed)
        common.append_rows(OUT, rows, COLUMNS)
        r = rows[0]
        print(f"[{i}/{len(todo)}] load {load} seed {seed}: {r['tasks']} tasks, {r['exact_status']}, "
              f"{r['exact_rejected']} rejected, violations {sum(x['violation'] for x in rows)}, "
              f"{time.perf_counter() - t:.1f} s", flush=True)
    df = pd.read_csv(OUT)
    expected = len(LOADS) * len(SEEDS) * len(common.POLICIES)
    if len(df) != expected:
        sys.exit(f"ERROR: {OUT} has {len(df)} rows, expected {expected}")
    print(f"{int(df['violation'].sum())} violations in {len(df)} policy runs; "
          f"{int((df.drop_duplicates(['load', 'seed'])['exact_status'] != 'optimal').sum())} "
          f"instances ended at the time limit; written to {OUT}")


if __name__ == "__main__":
    main()
