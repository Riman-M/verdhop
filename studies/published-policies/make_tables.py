"""LaTeX tables and quoted values for the published policies study.

Reads results/published-policies/runs.csv and results/slot-accuracy/machine.csv and
writes, in results/published-policies/tables/:

    bound.tex      each policy against the exact solver, by load
    carbon.tex     accounted carbon on the three bases and share of tasks run at home
    numbers.tex    one macro for each value quoted in the text

Usage, from the repository root:
    python studies/published-policies/make_tables.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results" / "published-policies"
OUT = RESULTS / "tables"
POLICIES = [("carbon-greedy", "Carbon greedy", "CG"), ("carbonedge", "CarbonEdge", "CE"),
            ("greenwhisk-text", "GreenWhisk (text)", "GWT"),
            ("greenwhisk-pseudocode", "GreenWhisk (pseudocode)", "GWP")]
LOADS = [(0.3, "Low"), (0.6, "Mid"), (0.9, "High")]
INSTANCES = 100


def load_runs():
    path = RESULTS / "runs.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found")
    df = pd.read_csv(path)
    if len(df) != len(LOADS) * INSTANCES * len(POLICIES):
        sys.exit(f"ERROR: {path} has {len(df)} rows, expected {len(LOADS) * INSTANCES * len(POLICIES)}")
    m = pd.read_csv(ROOT / "results" / "slot-accuracy" / "machine.csv").iloc[0]
    for k in ["machine", "processor", "logical_cpus", "python", "numpy", "numba", "scipy", "pandas"]:
        found = set(df[k].astype(str))
        if found != {str(m[k])}:
            sys.exit(f"ERROR: runs.csv column {k} holds {sorted(found)}, machine.csv has {m[k]}")
    return df


def group(df, load, policy):
    d = df[(df["load"] == load) & (df["policy"] == policy)]
    if len(d) != INSTANCES:
        sys.exit(f"ERROR: runs.csv has {len(d)} rows for load {load}, {policy}")
    return d


def pct(value):
    return "" if np.isnan(value) else f"{value:.1f}"


def write(name, lines):
    (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def bound_table(df):
    lines = [r"\begin{table}[t]", r"\centering", r"\small", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{Carbon greedy and the rebuilt published policies against the exact solver, "
             r"on the 100 bound check instances per load. Violations of the solver's lower bounds; "
             r"instances where the policy rejects more tasks than the solver, with the mean extra "
             r"rejections over all instances; and, on the instances where it rejects as many, the mean "
             r"and largest excess of its carbon estimate over the solver's placement, in percent.}",
             r"\label{tab:pub-bound}", r"\begin{tabular}{llrrrrrr}", r"\toprule",
             r"Load & Policy & Violations & \multicolumn{2}{c}{More rejections} & "
             r"\multicolumn{3}{c}{Carbon excess (\%)} \\",
             r"\cmidrule(lr){4-5}\cmidrule(lr){6-8}",
             r" & & & Instances & Mean & Instances & Mean & Largest \\", r"\midrule"]
    for i, (load, _) in enumerate(LOADS):
        if i:
            lines.append(r"\addlinespace")
        for j, (policy, label, _) in enumerate(POLICIES):
            d = group(df, load, policy)
            same = d["excess_over_exact_pct"].dropna()
            lines.append(f"{f'{load:g}' if j == 0 else ''} & {label} & {int(d['violation'].sum())} & "
                         f"{int((d['extra_rejections'] > 0).sum())} & {d['extra_rejections'].mean():.1f} & "
                         f"{len(same)} & {pct(same.mean() if len(same) else np.nan)} & "
                         f"{pct(same.max() if len(same) else np.nan)} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    write("bound.tex", lines)


def carbon_table(df):
    lines = [r"\begin{table}[t]", r"\centering", r"\small", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{Accounted carbon of the same placements, mean over the 100 instances per load, "
             r"in grams, on the three accounting bases: dynamic energy only; dynamic plus the idle energy "
             r"of the hosts that are on, with hosts off when empty; and dynamic plus the idle energy of the "
             r"whole edge fleet. The last "
             r"two columns are the mean shares of tasks run at their home site and in a cloud region; "
             r"the other placed tasks ran at another edge site.}",
             r"\label{tab:pub-carbon}", r"\begin{tabular}{llrrrrr}", r"\toprule",
             r" & & & Hosts off & Edge & \multicolumn{2}{c}{Share of tasks} \\",
             r"\cmidrule(lr){6-7}",
             r"Load & Policy & Dynamic & when empty & always on & At home & Cloud \\",
             r"\midrule"]
    for i, (load, _) in enumerate(LOADS):
        if i:
            lines.append(r"\addlinespace")
        for j, (policy, label, _) in enumerate(POLICIES):
            d = group(df, load, policy)
            lines.append(f"{f'{load:g}' if j == 0 else ''} & {label} & {d['carbon_dynamic_g'].mean():.3f} & "
                         f"{d['carbon_attributed_g'].mean():.3f} & "
                         f"{d['carbon_attributed_edge_always_on_g'].mean():.2f} & "
                         f"{d['share_local'].mean():.3f} & {d['share_cloud'].mean():.4f} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    write("carbon.tex", lines)


def numbers(df):
    out = {"Instances": str(len(LOADS) * INSTANCES), "PolicyRuns": f"{len(df):,}".replace(",", "{,}"),
           "Violations": str(int(df["violation"].sum())),
           "CloudSharePctMax": f"{100.0 * df['share_cloud'].max():.2f}"}
    for load, lname in LOADS:
        cg = group(df, load, "carbon-greedy")
        for policy, _, short in POLICIES:
            d = group(df, load, policy)
            same = d["excess_over_exact_pct"].dropna()
            out[f"{short}Excess{lname}"] = pct(same.mean())
            out[f"{short}ExcessMax{lname}"] = pct(same.max())
            out[f"{short}More{lname}"] = str(int((d["extra_rejections"] > 0).sum()))
            out[f"{short}Attributed{lname}"] = f"{d['carbon_attributed_g'].mean():.2f}"
            out[f"{short}Dynamic{lname}"] = f"{d['carbon_dynamic_g'].mean():.2f}"
            if policy != "carbon-greedy":
                rel = 100.0 * (d["carbon_attributed_g"].mean() / cg["carbon_attributed_g"].mean() - 1.0)
                out[f"{short}AttributedVsCG{lname}"] = f"${rel:+.1f}$"
                rel_d = 100.0 * (d["carbon_dynamic_g"].mean() / cg["carbon_dynamic_g"].mean() - 1.0)
                out[f"{short}DynamicVsCG{lname}"] = f"${rel_d:+.1f}$"
    always_on = df.groupby(["load", "seed"])["carbon_attributed_edge_always_on_g"]
    spread = 100.0 * (always_on.max() / always_on.min() - 1.0)
    out["AlwaysOnSpreadMax"] = f"{spread.max():.2f}"
    lines = ["% Written by studies/published-policies/make_tables.py from results/published-policies; do not edit."]
    lines += [rf"\newcommand{{\pub{name}}}{{{value}}}" for name, value in out.items()]
    write("numbers.tex", lines)
    return out


def main():
    df = load_runs()
    OUT.mkdir(parents=True, exist_ok=True)
    bound_table(df)
    carbon_table(df)
    out = numbers(df)
    print(f"wrote {len(out)} values and two tables to {OUT}")
    for name, value in out.items():
        print(f"  \\pub{name} = {value}")


if __name__ == "__main__":
    main()
