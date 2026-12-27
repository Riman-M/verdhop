"""LaTeX tables and quoted values for the verification results.

Reads results/verification/{engine-agreement,bound-check,leaf-check}.csv and
results/slot-accuracy/machine.csv and writes, in results/verification/tables/:

    engine-agreement.tex   compiled against reference engine of the slotted model, by duration family
    exact-solver.tex       the solver's outcome on the bound check instances, by load
    bound-check.tex        each policy against the solver, by load
    leaf-check.tex         verdhop's event-level model against LEAF, by load
    numbers.tex            one macro for each value quoted in the text

Run times recorded in engine-agreement.csv are not used: the plan sets no measure
of time for this study, and one pair (sub-second, load 0.3, seed 1, 10 s slots,
drift-plus-penalty) took 10,992 s on the plain Python version, where the same pair
took 18.6 to 20.7 s on the other four seeds, which points to the machine pausing.

Usage, from the repository root:
    python studies/verification/make_tables.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from verdhop.power import load_host_types

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "studies" / "slot-accuracy"))
import cells  # noqa: E402
RESULTS = ROOT / "results" / "verification"
OUT = RESULTS / "tables"
FAMILIES = [("sub-second", "Sub-second"), ("ten-second", "Ten-second"), ("minutes", "Minutes"),
            ("azure", "Azure Functions")]
POLICIES = [("local-only", "Local only"), ("cloud-only", "Cloud only"),
            ("latency-greedy", "Latency greedy"), ("carbon-greedy", "Carbon greedy"),
            ("drift-plus-penalty", "Drift plus penalty")]
LOADS = [(0.3, "Low"), (0.6, "Mid"), (0.9, "High")]
EXPECTED = {"engine-agreement.csv": 900, "bound-check.csv": 1500, "leaf-check.csv": 150}
LATEX_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "_": r"\_",
                 "#": r"\#", "$": r"\$", "{": r"\{", "}": r"\}"}


def latex_text(value):
    return "".join(LATEX_SPECIAL.get(char, char) for char in value)


def load(name):
    path = RESULTS / name
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found")
    df = pd.read_csv(path)
    if len(df) != EXPECTED[name]:
        sys.exit(f"ERROR: {path} has {len(df)} rows, expected {EXPECTED[name]}")
    return df


def check_machine(frames):
    """Every row comes from the machine recorded in results/slot-accuracy/machine.csv."""
    m = pd.read_csv(ROOT / "results" / "slot-accuracy" / "machine.csv").iloc[0]
    keys = ["machine", "processor", "logical_cpus", "python", "numpy", "numba", "scipy", "pandas"]
    for name, df in frames.items():
        for k in keys:
            found = set(df[k].astype(str))
            if found != {str(m[k])}:
                sys.exit(f"ERROR: {name} column {k} holds {sorted(found)}, machine.csv has {m[k]}")
    return (f"{latex_text(str(m['processor_name']))}, {m['physical_cores']} cores, "
            f"{m['memory_gib']:g} GiB, {m['os']}, Python {m['python']}")


def sci(value):
    """A non-negative value as 0 or as m x 10^e, in math mode."""
    if value == 0:
        return "0"
    mantissa, exponent = f"{value:.1e}".split("e")
    return rf"${mantissa} \times 10^{{{int(exponent)}}}$"


def count(n):
    return f"{n:,.0f}".replace(",", "{,}")


def span(lo, hi):
    return count(lo) if lo == hi else f"{count(lo)} to {count(hi)}"


def write(name, lines):
    (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def engine_table(ea, machine):
    lines = [r"\begin{table}[t]", r"\centering", r"\small", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{Compiled against reference engine of the slotted model: tasks per run "
             r"(arrivals in the first 30 minutes), pairs of runs (3 loads, 5 seeds, 3 slot lengths and "
             r"5 policies per family), pairs in agreement, the largest number of tasks placed "
             r"differently, and the largest relative difference in the capacity ledger and in the "
             r"accounting outputs. Runs on one machine (" + machine + r").}",
             r"\label{tab:ver-engine}", r"\begin{tabular}{lrrrrrr}", r"\toprule",
             r"Family & Tasks & Pairs & Agree & Placed differently & Ledger & Outputs \\", r"\midrule"]
    for family, label in FAMILIES:
        d = ea[ea["family"] == family]
        lines.append(f"{label} & {span(d['tasks'].min(), d['tasks'].max())} & {len(d)} & "
                     f"{int(d['agree'].sum())} & {int(d['placements_differing'].max())} & "
                     f"{sci(d['ledger_max_rel_diff'].max())} & {sci(d['output_max_rel_diff'].max())} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    write("engine-agreement.tex", lines)


def solver_table(inst):
    lines = [r"\begin{table}[t]", r"\centering", r"\small",
             r"\caption{Exact solver on the bound check instances (100 per load, 60~s per stage): "
             r"tasks per instance, instances solved to optimality in each stage, the largest number of "
             r"rejected tasks, and the median and largest relative gap of the carbon stage at the end.}",
             r"\label{tab:ver-solver}", r"\begin{tabular}{lrrrrrr}", r"\toprule",
             r"Load & Tasks & \multicolumn{2}{c}{Optimal} & Rejected & \multicolumn{2}{c}{Gap} \\",
             r"\cmidrule(lr){3-4}\cmidrule(lr){6-7}",
             r" & & Rejections & Carbon & & Median & Largest \\", r"\midrule"]
    for load, _ in LOADS:
        d = inst[inst["load"] == load]
        lines.append(f"{load:g} & {span(d['tasks'].min(), d['tasks'].max())} & "
                     f"{int((d['exact_status_rejections'] == 'optimal').sum())} & "
                     f"{int((d['exact_status_carbon'] == 'optimal').sum())} & "
                     f"{int(d['exact_rejected'].max())} & {sci(d['mip_gap'].median())} & "
                     f"{sci(d['mip_gap'].max())} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    write("exact-solver.tex", lines)


def pct(value):
    return "" if np.isnan(value) else f"{value:.1f}"


def bound_table(bc):
    lines = [r"\begin{table}[t]", r"\centering", r"\small", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{Online policies against the exact solver on 100 instances per load. "
             r"Violations of the solver's lower bounds; instances where the policy rejects more tasks "
             r"than the solver, with the mean extra rejections over all instances; and, on the instances "
             r"where it rejects as many, the mean and largest excess of its carbon estimate over the "
             r"solver's placement, in percent.}",
             r"\label{tab:ver-bound}", r"\begin{tabular}{llrrrrrr}", r"\toprule",
             r"Load & Policy & Violations & \multicolumn{2}{c}{More rejections} & "
             r"\multicolumn{3}{c}{Carbon excess (\%)} \\",
             r"\cmidrule(lr){4-5}\cmidrule(lr){6-8}",
             r" & & & Instances & Mean & Instances & Mean & Largest \\", r"\midrule"]
    for i, (load, _) in enumerate(LOADS):
        if i:
            lines.append(r"\addlinespace")
        for j, (policy, label) in enumerate(POLICIES):
            d = bc[(bc["load"] == load) & (bc["policy"] == policy)]
            if len(d) != 100:
                sys.exit(f"ERROR: bound-check.csv has {len(d)} rows for load {load}, {policy}")
            same = d["excess_over_exact_pct"].dropna()
            lines.append(f"{f'{load:g}' if j == 0 else ''} & {label} & {int(d['violation'].sum())} & "
                         f"{int((d['extra_rejections'] > 0).sum())} & {d['extra_rejections'].mean():.1f} & "
                         f"{len(same)} & {pct(same.mean() if len(same) else np.nan)} & "
                         f"{pct(same.max() if len(same) else np.nan)} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    write("bound-check.tex", lines)


def leaf_table(lk, cases):
    lines = [r"\begin{table}[t]", r"\centering", r"\footnotesize", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{The event-level model against LEAF 0.4.2, ten cases per load over one hour "
             r"on five edge sites: tasks per case, tasks rejected and tasks placed away from home, the "
             r"largest relative difference in dynamic energy (per site) and network energy (per home "
             r"site), and the cases where the slotted model with 1~s slots places every task as the "
             r"event-level model does.}",
             r"\label{tab:ver-leaf}", r"\begin{tabular}{lrrrrrr}", r"\toprule",
             r"Load & Tasks & Rejected & Away from home & Dynamic & Network & Same placements \\",
             r"\midrule"]
    for load, _ in LOADS:
        d, c = lk[lk["load"] == load], cases[cases["load"] == load]
        lines.append(f"{load:g} & {span(c['tasks'].min(), c['tasks'].max())} & "
                     f"{span(c['rejected'].min(), c['rejected'].max())} & "
                     f"{span(c['away'].min(), c['away'].max())} & {sci(d['dynamic_rel_diff'].max())} & "
                     f"{sci(d['network_rel_diff'].max())} & {int(c['same'].sum())} of {len(c)} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    write("leaf-check.tex", lines)


def numbers(ea, bc, inst, lk, cases):
    out = {}
    out["Pairs"] = count(len(ea))
    out["PairsAgree"] = count(int(ea["agree"].sum()))
    out["PlacedDifferently"] = str(int(ea["placements_differing"].max()))
    out["OutputsPerPair"] = str(int(ea["outputs_compared"].max()))
    out["EngineLargestDiff"] = sci(max(ea["ledger_max_rel_diff"].max(), ea["output_max_rel_diff"].max()))
    out["EngineTasksMin"] = count(ea["tasks"].min())
    out["EngineTasksMax"] = count(ea["tasks"].max())
    out["Instances"] = count(len(inst))
    out["PolicyRuns"] = count(len(bc))
    out["Violations"] = str(int(bc["violation"].sum()))
    out["BoundTasksMin"] = count(inst["tasks"].min())
    out["BoundTasksMax"] = count(inst["tasks"].max())
    out["StageOneOptimal"] = str(int((inst["exact_status_rejections"] == "optimal").sum()))
    out["SolverRejectedMax"] = str(int(inst["exact_rejected"].max()))
    out["TimeLimitAll"] = str(int((inst["exact_status_carbon"] != "optimal").sum()))
    out["GapMax"] = sci(inst["mip_gap"].max())
    for load, name in LOADS:
        i = inst[inst["load"] == load]
        out[f"TimeLimit{name}"] = str(int((i["exact_status_carbon"] != "optimal").sum()))
        out[f"GapMedian{name}"] = sci(i["mip_gap"].median())
        for policy, short in [("carbon-greedy", "CG"), ("local-only", "LO"), ("latency-greedy", "LG")]:
            d = bc[(bc["load"] == load) & (bc["policy"] == policy)]
            same = d["excess_over_exact_pct"].dropna()
            out[f"{short}More{name}"] = str(int((d["extra_rejections"] > 0).sum()))
            out[f"{short}MoreMax{name}"] = str(int(d["extra_rejections"].max()))
            out[f"{short}Same{name}"] = str(len(same))
            out[f"{short}Excess{name}"] = pct(same.mean()) if len(same) else ""
            out[f"{short}ExcessMax{name}"] = pct(same.max()) if len(same) else ""
            out[f"{short}ExcessMin{name}"] = pct(same.min()) if len(same) else ""
    gap = (bc["excess_over_bound_pct"] - bc["excess_over_exact_pct"]).dropna()
    out["ExcessBoundSpread"] = f"{gap.max():.2f}"
    hosts = load_host_types(pd.read_csv(ROOT / "inputs" / "host-types.csv"),
                            pd.read_csv(ROOT / "inputs" / "specpower-curves.csv"))
    speed = hosts["cloud"].ops_per_core / hosts["edge"].ops_per_core
    median = cells.MEDIAN_S["ten-second"]
    out["CloudSpeed"] = f"{speed:.3f}"
    out["CloudExtraMedianS"] = f"{median / speed - median:.2f}"
    out["AllowanceMs"] = str(cells.ALLOWANCE_MS)
    cloud = bc[bc["policy"] == "cloud-only"]
    share = cloud["policy_rejected"] / cloud["tasks"]
    out["CloudRejectedShareMin"] = f"{100 * share.min():.1f}"
    cg = bc[bc["policy"] == "carbon-greedy"].set_index(["load", "seed"])
    dpp = bc[bc["policy"] == "drift-plus-penalty"].set_index(["load", "seed"])
    same_score = ((cg["policy_rejected"] == dpp["policy_rejected"])
                  & np.isclose(cg["policy_carbon_g"], dpp["policy_carbon_g"], rtol=1e-12, atol=0))
    out["DppSameAsCG"] = str(int(same_score.sum()))
    out["LeafCases"] = str(len(cases))
    out["LeafRows"] = str(len(lk))
    out["LeafAgree"] = str(int(lk["agree"].sum()))
    out["LeafTasksMin"] = count(cases["tasks"].min())
    out["LeafTasksMax"] = count(cases["tasks"].max())
    out["LeafDynamicMax"] = sci(lk["dynamic_rel_diff"].max())
    out["LeafNetworkMax"] = sci(lk["network_rel_diff"].max())
    out["LeafSlottedSame"] = str(int(cases["same"].sum()))
    out["LeafSlottedDiffMax"] = sci(lk["slotted_dynamic_rel_diff"].max())
    high = cases[cases["load"] == 0.9]
    out["LeafRejectedHighMin"] = count(high["rejected"].min())
    out["LeafRejectedHighMax"] = count(high["rejected"].max())
    out["LeafMeasurements"] = count(int(lk["leaf_measurements"].iloc[0]))
    lines = ["% Written by studies/verification/make_tables.py from results/verification; do not edit."]
    lines += [rf"\newcommand{{\ver{name}}}{{{value}}}" for name, value in out.items()]
    write("numbers.tex", lines)
    return out


def main():
    ea, bc, lk = load("engine-agreement.csv"), load("bound-check.csv"), load("leaf-check.csv")
    machine = check_machine({"engine-agreement.csv": ea, "bound-check.csv": bc, "leaf-check.csv": lk})
    if set(lk["leaf_measurements"]) != {7200}:
        sys.exit("ERROR: leaf-check.csv holds cases with other than 7,200 measurements")
    inst = bc.drop_duplicates(["load", "seed"])
    if len(inst) != 300:
        sys.exit(f"ERROR: bound-check.csv holds {len(inst)} instances, expected 300")
    cases = (lk.groupby(["load", "seed"])
               .agg(tasks=("tasks", "first"), placed=("placed", "first"), away=("sent_away", "sum"),
                    same=("slotted_same_placements", "all"))
               .reset_index())
    cases["rejected"] = cases["tasks"] - cases["placed"]
    OUT.mkdir(parents=True, exist_ok=True)
    engine_table(ea, machine)
    solver_table(inst)
    bound_table(bc)
    leaf_table(lk, cases)
    out = numbers(ea, bc, inst, lk, cases)
    print(f"wrote {len(out)} values and four tables to {OUT}")
    for name, value in out.items():
        print(f"  \\ver{name} = {value}")


if __name__ == "__main__":
    main()
