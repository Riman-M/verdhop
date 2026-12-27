"""Figure of placement rate and exact solve time against the number of tasks.

Reads results/performance/summary.csv and writes
results/performance/figures/scaling.pdf with two panels: (a) tasks placed per
second by each model and policy, medians of three repeats; (b) solve time of
the exact solver, both stages together.

Usage, from the repository root:
    python studies/performance/make_figure.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "performance"
OUT = RESULTS / "figures" / "scaling.pdf"
MODELS = [("compiled", "Slotted, compiled", "#0072B2"),
          ("reference", "Slotted, reference", "#56B4E9"),
          ("event-level", "Event-level", "#D55E00")]
POLICIES = [("local-only", "local-only", "o", "-"), ("carbon-greedy", "carbon-greedy", "s", "--")]


def style():
    plt.rcParams.update({
        "font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False,
        "axes.spines.right": False, "xtick.direction": "out", "ytick.direction": "out",
        "axes.titlelocation": "left", "legend.frameon": False, "pdf.fonttype": 42,
        "ps.fonttype": 42, "savefig.bbox": "tight", "savefig.dpi": 400,
    })


def count(value, _):
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if value >= limit:
            return f"{value / limit:g}{suffix}"
    return f"{value:g}"


def seconds(value, _):
    return f"{value:g}"


def draw(summary):
    style()
    fig, (left, right) = plt.subplots(1, 2, figsize=(7.08, 2.9), layout="constrained",
                                      gridspec_kw={"width_ratios": [1.6, 1]})
    for model, model_label, colour in MODELS:
        for policy, policy_label, marker, dash in POLICIES:
            rows = summary[(summary["model"] == model) & (summary["policy"] == policy)]
            rows = rows.sort_values("tasks")
            left.plot(rows["tasks"], rows["tasks_per_s"], color=colour, marker=marker, ls=dash,
                      lw=1.2, ms=4, label=f"{model_label}, {policy_label}")
    left.set_xscale("log")
    left.set_yscale("log")
    left.set_xlabel("Tasks in the instance")
    left.set_ylabel("Tasks placed per second")
    left.set_title("Placement")
    left.set_ylim(1e4, 4e7)
    left.legend(loc="center left", bbox_to_anchor=(1.0, 0.5), handlelength=2.2)

    exact = summary[summary["model"] == "exact"].sort_values("tasks")
    right.plot(exact["tasks"], exact["exact_solve_s"], color="#222222", marker="o", lw=1.2, ms=4)
    right.set_xscale("log")
    right.set_yscale("log")
    right.set_xlabel("Tasks in the instance")
    right.set_ylabel("Solve time (s)")
    right.set_title("Exact solver")
    for ax in (left, right):
        ax.xaxis.set_major_formatter(FuncFormatter(count))
        ax.yaxis.set_major_formatter(FuncFormatter(count if ax is left else seconds))
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.xaxis.set_minor_formatter(NullFormatter())
        ax.margins(x=0.06) if ax is left else ax.margins(0.06)
    right.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    for ax, letter in ((left, "a"), (right, "b")):
        ax.text(-0.16 if ax is left else -0.26, 1.04, letter, transform=ax.transAxes,
                fontsize=10, fontweight="bold", va="bottom")
    return fig


def main():
    path = RESULTS / "summary.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found")
    summary = pd.read_csv(path)
    placement = summary[summary["model"] != "exact"]
    exact = summary[summary["model"] == "exact"]
    if (placement["status"] != "done").any() or (exact["status"] != "optimal").any() or exact.empty:
        sys.exit(f"ERROR: {path} has runs that did not finish, or no exact solver runs")
    for model, _, _ in MODELS:
        for policy, _, _, _ in POLICIES:
            if not ((summary["model"] == model) & (summary["policy"] == policy)).any():
                sys.exit(f"ERROR: {path} has no rows for {model} with {policy}")
    fig = draw(summary)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
