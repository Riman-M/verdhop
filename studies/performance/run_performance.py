"""All runs of the performance study (PLAN.md).

Starts measure_one.py in a fresh process for every run and appends its record
to results/performance/runs.csv. Sizes run in increasing order; a run whose
model passes the 600 s limit is stopped, and that model and policy skip the
larger sizes (recorded with status "skipped"). Runs already in runs.csv are
not repeated, so an interrupted study can be continued; delete runs.csv to
start again.

Usage, from the repository root:
    python studies/performance/run_performance.py
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "results" / "performance" / "runs.csv"

ONLINE_SIZES = (1_000, 10_000, 100_000, 1_000_000, 10_000_000)
EXACT_SIZES = (50, 100, 200, 400, 800)
POLICIES = ("local-only", "carbon-greedy")
MODELS = ("compiled", "reference", "event-level")
REPEATS = (0, 1, 2)
LIMIT_S = 600.0
BUILD_ALLOWANCE_S = 300.0   # time allowed for building the largest instance, on top of the limit
COLUMNS = ["model", "policy", "target_size", "repeat", "status", "tasks", "build_s", "place_s",
           "account_s", "tasks_per_s", "peak_memory_mib", "compile_s", "exact_build_s", "exact_solve_s",
           "variables", "rejected", "rejection_lower_bound", "carbon_g", "carbon_lower_bound_g",
           "mip_gap", "wall_s", "machine", "processor", "logical_cpus", "python", "numpy", "numba"]


def plan():
    """(model, policy, sizes) in the order they run."""
    steps = [("build-only", "none", ONLINE_SIZES)]
    steps += [("compile", p, (1_000,)) for p in POLICIES]
    steps += [(m, p, ONLINE_SIZES) for m in MODELS for p in POLICIES]
    steps += [("exact", "none", EXACT_SIZES)]
    return steps


def measure(model, policy, size, repeat):
    env = dict(os.environ)
    cache = None
    if model == "compile":
        cache = tempfile.TemporaryDirectory()
        env["NUMBA_CACHE_DIR"] = cache.name
    timeout = (2 * LIMIT_S if model == "exact" else LIMIT_S) + BUILD_ALLOWANCE_S
    command = [sys.executable, str(HERE / "measure_one.py"), "--model", model, "--policy", policy,
               "--size", str(size), "--repeat", str(repeat)]
    started = time.perf_counter()
    try:
        out = subprocess.run(command, capture_output=True, text=True, env=env, timeout=timeout, cwd=ROOT)
    except subprocess.TimeoutExpired:
        return {"model": model, "policy": policy, "target_size": size, "repeat": repeat,
                "status": "stopped", "wall_s": time.perf_counter() - started}
    finally:
        if cache is not None:
            cache.cleanup()
    if out.returncode != 0:
        sys.exit(f"ERROR: {' '.join(command)} failed:\n{out.stderr.strip()}")
    lines = [line for line in out.stdout.splitlines() if line.strip()]
    if not lines:
        sys.exit(f"ERROR: {' '.join(command)} printed no record")
    record = json.loads(lines[-1])
    record["wall_s"] = time.perf_counter() - started
    record.setdefault("status", "done")
    return record


def over_limit(record):
    if record["status"] in ("stopped", "time-limit"):
        return True
    model_s = record.get("place_s", 0.0) + (record.get("account_s") or 0.0)
    return record["model"] in MODELS and model_s > LIMIT_S


def append(record):
    unknown = set(record) - set(COLUMNS)
    if unknown:
        sys.exit(f"ERROR: a run returned fields that runs.csv has no column for: {sorted(unknown)}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([record]).reindex(columns=COLUMNS).to_csv(OUT, mode="a", header=not OUT.is_file(),
                                                         index=False)


def main():
    done = {}
    if OUT.is_file():
        old = pd.read_csv(OUT)
        for r in old.itertuples():
            done[(r.model, r.policy, int(r.target_size), int(r.repeat))] = r.status
    for model, policy, sizes in plan():
        repeats = REPEATS
        stop = False
        for size in sizes:
            if stop:
                if (model, policy, size, 0) not in done:
                    append({"model": model, "policy": policy, "target_size": size, "repeat": 0,
                            "status": "skipped"})
                    print(f"{model} {policy} {size}: skipped after a run over the limit", flush=True)
                continue
            for repeat in repeats:
                key = (model, policy, size, repeat)
                if key in done:
                    stop = stop or done[key] in ("stopped", "time-limit", "over-limit")
                    continue
                record = measure(model, policy, size, repeat)
                if over_limit(record) and record["status"] == "done":
                    record["status"] = "over-limit"
                append(record)
                print(f"{model} {policy} {size} repeat {repeat}: {record['status']}, "
                      f"{record.get('tasks', '')} tasks, place {record.get('place_s', float('nan')):.3f} s, "
                      f"wall {record['wall_s']:.0f} s", flush=True)
                stop = stop or over_limit(record)
                if stop:
                    break
    print(f"Done; records in {OUT}")


if __name__ == "__main__":
    main()
