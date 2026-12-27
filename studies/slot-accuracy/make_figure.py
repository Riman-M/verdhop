"""Figure of the largest error of the slotted model against slot length.

Reads results/slot-accuracy/guidance.csv (from make_guidance.py) and writes
results/slot-accuracy/figures/error-by-slot.pdf: one panel per task family,
slot length across, and for each measure the largest absolute error over the
three loads and three policies of the mean over five seeds. The dashed line
is the threshold of make_guidance.py (1 percentage point for rejections,
1 percent for energy and carbon).

Usage, from the repository root:
    python studies/slot-accuracy/make_figure.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "slot-accuracy"
OUT = RESULTS / "figures" / "error-by-slot.pdf"
FAMILIES = [("sub-second", "Sub-second tasks"), ("ten-second", "Ten-second tasks"),
            ("minutes", "Tasks of minutes"), ("azure", "Azure trace")]
# measure, legend label, colour, marker, line style
MEASURES = [
    ("rejection_rate_diff", "Rejections (pp)", "#222222", "o", "-"),
    ("rel_diff_dynamic_energy", "Dynamic energy", "#0072B2", "s", "-"),
    ("rel_diff_carbon_dynamic", "Dynamic carbon", "#56B4E9", "D", "--"),
    ("rel_diff_carbon_attributed", "Hosts off when empty", "#D55E00", "^", "-"),
    ("rel_diff_carbon_edge_always_on", "Edge always on", "#009E73", "v", ":"),
]
SLOTS = [1.0, 10.0, 60.0]


def style():
    plt.rcParams.update({
        "font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False,
        "axes.spines.right": False, "xtick.direction": "out", "ytick.direction": "out",
        "axes.titlelocation": "left", "legend.frameon": False, "pdf.fonttype": 42,
        "ps.fonttype": 42, "savefig.bbox": "tight", "savefig.dpi": 400,
    })


def fmt(value, _):
    return f"{value:g}"


def draw(table):
    style()
    fig, axes = plt.subplots(1, 4, figsize=(7.08, 2.6), sharey=True, layout="constrained")
    for ax, (family, title) in zip(axes, FAMILIES):
        f = table[table["family"] == family]
        for measure, label, colour, marker, dash in MEASURES:
            m = f[f["measure"] == measure].set_index("slot_s").loc[SLOTS]
            ax.plot(SLOTS, m["worst_abs_error"], color=colour, marker=marker, ls=dash,
                    lw=1.2, ms=4, label=label, clip_on=False)
        ax.axhline(1.0, color="#6B6B6B", lw=0.8, ls=(0, (4, 3)), zorder=0)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(0.8, 75)
        ax.xaxis.set_major_locator(FixedLocator(SLOTS))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.xaxis.set_major_formatter(FuncFormatter(fmt))
        ax.set_title(title)
        ax.set_xlabel("Slot length (s)")
    axes[0].set_ylim(0.02, 300)
    axes[0].yaxis.set_major_formatter(FuncFormatter(fmt))
    axes[0].set_ylabel("Largest error (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    handles.append(plt.Line2D([], [], color="#6B6B6B", lw=0.8, ls=(0, (4, 3))))
    labels.append("Threshold")
    fig.legend(handles, labels, loc="outside lower center", ncols=3, handlelength=2.2,
               columnspacing=1.2)
    return fig


def main():
    path = RESULTS / "guidance.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found; run make_guidance.py first")
    table = pd.read_csv(path)
    expected = len(FAMILIES) * len(MEASURES) * len(SLOTS)
    if len(table) != expected:
        sys.exit(f"ERROR: {path} has {len(table)} rows, expected {expected}")
    fig = draw(table)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
