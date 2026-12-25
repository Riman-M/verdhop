"""Thinning fractions of the azure family (PLAN.md, Workloads).

Reads the prepared day 1 trace, selects minutes 0 to 359, drops functions
whose average duration is above 3,600 s, and computes for each load the
fraction of invocations to keep so that the offered core-seconds on the
reference core equal load x 5 sites x 32 cores x 21,600 s. Uses the prepared
trace only; no run is needed.

Usage, from the repository root:
    python studies/slot-accuracy/azure_fraction.py

Writes results/slot-accuracy/azure-selection.csv. Stops if a fraction would
be above 1, since the trace then has too little work for that load.
"""

import sys

import pandas as pd

import cells
from verdhop.workload import azure_selection


def main():
    table = cells.azure_table(fraction=1.0, seed=0)
    _, summary = azure_selection(table, cells.ROOT)
    capacity = cells.EDGE_CORES * 5 * cells.ARRIVAL_S
    rows = []
    for load in cells.LOADS:
        fraction = load * capacity / summary["core_seconds_kept"]
        if fraction > 1:
            sys.exit(f"ERROR: load {load} needs a fraction of {fraction:.4f}, above 1")
        rows.append({"load": load, **summary, "edge_core_seconds": capacity, "fraction": fraction})
    out = cells.ROOT / "results" / "slot-accuracy" / "azure-selection.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_csv(out, index=False)
    print(df[["load", "invocations_total", "invocations_dropped_long", "dropped_share",
              "core_seconds_kept", "fraction"]].to_string(index=False))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
