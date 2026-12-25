"""Comparison and summary tables of the slot accuracy study (PLAN.md, Measures).

Reads results/slot-accuracy/runs.csv and writes
    comparison.csv   one row per slotted run, against the event-level run of the
                     same family, load, seed and policy: rejection rate difference
                     (slotted minus event-level), same-outcome share, relative
                     differences ((slotted - event-level) / event-level) in dynamic
                     energy, dynamic carbon and the two attributed carbon bases,
                     and both runtimes
    summary.csv      mean, minimum and maximum of each measure over the five seeds,
                     per family, load, policy and slot length

Usage, from the repository root:
    python studies/slot-accuracy/compare_slot_accuracy.py
"""

import sys

import pandas as pd

import cells

RESULTS = cells.ROOT / "results" / "slot-accuracy"
KEYS = ["family", "load", "seed", "policy"]
RELATIVE = {"dynamic_energy_j": "rel_diff_dynamic_energy",
            "carbon_dynamic_g": "rel_diff_carbon_dynamic",
            "carbon_attributed_g": "rel_diff_carbon_attributed",
            "carbon_attributed_edge_always_on_g": "rel_diff_carbon_edge_always_on"}
MEASURES = ["rejection_rate_diff", "same_outcome_share", *RELATIVE.values(),
            "runtime_slotted_s", "runtime_event_s"]


def main():
    path = RESULTS / "runs.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found; run run_slot_accuracy.py first")
    runs = pd.read_csv(path)
    event = runs[runs["model"] == "event-level"].set_index(KEYS)
    slotted = runs[runs["model"] == "slotted"]
    if event.index.duplicated().any():
        sys.exit("ERROR: more than one event-level run for a cell and policy")
    joined = slotted.join(event, on=KEYS, rsuffix="_event")
    if joined["tasks_event"].isna().any():
        sys.exit("ERROR: a slotted run has no event-level run to compare with")
    if (joined["tasks"] != joined["tasks_event"]).any():
        sys.exit("ERROR: a slotted run and its event-level run have different task counts")

    out = joined[KEYS + ["slot_s", "tasks"]].copy()
    out["rejection_rate_diff"] = joined["rejection_rate"] - joined["rejection_rate_event"]
    out["same_outcome_share"] = joined["same_outcome_share"]
    for column, name in RELATIVE.items():
        reference = joined[f"{column}_event"]
        if (reference == 0).any():
            sys.exit(f"ERROR: an event-level run has zero {column}; the relative difference is undefined")
        out[name] = (joined[column] - reference) / reference
    out["runtime_slotted_s"] = joined["runtime_s"]
    out["runtime_event_s"] = joined["runtime_s_event"]
    out.to_csv(RESULTS / "comparison.csv", index=False)

    groups = out.groupby(["family", "load", "policy", "slot_s"])
    seeds = groups["seed"].nunique()
    if (seeds != len(cells.SEEDS)).any():
        sys.exit(f"ERROR: some cells do not have {len(cells.SEEDS)} seeds")
    summary = groups[MEASURES].agg(["mean", "min", "max"])
    summary.columns = [f"{m}_{stat}" for m, stat in summary.columns]
    summary.reset_index().to_csv(RESULTS / "summary.csv", index=False)
    print(f"Wrote {RESULTS / 'comparison.csv'} ({len(out)} rows) and {RESULTS / 'summary.csv'} ({len(summary)} rows)")


if __name__ == "__main__":
    main()
