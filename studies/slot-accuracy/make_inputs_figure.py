"""Figure of the carbon intensity used by the slot accuracy study.

Reads the CarbonCast lifecycle files of the five regions for the twelve
simulated hours from 00:00 UTC on 5 July 2021, through the same reader as the
simulator, and writes, in results/slot-accuracy/:

    figures/carbon-intensity.pdf   hourly carbon intensity of each region, with the
                                   six arrival hours shaded
    tables/inputs-numbers.tex      the lowest and highest hourly values of each
                                   region over the arrival hours, as macros

Usage, from the repository root:
    python studies/slot-accuracy/make_inputs_figure.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from cells import ARRIVAL_S, CARBON_DIR, CARBON_HOURS, START, check_carbon_files  # noqa: E402
from verdhop.carbon import read_region_files  # noqa: E402

RESULTS = ROOT / "results" / "slot-accuracy"
FIGURE = RESULTS / "figures" / "carbon-intensity.pdf"
NUMBERS = RESULTS / "tables" / "inputs-numbers.tex"
# region, colour, line style; labels take a darker shade where the line is pale
REGIONS = [("PL", "#222222", "-"), ("DE", "#D55E00", "--"), ("NL", "#E69F00", "-."),
           ("ES", "#0072B2", "-"), ("SE", "#009E73", ":")]
LABEL_COLOURS = {"NL": "#8C6000", "SE": "#00694E", "DE": "#B34A00"}


def style():
    plt.rcParams.update({
        "font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False,
        "axes.spines.right": False, "xtick.direction": "out", "ytick.direction": "out",
        "axes.titlelocation": "left", "legend.frameon": False, "pdf.fonttype": 42,
        "ps.fonttype": 42, "savefig.bbox": "tight", "savefig.dpi": 400,
    })


def draw(ci):
    style()
    fig, ax = plt.subplots(figsize=(4.6, 2.4), layout="constrained")
    arrival_h = ARRIVAL_S / 3600
    ax.axvspan(0, arrival_h, color="#EEEEEE", zorder=0, lw=0)
    ax.text(arrival_h / 2, 0.42, "Arrival hours", transform=ax.get_xaxis_transform(),
            ha="center", va="center", fontsize=7, color="#444444")
    hours = np.arange(CARBON_HOURS + 1)
    for i, (region, colour, dash) in enumerate(REGIONS):
        values = np.append(ci[i], ci[i][-1])
        ax.step(hours, values, where="post", color=colour, ls=dash, lw=1.3)
        ax.text(CARBON_HOURS + 0.25, ci[i][-1], region, va="center", fontsize=8,
                color=LABEL_COLOURS.get(region, colour))
    ax.set_xlim(0, CARBON_HOURS)
    ax.set_xticks(range(0, CARBON_HOURS + 1, 2))
    ax.set_ylim(0, None)
    ax.set_xlabel("Hour (UTC), 5 July 2021")
    ax.set_ylabel("Carbon intensity (gCO$_2$/kWh)")
    return fig


def main():
    check_carbon_files()
    regions = [r for r, _, _ in REGIONS]
    paths = {r: CARBON_DIR / f"{r}_lifecycle_emissions.csv" for r in regions}
    ci = read_region_files(paths, START, CARBON_HOURS, "carbon_intensity")
    arrival = ci[:, : int(ARRIVAL_S // 3600)]
    for r, row in zip(regions, arrival):
        print(f"{r}: arrival hours min {row.min():.0f}, max {row.max():.0f}; "
              f"all hours min {ci[regions.index(r)].min():.0f}, max {ci[regions.index(r)].max():.0f}")
    fig = draw(ci)
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURE)
    plt.close(fig)
    lines = ["% Written by studies/slot-accuracy/make_inputs_figure.py from the CarbonCast files; do not edit."]
    for r, row in zip(regions, arrival):
        lines.append(rf"\newcommand{{\slotCarbon{r}Min}}{{{row.min():.0f}}}")
        lines.append(rf"\newcommand{{\slotCarbon{r}Max}}{{{row.max():.0f}}}")
    NUMBERS.parent.mkdir(parents=True, exist_ok=True)
    NUMBERS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {FIGURE} and {NUMBERS}")


if __name__ == "__main__":
    main()
