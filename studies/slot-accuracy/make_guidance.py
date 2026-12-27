"""Which slot lengths keep the slotted model within a set error, by task family.

This is an exploratory reading of the slot accuracy results: the thresholds
below were chosen on 27 December 2026, after the results were known, and are
not part of PLAN.md.

For each task family and each measure, it finds the worst error over the
three loads and three policies, using the mean over five seeds from
summary.csv. A slot length passes if that worst error is within the
threshold. The table gives the longest tested slot length that passes
together with every shorter tested slot length; "none" means that even the
shortest tested slot length fails, so the event-level model is needed for
that measure.

Thresholds: 1 percentage point for the rejection rate and 1 percent for
energy and carbon.

Writes, from results/slot-accuracy/summary.csv:
    results/slot-accuracy/guidance.csv           worst error of every family, measure and slot length
    results/slot-accuracy/tables/guidance.tex    the table
    results/slot-accuracy/tables/guidance-numbers.tex   one macro per value quoted in the text

Usage, from the repository root:
    python studies/slot-accuracy/make_guidance.py
"""

import sys

import pandas as pd

import cells

RESULTS = cells.ROOT / "results" / "slot-accuracy"
OUT = RESULTS / "tables"
FAMILIES = [("sub-second", "Sub-second", "Sub"), ("ten-second", "Ten-second", "Ten"),
            ("minutes", "Minutes", "Min"), ("azure", "Azure trace", "Azure")]
SLOTS = [1.0, 10.0, 60.0]
REJECTION_PP = 1.0
ENERGY_PCT = 1.0
# summary column, label, macro name part, threshold, unit
MEASURES = [
    ("rejection_rate_diff", "Rejections", "Rej", REJECTION_PP, "pp"),
    ("rel_diff_dynamic_energy", "Dynamic energy", "DynEnergy", ENERGY_PCT, "%"),
    ("rel_diff_carbon_dynamic", "Dynamic carbon", "DynCarbon", ENERGY_PCT, "%"),
    ("rel_diff_carbon_attributed", "Hosts off when empty", "Attributed", ENERGY_PCT, "%"),
    ("rel_diff_carbon_edge_always_on", "Edge always on", "AlwaysOn", ENERGY_PCT, "%"),
]


def slot_text(slot):
    return "none" if slot is None else f"{slot:g} s"


def main():
    path = RESULTS / "summary.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found")
    summary = pd.read_csv(path)
    expected = len(FAMILIES) * len(cells.LOADS) * 3 * len(SLOTS)
    if len(summary) != expected:
        sys.exit(f"ERROR: {path} has {len(summary)} rows, expected {expected}")
    if sorted(summary["slot_s"].unique()) != SLOTS:
        sys.exit(f"ERROR: {path} has slot lengths {sorted(summary['slot_s'].unique())}, expected {SLOTS}")

    rows, choice = [], {}
    for family, _, _ in FAMILIES:
        f = summary[summary["family"] == family]
        if len(f) != len(cells.LOADS) * 3 * len(SLOTS):
            sys.exit(f"ERROR: {path}: {len(f)} rows for family {family}")
        for column, _, _, threshold, _ in MEASURES:
            best, prefix = None, True
            for slot in SLOTS:
                worst = float(f.loc[f["slot_s"] == slot, f"{column}_mean"].abs().max() * 100)
                passed = worst <= threshold
                rows.append({"family": family, "measure": column, "slot_s": slot,
                             "worst_abs_error": worst, "threshold": threshold, "passes": passed})
                prefix = prefix and passed
                if prefix:
                    best = slot
            choice[family, column] = best
    table = pd.DataFrame(rows)
    table.to_csv(RESULTS / "guidance.csv", index=False)

    OUT.mkdir(parents=True, exist_ok=True)
    header = " & ".join(["Family"] + [m[1] for m in MEASURES])
    lines = [r"\begin{table}[t]", r"\centering", r"\footnotesize", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{Longest slot length, among 1, 10 and 60 s, at which the slotted model stays "
             rf"within {REJECTION_PP:g} percentage point of the event-level rejection rate and within "
             rf"{ENERGY_PCT:g} percent of its energy and carbon, for this and every shorter slot length. "
             r"The error is the largest over the three loads and three policies of the mean over five "
             r"seeds. ``None'' means that 1 s slots already exceed the threshold. These thresholds "
             r"were chosen after the results were known.}",
             r"\label{tab:slot-guidance}",
             r"\begin{tabular}{l" + "c" * len(MEASURES) + "}", r"\toprule", header + r" \\", r"\midrule"]
    for family, label, _ in FAMILIES:
        cells_ = [slot_text(choice[family, m[0]]).replace("none", "None") for m in MEASURES]
        lines.append(" & ".join([label] + cells_) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    (OUT / "guidance.tex").write_text("\n".join(lines), encoding="utf-8")

    macros = ["% Written by studies/slot-accuracy/make_guidance.py from results/slot-accuracy; do not edit.",
              rf"\newcommand{{\guideRejThreshold}}{{{REJECTION_PP:g}}}",
              rf"\newcommand{{\guideEnergyThreshold}}{{{ENERGY_PCT:g}}}"]
    for family, _, short in FAMILIES:
        for column, _, part, _, _ in MEASURES:
            macros.append(rf"\newcommand{{\guide{short}{part}}}{{{slot_text(choice[family, column])}}}")
            for slot in SLOTS:
                worst = table[(table["family"] == family) & (table["measure"] == column)
                              & (table["slot_s"] == slot)]
                name = {1.0: "One", 10.0: "Ten", 60.0: "Sixty"}[slot]
                macros.append(rf"\newcommand{{\guide{short}{part}Worst{name}}}"
                              rf"{{{worst['worst_abs_error'].iloc[0]:.2f}}}")
    (OUT / "guidance-numbers.tex").write_text("\n".join(macros) + "\n", encoding="utf-8")

    print(f"wrote {len(table)} rows, the table and {len(macros) - 1} values to {OUT}")
    for family, label, _ in FAMILIES:
        print(f"  {label}: " + ", ".join(f"{m[1]} {slot_text(choice[family, m[0]])}" for m in MEASURES))


if __name__ == "__main__":
    main()
