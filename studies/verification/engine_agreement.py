"""Part 1 of the verification study (PLAN.md): compiled against plain Python slotted model.

For every cell of the slot accuracy study (family, load, seed) at each slot length,
the tasks that arrive in the first 30 minutes are placed by every built-in policy on
both versions. Each pair gives one row of results/verification/engine-agreement.csv:
the number of tasks placed differently, the largest differences in the capacity ledger
and in the accounting outputs, and whether the pair agrees (PLAN.md, criterion).

Rows are written as each cell finishes; a cell already in the file is skipped, so an
interrupted run can be started again. Delete the file to start from the beginning.

Usage, from the repository root:

    python studies/verification/engine_agreement.py
"""

import sys
import time

import numpy as np
import pandas as pd

import common
from common import cells

from verdhop.config import load_scenario
from verdhop.engine import account
from verdhop.policies import run

OUT = common.OUT / "engine-agreement.csv"
SCENARIOS = common.DATA / "scenarios"
CUT_S = 1800.0
TOL = 1e-9
COLUMNS = ["family", "load", "seed", "policy", "slot_s", "tasks", "placed",
           "placements_differing", "ledger_max_abs_diff", "ledger_max_rel_diff",
           "outputs_compared", "output_max_rel_diff", "output_worst", "outputs_outside_tolerance",
           "agree", "compiled_s", "reference_s", "machine", "processor", "logical_cpus", "python",
           "numpy", "numba", "scipy", "pandas"]


def azure_fractions():
    path = common.ROOT / "results" / "slot-accuracy" / "azure-selection.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found; run studies/slot-accuracy/azure_fraction.py first")
    df = pd.read_csv(path).set_index("load")["fraction"]
    missing = [load for load in cells.LOADS if load not in df.index]
    if missing:
        sys.exit(f"ERROR: {path} has no fraction for loads {missing}")
    return df.to_dict()


def outputs(result: dict) -> dict:
    """Every number of an accounting result, totals and per-site values, by name."""
    out = {}
    for key, value in result.items():
        if key == "sites":
            for row in value:
                for k, v in row.items():
                    if k != "site":
                        out[f"{row['site']}:{k}"] = float(v)
        else:
            out[key] = float(value)
    return out


def within(a: float, b: float) -> bool:
    """Relative difference within TOL, or absolute difference within TOL where a value is zero."""
    d = abs(a - b)
    return d <= TOL * max(abs(a), abs(b)) or (min(abs(a), abs(b)) == 0 and d <= TOL)


def compare(world_c, choice_c, result_c, world_r, choice_r, result_r) -> dict:
    lc, lr = world_c.used, world_r.used
    if lc.shape != lr.shape:
        sys.exit("ERROR: the two versions built ledgers of different shapes")
    abs_diff = np.abs(lc - lr)
    scale = np.maximum(np.abs(lc), np.abs(lr))
    rel = np.divide(abs_diff, scale, out=np.zeros_like(abs_diff), where=scale > 0)
    zero = np.minimum(np.abs(lc), np.abs(lr)) == 0
    ledger_ok = bool(np.all((abs_diff <= TOL * scale) | (zero & (abs_diff <= TOL))))
    oc, orf = outputs(result_c), outputs(result_r)
    if oc.keys() != orf.keys():
        sys.exit(f"ERROR: the two versions return different outputs: {sorted(set(oc) ^ set(orf))}")
    diffs = {k: common.rel_diff(oc[k], orf[k]) for k in oc}
    outside = sorted(k for k in oc if not within(oc[k], orf[k]))
    worst = max(diffs, key=diffs.get)
    differing = int(np.sum(choice_c != choice_r))
    return {"placed": int(np.sum(choice_c >= 0)), "placements_differing": differing,
            "ledger_max_abs_diff": float(abs_diff.max()), "ledger_max_rel_diff": float(rel.max()),
            "outputs_compared": len(oc), "output_max_rel_diff": diffs[worst],
            "output_worst": worst if diffs[worst] > 0 else "",
            "outputs_outside_tolerance": ";".join(outside),
            "agree": differing == 0 and ledger_ok and not outside}


def warm_up(sc, tasks):
    """Compile every policy's kernel once on a few tasks, so the timings exclude compilation."""
    few = common.subset(tasks, np.arange(min(50, len(tasks))))
    for policy in common.POLICIES:
        world = sc.world()
        account(world, few, run(world, few, policy, **common.PARAMS.get(policy, {})))


def run_cell(family, load, seed, fraction):
    rows, first = [], None
    for slot_s in cells.SLOTS_S:
        path = cells.write_scenario(SCENARIOS, family, load, seed, slot_s, fraction)
        sc = load_scenario(path)
        tasks = common.subset(sc.tasks, sc.tasks.arrival_s < CUT_S)
        if len(tasks) == 0:
            sys.exit(f"ERROR: {path.name}: no task arrives in the first {CUT_S:g} s")
        if first is None:
            first = tasks
        elif not (np.array_equal(tasks.arrival_s, first.arrival_s)
                  and np.array_equal(tasks.work_s, first.work_s)
                  and np.array_equal(tasks.home, first.home)):
            sys.exit(f"ERROR: {family} load {load} seed {seed}: tasks differ at slot {slot_s} s")
        warm_up(sc, tasks)
        for policy in common.POLICIES:
            params = common.PARAMS.get(policy, {})
            world_c = sc.world()
            t = time.perf_counter()
            choice_c = run(world_c, tasks, policy, engine="compiled", **params)
            result_c = account(world_c, tasks, choice_c)
            compiled_s = time.perf_counter() - t
            world_r = sc.world()
            t = time.perf_counter()
            choice_r = run(world_r, tasks, policy, engine="reference", **params)
            result_r = account(world_r, tasks, choice_r)
            reference_s = time.perf_counter() - t
            row = {"family": family, "load": load, "seed": seed, "policy": policy,
                   "slot_s": slot_s, "tasks": len(tasks), "compiled_s": compiled_s,
                   "reference_s": reference_s}
            row.update(compare(world_c, choice_c, result_c, world_r, choice_r, result_r))
            row.update(common.machine())
            rows.append(row)
    return rows


def main():
    cells.check_carbon_files()
    fractions = azure_fractions()
    done = common.done_keys(OUT, ["family", "load", "seed"])
    todo = [(f, l, s) for f in cells.FAMILIES for l in cells.LOADS for s in cells.SEEDS
            if (f, l, s) not in done]
    print(f"{len(done)} cells done, {len(todo)} to run")
    for i, (family, load, seed) in enumerate(todo, 1):
        t = time.perf_counter()
        fraction = fractions[load] if family == "azure" else None
        rows = run_cell(family, load, seed, fraction)
        common.append_rows(OUT, rows, COLUMNS)
        bad = sum(not r["agree"] for r in rows)
        print(f"[{i}/{len(todo)}] {family} load {load} seed {seed}: {rows[0]['tasks']} tasks, "
              f"{len(rows) - bad} of {len(rows)} pairs agree, {time.perf_counter() - t:.0f} s", flush=True)
    df = pd.read_csv(OUT)
    expected = len(cells.FAMILIES) * len(cells.LOADS) * len(cells.SEEDS) * len(cells.SLOTS_S) * len(common.POLICIES)
    if len(df) != expected:
        sys.exit(f"ERROR: {OUT} has {len(df)} rows, expected {expected}")
    print(f"{int(df['agree'].sum())} of {len(df)} pairs agree; written to {OUT}")


if __name__ == "__main__":
    main()
