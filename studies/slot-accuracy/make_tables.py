"""LaTeX tables and quoted values for the slot accuracy results.

Reads results/slot-accuracy/runs.csv, comparison.csv, summary.csv and
machine.csv (from record_machine.py) and
writes, in results/slot-accuracy/tables/:

    rejection-difference.tex     slotted minus event-level rejection rate (percentage points)
    same-outcome.tex             share of tasks with the same outcome (percent)
    dynamic-energy.tex           relative difference in dynamic energy (percent)
    dynamic-carbon.tex           relative difference in dynamic carbon (percent)
    attributed-carbon.tex        relative difference in attributed carbon, hosts off when empty (percent)
    edge-always-on-carbon.tex    relative difference in attributed carbon, edge fleet always on (percent)
    runtime.tex                  mean runtime of each model and the ratio between them
    numbers.tex                  one macro for each value quoted in the text

Every table cell is the mean over the five seeds. Each caption gives the
largest range over seeds found in that table.

Usage, from the repository root:
    python studies/slot-accuracy/make_tables.py
"""

import sys

import pandas as pd

import cells

RESULTS = cells.ROOT / "results" / "slot-accuracy"
OUT = RESULTS / "tables"
FAMILIES = [("sub-second", "Sub-second"), ("ten-second", "Ten-second"),
            ("minutes", "Minutes"), ("azure", "Azure trace")]
POLICIES = [("local-only", "Local only"), ("latency-greedy", "Latency greedy"),
            ("carbon-greedy", "Carbon greedy")]
SLOTS = [1.0, 10.0, 60.0]

# measure column, scale, decimals, file stem, caption
TABLES = [
    ("rejection_rate_diff", 100, 2, "rejection-difference",
     "Rejection rate of the slotted model minus that of the event-level model, in percentage points. "
     "A negative value means that the slotted model rejects fewer tasks."),
    ("same_outcome_share", 100, 1, "same-outcome",
     "Share of tasks, in percent, that the slotted and the event-level model send to the same site "
     "or both reject."),
    ("rel_diff_dynamic_energy", 100, 1, "dynamic-energy",
     "Relative difference in dynamic energy (site PUE times IT dynamic energy, plus transmission), "
     "slotted against event-level, in percent."),
    ("rel_diff_carbon_dynamic", 100, 1, "dynamic-carbon",
     "Relative difference in dynamic carbon, slotted against event-level, in percent."),
    ("rel_diff_carbon_attributed", 100, 1, "attributed-carbon",
     "Relative difference in attributed carbon with hosts off when empty, slotted against "
     "event-level, in percent."),
    ("rel_diff_carbon_edge_always_on", 100, 1, "edge-always-on-carbon",
     "Relative difference in attributed carbon with the edge fleet always on, slotted against "
     "event-level, in percent."),
]


def load(name):
    path = RESULTS / name
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found")
    return pd.read_csv(path)


def fmt(value, decimals, signed=True):
    text = f"{value:+.{decimals}f}" if signed else f"{value:.{decimals}f}"
    if float(text) == 0:
        text = f"{0:.{decimals}f}"
    return text.replace("-", "$-$").replace("+", "$+$")


def grid_table(summary, column, scale, decimals, stem, caption):
    s = summary.set_index(["family", "load", "policy", "slot_s"])
    spread = float(((s[f"{column}_max"] - s[f"{column}_min"]) * scale).max())
    signed = column != "same_outcome_share"
    lines = [r"\begin{table}[t]", r"\centering", r"\footnotesize", r"\setlength{\tabcolsep}{3.5pt}",
             rf"\caption{{{caption} Values are means over five seeds; across this table the "
             rf"seeds differ by at most {fmt(spread, decimals, signed=False)}.}}",
             rf"\label{{tab:slot-{stem}}}",
             r"\begin{tabular}{ll" + "r" * 9 + "}", r"\toprule",
             " & & " + " & ".join(rf"\multicolumn{{3}}{{c}}{{{label}}}" for _, label in POLICIES) + r" \\",
             r"\cmidrule(lr){3-5}\cmidrule(lr){6-8}\cmidrule(lr){9-11}",
             r"Family & Load & " + " & ".join(["1 s", "10 s", "60 s"] * 3) + r" \\", r"\midrule"]
    for f, (family, label) in enumerate(FAMILIES):
        for i, load_value in enumerate(cells.LOADS):
            cells_text = []
            for policy, _ in POLICIES:
                for slot in SLOTS:
                    key = (family, load_value, policy, slot)
                    if key not in s.index:
                        sys.exit(f"ERROR: summary.csv has no row for {key}")
                    cells_text.append(fmt(s.at[key, f"{column}_mean"] * scale, decimals, signed))
            name = label if i == 0 else ""
            lines.append(f"{name} & {load_value:.1f} & " + " & ".join(cells_text) + r" \\")
        if f < len(FAMILIES) - 1:
            lines.append(r"\addlinespace")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    (OUT / f"{stem}.tex").write_text("\n".join(lines), encoding="utf-8")


LATEX_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "_": r"\_",
                 "#": r"\#", "$": r"\$", "{": r"\{", "}": r"\}"}


def latex_text(value):
    return "".join(LATEX_SPECIAL.get(char, char) for char in value)


def machine_text():
    m = load("machine.csv").iloc[0]
    return (f"{latex_text(str(m['processor_name']))}, {m['physical_cores']} cores, {m['memory_gib']:g} GiB of memory, "
            f"{m['os']}, Python {m['python']}, NumPy {m['numpy']}, Numba {m['numba']}")


def runtime_table(comparison):
    event = (comparison.drop_duplicates(["family", "load", "seed", "policy"])
             .groupby(["family", "load"])["runtime_event_s"].mean())
    slotted = comparison.groupby(["family", "load", "slot_s"])["runtime_slotted_s"].mean()
    lines = [r"\begin{table}[t]", r"\centering", r"\small",
             r"\caption{Mean runtime in seconds of one placement with its accounting, over the three "
             r"policies and five seeds, and the ratio of the event-level runtime to the slotted "
             r"runtime at 1 s slots. Both models ran in one process on the same machine ("
             + machine_text() + ").}",
             r"\label{tab:slot-runtime}",
             r"\begin{tabular}{llrrrrr}", r"\toprule",
             r" & & & \multicolumn{3}{c}{Slotted} & \\", r"\cmidrule(lr){4-6}",
             r"Family & Load & Event-level & 1 s & 10 s & 60 s & Ratio \\", r"\midrule"]
    for f, (family, label) in enumerate(FAMILIES):
        for i, load_value in enumerate(cells.LOADS):
            e = event[(family, load_value)]
            sl = [slotted[(family, load_value, slot)] for slot in SLOTS]
            name = label if i == 0 else ""
            lines.append(f"{name} & {load_value:.1f} & {e:.2f} & " + " & ".join(f"{v:.3f}" for v in sl)
                         + f" & {e / sl[0]:.0f}" + r" \\")
        if f < len(FAMILIES) - 1:
            lines.append(r"\addlinespace")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    (OUT / "runtime.tex").write_text("\n".join(lines), encoding="utf-8")


def numbers(runs, comparison, summary):
    s = summary.set_index(["family", "load", "policy", "slot_s"])
    ev = (runs[runs["model"] == "event-level"]
          .groupby(["family", "load", "policy"])["rejection_rate"].mean())
    out = {}

    def pct(family, load_value, policy, slot, column, decimals=1, scale=100, signed=True):
        return fmt(s.at[(family, load_value, policy, slot), f"{column}_mean"] * scale, decimals, signed)

    # rejection
    out["EventRejSubLocal"] = fmt(ev[("sub-second", 0.9, "local-only")] * 100, 1, signed=False)
    out["EventRejAzureLocal"] = fmt(ev[("azure", 0.9, "local-only")] * 100, 1, signed=False)
    for slot, tag in zip(SLOTS, ["One", "Ten", "Sixty"]):
        out[f"RejSubLocal{tag}"] = pct("sub-second", 0.9, "local-only", slot, "rejection_rate_diff", 2)
        out[f"RejTenLocal{tag}"] = pct("ten-second", 0.9, "local-only", slot, "rejection_rate_diff", 2)
        out[f"RejMinLocal{tag}"] = pct("minutes", 0.9, "local-only", slot, "rejection_rate_diff", 2)
        out[f"RejAzureLocal{tag}"] = pct("azure", 0.9, "local-only", slot, "rejection_rate_diff", 2)
    rej = summary["rejection_rate_diff_mean"] * 100
    out["RejCells"] = str(len(summary))
    out["RejPositiveCells"] = str(int((rej > 0).sum()))
    out["RejPositiveMax"] = fmt(rej.max(), 2)
    moving = summary[summary["policy"] != "local-only"]["rejection_rate_diff_mean"].abs() * 100
    out["MoveRejMax"] = fmt(moving.max(), 2, signed=False)
    # same outcome
    first = summary[(summary["load"] == 0.3) & (summary["family"] != "azure")
                    & (summary["policy"] != "carbon-greedy")]
    out["SameLowLoadMin"] = fmt(first["same_outcome_share_min"].min() * 100, 1, signed=False)
    cg = summary[summary["policy"] == "carbon-greedy"]
    cg1 = cg[cg["slot_s"] == 1.0]
    out["SameCarbonOneMin"] = fmt(cg1["same_outcome_share_mean"].min() * 100, 1, signed=False)
    out["SameCarbonOneMax"] = fmt(cg1["same_outcome_share_mean"].max() * 100, 1, signed=False)
    out["SameCarbonTenSixty"] = pct("ten-second", 0.9, "carbon-greedy", 60.0, "same_outcome_share", 1, signed=False)
    out["SameCarbonMinSixty"] = pct("minutes", 0.9, "carbon-greedy", 60.0, "same_outcome_share", 1, signed=False)
    # energy
    for slot, tag in zip(SLOTS, ["One", "Ten", "Sixty"]):
        out[f"EnergySubLowLocal{tag}"] = pct("sub-second", 0.3, "local-only", slot, "rel_diff_dynamic_energy")
        out[f"EnergySubHighLocal{tag}"] = pct("sub-second", 0.9, "local-only", slot, "rel_diff_dynamic_energy")
    m = summary[summary["family"] == "minutes"]["rel_diff_dynamic_energy_mean"].abs() * 100
    out["EnergyMinutesMax"] = fmt(m.max(), 1, signed=False)
    energy = summary["rel_diff_dynamic_energy_mean"].abs() * 100
    out["EnergyWithinOne"] = str(int((energy <= 1.0).sum()))
    longer = summary[summary["family"].isin(["ten-second", "minutes"]) & (summary["slot_s"] == 1.0)]
    out["EnergyOneLongMax"] = fmt(longer["rel_diff_dynamic_energy_mean"].abs().max() * 100, 1, signed=False)
    out["CarbonOneLongMax"] = fmt(longer["rel_diff_carbon_dynamic_mean"].abs().max() * 100, 1, signed=False)
    minutes60 = summary[(summary["family"] == "minutes") & (summary["slot_s"] == 60.0)]
    out["CarbonMinutesSixtyMax"] = fmt(minutes60["rel_diff_carbon_dynamic_mean"].abs().max() * 100, 1, signed=False)
    one = summary[summary["slot_s"] == 1.0]
    out["EnergyOneMax"] = fmt(one["rel_diff_dynamic_energy_mean"].abs().max() * 100, 1, signed=False)
    out["CarbonOneMax"] = fmt(one["rel_diff_carbon_dynamic_mean"].abs().max() * 100, 1, signed=False)
    dynamic = summary["rel_diff_carbon_dynamic_mean"].abs() * 100
    out["CarbonWithinOne"] = str(int((dynamic <= 1.0).sum()))
    # carbon
    for slot, tag in zip(SLOTS, ["One", "Ten", "Sixty"]):
        out[f"CarbonSubCarbon{tag}"] = pct("sub-second", 0.3, "carbon-greedy", slot, "rel_diff_carbon_dynamic")
        out[f"AttrSubCarbon{tag}"] = pct("sub-second", 0.3, "carbon-greedy", slot, "rel_diff_carbon_attributed", 0)
        out[f"AttrAzureCarbon{tag}"] = pct("azure", 0.3, "carbon-greedy", slot, "rel_diff_carbon_attributed", 0)
        out[f"AttrSubLatency{tag}"] = pct("sub-second", 0.9, "latency-greedy", slot, "rel_diff_carbon_attributed")
    ev_runs = runs[(runs["family"] == "sub-second") & (runs["load"] == 0.9)
                   & (runs["policy"] == "latency-greedy")]
    trans_event = ev_runs[ev_runs["model"] == "event-level"]["transmission_j"].mean()
    trans_one = ev_runs[(ev_runs["model"] == "slotted") & (ev_runs["slot_s"] == 1.0)]["transmission_j"].mean()
    out["TransSubLatencyRatio"] = f"{trans_event / trans_one:.1f}"
    out["CarbonAzureCarbonSixty"] = pct("azure", 0.3, "carbon-greedy", 60.0, "rel_diff_carbon_dynamic")
    cgd = cg["rel_diff_carbon_dynamic_mean"]
    out["CarbonCarbonNegative"] = str(int((cgd < 0).sum()))
    out["CarbonCarbonCells"] = str(len(cg))
    always = summary["rel_diff_carbon_edge_always_on_mean"] * 100
    out["AlwaysWithinOne"] = str(int((always.abs() <= 1.0).sum()))
    out["AlwaysMin"] = fmt(always.min(), 1)
    out["AlwaysMax"] = fmt(always.max(), 1)
    attributed = summary["rel_diff_carbon_attributed_mean"].abs() * 100
    out["AttrWithinOne"] = str(int((attributed <= 1.0).sum()))
    # runtime
    ratio = summary["runtime_event_s_mean"] / summary["runtime_slotted_s_mean"]
    out["RatioMin"] = f"{ratio.min():.0f}"
    out["RatioMax"] = f"{ratio.max():.0f}"
    out["EventMaxS"] = f"{summary['runtime_event_s_mean'].max():.0f}"
    out["SlottedMaxS"] = f"{summary['runtime_slotted_s_mean'].max():.2f}"
    out["TotalHours"] = f"{runs['runtime_s'].sum() / 3600:.2f}"
    out["Runs"] = str(len(runs))

    lines = ["% Written by studies/slot-accuracy/make_tables.py from results/slot-accuracy; do not edit."]
    lines += [rf"\newcommand{{\slot{name}}}{{{value}}}" for name, value in out.items()]
    (OUT / "numbers.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main():
    runs, comparison, summary = load("runs.csv"), load("comparison.csv"), load("summary.csv")
    expected = len(FAMILIES) * len(cells.LOADS) * len(POLICIES) * len(SLOTS)
    if len(summary) != expected:
        sys.exit(f"ERROR: summary.csv has {len(summary)} rows, expected {expected}")
    OUT.mkdir(parents=True, exist_ok=True)
    for spec in TABLES:
        grid_table(summary, *spec)
    runtime_table(comparison)
    values = numbers(runs, comparison, summary)
    print(f"Wrote {len(TABLES) + 1} tables and {len(values)} quoted values in {OUT}")


if __name__ == "__main__":
    main()
