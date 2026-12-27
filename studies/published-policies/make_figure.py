"""Figure of the published policies study.

Reads results/published-policies/runs.csv and writes, in
results/published-policies/:

    figures/policies.pdf        (a) excess of each policy's carbon estimate over the
                                solver's placement, by load; (b) carbon of CarbonEdge
                                relative to carbon greedy on the three bases, by load
    tables/figure-numbers.tex   the bootstrap intervals of panel (b) and the range of
                                the number of instances behind panel (a) at load 0.9,
                                as macros

Panel (a) uses the instances on which the policy rejects as many tasks as the
solver, as the table of the study does. Panel (b) gives the ratio of the mean
carbon of CarbonEdge to that of carbon greedy over the 100 instances of a load,
minus one, with a paired percentile bootstrap interval (10,000 resamples of the
instances, seed 0). The interval was added after the results were known and is
descriptive.

Usage, from the repository root:
    python studies/published-policies/make_figure.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "published-policies"
FIGURE = RESULTS / "figures" / "policies.pdf"
NUMBERS = RESULTS / "tables" / "figure-numbers.tex"
LOADS = [(0.3, "Low"), (0.6, "Mid"), (0.9, "High")]
INSTANCES = 100
# policy, label, colour, hatch
POLICIES = [("carbon-greedy", "Carbon greedy", "#6B6B6B", ""),
            ("carbonedge", "CarbonEdge", "#0072B2", ""),
            ("greenwhisk-text", "GreenWhisk (text)", "#D55E00", "////"),
            ("greenwhisk-pseudocode", "GreenWhisk (pseudocode)", "#A67400", "...")]
# column, label, colour, marker
BASES = [("carbon_dynamic_g", "Dynamic", "#0072B2", "o"),
         ("carbon_attributed_g", "Hosts off when empty", "#D55E00", "^"),
         ("carbon_attributed_edge_always_on_g", "Edge always on", "#009E73", "s")]
RESAMPLES = 10_000


def style():
    plt.rcParams.update({
        "font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False,
        "axes.spines.right": False, "xtick.direction": "out", "ytick.direction": "out",
        "axes.titlelocation": "left", "legend.frameon": False, "pdf.fonttype": 42,
        "ps.fonttype": 42, "savefig.bbox": "tight", "savefig.dpi": 400,
    })


def load_runs():
    path = RESULTS / "runs.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found")
    df = pd.read_csv(path)
    if len(df) != len(LOADS) * INSTANCES * len(POLICIES):
        sys.exit(f"ERROR: {path} has {len(df)} rows, expected {len(LOADS) * INSTANCES * len(POLICIES)}")
    return df


def paired(df, load, policy):
    d = df[(df["load"] == load) & (df["policy"] == policy)].sort_values("seed")
    if len(d) != INSTANCES:
        sys.exit(f"ERROR: runs.csv has {len(d)} rows for load {load}, {policy}")
    return d


def relative(df, rng):
    """Rows of load, basis, ratio of means minus one in percent, and its interval."""
    rows = []
    for load, _ in LOADS:
        cg, ce = paired(df, load, "carbon-greedy"), paired(df, load, "carbonedge")
        if not np.array_equal(cg["seed"].to_numpy(), ce["seed"].to_numpy()):
            sys.exit(f"ERROR: instances of carbon greedy and CarbonEdge differ at load {load}")
        idx = rng.integers(0, INSTANCES, (RESAMPLES, INSTANCES))
        for column, label, _, _ in BASES:
            a, b = ce[column].to_numpy(), cg[column].to_numpy()
            boot = 100.0 * (a[idx].mean(axis=1) / b[idx].mean(axis=1) - 1.0)
            low, high = np.percentile(boot, [2.5, 97.5])
            rows.append({"load": load, "basis": column, "label": label,
                         "value": 100.0 * (a.mean() / b.mean() - 1.0), "low": low, "high": high})
    return pd.DataFrame(rows)


def draw(df, rel):
    style()
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.08, 2.75), layout="constrained",
                               gridspec_kw={"width_ratios": [1.45, 1]})
    width, step = 0.18, 0.2
    for i, (load, _) in enumerate(LOADS):
        for j, (policy, label, colour, hatch) in enumerate(POLICIES):
            v = paired(df, load, policy)["excess_over_exact_pct"].dropna().to_numpy()
            x = i + (j - 1.5) * step
            bp = a.boxplot(v, positions=[x], widths=width, patch_artist=True, whis=(5, 95),
                           showfliers=False, medianprops={"color": "black", "lw": 1.0},
                           whiskerprops={"color": colour, "lw": 0.8},
                           capprops={"color": colour, "lw": 0.8})
            box = bp["boxes"][0]
            box.set(facecolor="white", edgecolor=colour, lw=1.0, hatch=hatch)
            a.plot([x], [v.mean()], marker="D", ms=3.2, color=colour, zorder=4)
            if i == 0:
                box.set_label(label)
    a.set_xticks(range(len(LOADS)), [f"{load:g}" for load, _ in LOADS])
    a.set_xlim(-0.5, len(LOADS) - 0.5)
    a.set_ylim(-15, 330)
    a.set_yticks([0, 100, 200, 300])
    a.set_xlabel("Load")
    a.set_ylabel("Carbon above the solver (%)")
    a.legend(loc="upper right", ncols=1, handlelength=1.4, borderaxespad=0.2)

    offsets = {"carbon_dynamic_g": -0.15, "carbon_attributed_g": 0.0,
               "carbon_attributed_edge_always_on_g": 0.15}
    b.axhline(0.0, color="#6B6B6B", lw=0.8, zorder=0)
    for column, label, colour, marker in BASES:
        r = rel[rel["basis"] == column]
        x = np.arange(len(LOADS)) + offsets[column]
        b.errorbar(x, r["value"], yerr=[r["value"] - r["low"], r["high"] - r["value"]],
                   fmt=marker, color=colour, ms=4, lw=1.0, capsize=2, label=label)
    b.set_xticks(range(len(LOADS)), [f"{load:g}" for load, _ in LOADS])
    b.set_xlim(-0.5, len(LOADS) - 0.5)
    b.set_xlabel("Load")
    b.set_ylabel("CarbonEdge vs carbon greedy (%)")
    b.set_ylim(-7.5, 18)
    b.set_yticks([-5, 0, 5, 10, 15])
    b.legend(loc="upper left", handlelength=1.2, borderaxespad=0.2)
    for ax, letter in ((a, "a"), (b, "b")):
        ax.text(-0.02, 1.04, letter, transform=ax.transAxes, fontsize=10, fontweight="bold",
                ha="right", va="bottom")
    return fig


def write_numbers(df, rel):
    short = {"carbon_dynamic_g": "Dynamic", "carbon_attributed_g": "Attributed",
             "carbon_attributed_edge_always_on_g": "AlwaysOn"}
    names = dict(LOADS)
    lines = ["% Written by studies/published-policies/make_figure.py from results/published-policies; do not edit."]
    for _, r in rel.iterrows():
        stem = f"pubCE{short[r['basis']]}CI{names[r['load']]}"
        lines.append(rf"\newcommand{{\{stem}Low}}{{${r['low']:+.1f}$}}")
        lines.append(rf"\newcommand{{\{stem}High}}{{${r['high']:+.1f}$}}")
    same = [paired(df, 0.9, policy)["excess_over_exact_pct"].notna().sum() for policy, *_ in POLICIES]
    lines.append(rf"\newcommand{{\pubSameMinHigh}}{{{min(same)}}}")
    lines.append(rf"\newcommand{{\pubSameMaxHigh}}{{{max(same)}}}")
    NUMBERS.parent.mkdir(parents=True, exist_ok=True)
    NUMBERS.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    df = load_runs()
    rel = relative(df, np.random.default_rng(0))
    print(rel.round(2).to_string(index=False))
    fig = draw(df, rel)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE)
    plt.close(fig)
    write_numbers(df, rel)
    print(f"wrote {FIGURE} and {NUMBERS}")


if __name__ == "__main__":
    main()
