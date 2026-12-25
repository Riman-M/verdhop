"""Summary of the performance study (PLAN.md).

Reads results/performance/runs.csv and writes results/performance/summary.csv
with the median over repeats for each model, policy and target size, and the
memory each model needs beyond building the instance (its peak memory minus
the median peak of the build-only runs of the same size). Sizes that were
skipped or stopped keep their status and have no medians. Stops if the runs
did not all record the same machine and library versions.

Usage, from the repository root:
    python studies/performance/summarize_performance.py
"""

import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results" / "performance"
MACHINE = ["machine", "processor", "logical_cpus", "python", "numpy", "numba"]
MEASURES = ["tasks", "build_s", "place_s", "account_s", "tasks_per_s", "peak_memory_mib",
            "compile_s", "exact_build_s", "exact_solve_s", "variables", "rejected",
            "rejection_lower_bound", "carbon_g", "carbon_lower_bound_g", "mip_gap"]


def main():
    path = RESULTS / "runs.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found; run run_performance.py first")
    runs = pd.read_csv(path)
    measured = runs[runs["status"].isin(["done", "over-limit", "optimal", "time-limit"])]
    for column in MACHINE:
        values = measured[column].astype(str).unique()
        if len(values) != 1:
            sys.exit(f"ERROR: runs recorded different values of {column}: {list(values)}")

    keys = ["model", "policy", "target_size"]
    present = [m for m in MEASURES if m in measured.columns]
    summary = measured.groupby(keys)[present].median()
    summary["repeats"] = measured.groupby(keys).size()
    summary["status"] = measured.groupby(keys)["status"].agg(lambda s: ",".join(sorted(set(s))))
    unmeasured = runs[~runs["status"].isin(["done", "over-limit", "optimal", "time-limit"])]
    for (model, policy, size), group in unmeasured.groupby(keys):
        if (model, policy, size) not in summary.index:
            summary.loc[(model, policy, size), "status"] = ",".join(sorted(set(group["status"])))
            summary.loc[(model, policy, size), "repeats"] = 0
        else:
            extra = ",".join(sorted(set(group["status"])))
            summary.loc[(model, policy, size), "status"] += f",{extra}"

    summary = summary.reset_index()
    build = summary[summary["model"] == "build-only"].set_index("target_size")["peak_memory_mib"]
    summary["model_memory_mib"] = summary.apply(
        lambda r: r["peak_memory_mib"] - build.get(r["target_size"], float("nan"))
        if r["model"] in ("compiled", "reference", "event-level") else float("nan"), axis=1)
    order = {"build-only": 0, "compile": 1, "compiled": 2, "reference": 3, "event-level": 4, "exact": 5}
    summary = summary.sort_values(["model", "policy", "target_size"],
                                  key=lambda c: c.map(order) if c.name == "model" else c)
    summary.to_csv(RESULTS / "summary.csv", index=False)
    for column in MACHINE:
        print(f"{column}: {measured[column].iloc[0]}")
    print(f"Wrote {RESULTS / 'summary.csv'} ({len(summary)} rows)")


if __name__ == "__main__":
    main()
