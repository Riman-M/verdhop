"""LaTeX tables and quoted values for the performance results.

Reads results/performance/summary.csv and results/slot-accuracy/machine.csv
and writes, in results/performance/tables/:

    throughput.tex   placement time per task and tasks placed per second
    memory.tex       peak memory of each run and of building the instance alone
    exact.tex        size, solve time and gap of the exact solver
    numbers.tex      one macro for each value quoted in the text

All values are medians over three repeats.

Usage, from the repository root:
    python studies/performance/make_tables.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = ROOT / "results" / "performance"
OUT = RESULTS / "tables"
SIZES = [1_000, 10_000, 100_000, 1_000_000, 10_000_000]
EXACT_SIZES = [50, 100, 200, 400, 800]
MODELS = [("compiled", "Slotted, compiled"), ("reference", "Slotted, plain Python"),
          ("event-level", "Event-level")]
POLICIES = [("local-only", "local only"), ("carbon-greedy", "carbon greedy")]
LATEX_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "_": r"\_",
                 "#": r"\#", "$": r"\$", "{": r"\{", "}": r"\}"}


def latex_text(value):
    return "".join(LATEX_SPECIAL.get(char, char) for char in value)


def load(path):
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found")
    return pd.read_csv(path)


def size_label(n):
    return {1_000: r"$10^3$", 10_000: r"$10^4$", 100_000: r"$10^5$",
            1_000_000: r"$10^6$", 10_000_000: r"$10^7$"}[n]


def machine_text():
    m = load(ROOT / "results" / "slot-accuracy" / "machine.csv").iloc[0]
    return (f"{latex_text(str(m['processor_name']))}, {m['physical_cores']} cores, "
            f"{m['memory_gib']:g} GiB, {m['os']}, Python {m['python']}, NumPy {m['numpy']}, "
            f"Numba {m['numba']}")


def row(s, model, policy, size):
    key = (model, policy, size)
    if key not in s.index:
        sys.exit(f"ERROR: summary.csv has no row for {key}")
    r = s.loc[key]
    if "done" not in str(r["status"]).split(","):
        sys.exit(f"ERROR: {key} has status {r['status']}; the tables expect every run to be measured")
    return r


def throughput_table(s, machine):
    lines = [r"\begin{table}[t]", r"\centering", r"\footnotesize", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{Placement time per task in microseconds and, in parentheses, millions of "
             r"tasks placed per second, by instance size (number of tasks). Medians of three runs "
             r"on one machine (" + machine + r"). Accounting is not included.}",
             r"\label{tab:perf-throughput}",
             r"\begin{tabular}{ll" + "r" * len(SIZES) + "}", r"\toprule",
             r"Model & Policy & " + " & ".join(size_label(n) for n in SIZES) + r" \\", r"\midrule"]
    for i, (model, label) in enumerate(MODELS):
        for j, (policy, plabel) in enumerate(POLICIES):
            cells = []
            for n in SIZES:
                r = row(s, model, policy, n)
                us = r["place_s"] / r["tasks"] * 1e6
                cells.append(f"{us:.3g} ({r['tasks_per_s'] / 1e6:.3g})")
            name = label if j == 0 else ""
            lines.append(f"{name} & {plabel} & " + " & ".join(cells) + r" \\")
        if i < len(MODELS) - 1:
            lines.append(r"\addlinespace")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    (OUT / "throughput.tex").write_text("\n".join(lines), encoding="utf-8")


def memory_table(s):
    lines = [r"\begin{table}[t]", r"\centering", r"\footnotesize", r"\setlength{\tabcolsep}{4pt}",
             r"\caption{Peak memory of the process in MiB, by instance size. The first row is a "
             r"process that only builds the instance. Medians of three runs.}",
             r"\label{tab:perf-memory}",
             r"\begin{tabular}{ll" + "r" * len(SIZES) + "}", r"\toprule",
             r"Model & Policy & " + " & ".join(size_label(n) for n in SIZES) + r" \\", r"\midrule"]
    lines.append(r"Building only & & " + " & ".join(
        f"{row(s, 'build-only', 'none', n)['peak_memory_mib']:.0f}" for n in SIZES) + r" \\")
    lines.append(r"\addlinespace")
    for i, (model, label) in enumerate(MODELS):
        for j, (policy, plabel) in enumerate(POLICIES):
            cells = [f"{row(s, model, policy, n)['peak_memory_mib']:.0f}" for n in SIZES]
            lines.append(f"{label if j == 0 else ''} & {plabel} & " + " & ".join(cells) + r" \\")
        if i < len(MODELS) - 1:
            lines.append(r"\addlinespace")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    (OUT / "memory.tex").write_text("\n".join(lines), encoding="utf-8")


def gap_text(gap):
    if gap == 0:
        return "0"
    mantissa, exponent = f"{gap:.1e}".split("e")
    return rf"${mantissa} \times 10^{{{int(exponent)}}}$"


def exact_table(s):
    lines = [r"\begin{table}[t]", r"\centering", r"\small",
             r"\caption{Exact solver: tasks, decision variables, solve time of both stages and the "
             r"relative gap of the carbon stage at the end. Medians of three runs.}",
             r"\label{tab:perf-exact}",
             r"\begin{tabular}{rrrrrl}", r"\toprule",
             r"Target & Tasks & Variables & Solve time (s) & Gap & Status \\", r"\midrule"]
    for n in EXACT_SIZES:
        key = ("exact", "none", n)
        if key not in s.index:
            sys.exit(f"ERROR: summary.csv has no row for {key}")
        r = s.loc[key]
        lines.append(f"{n} & {r['tasks']:.0f} & {r['variables']:.0f} & {r['exact_solve_s']:.3f} & "
                     f"{gap_text(r['mip_gap'])} & {r['status']}" + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    (OUT / "exact.tex").write_text("\n".join(lines), encoding="utf-8")


def numbers(s, runs):
    out = {}
    big = SIZES[-1]
    for model, mtag in (("compiled", "Compiled"), ("reference", "Reference"), ("event-level", "Event")):
        for policy, ptag in (("local-only", "Local"), ("carbon-greedy", "Carbon")):
            r = row(s, model, policy, big)
            out[f"{mtag}{ptag}Rate"] = f"{r['tasks_per_s'] / 1e6:.3g}" if model == "compiled" \
                else f"{r['tasks_per_s'] / 1e3:.0f}"
            out[f"{mtag}{ptag}PlaceS"] = f"{r['place_s']:.3g}"
            rates = [row(s, model, policy, n)["tasks_per_s"] for n in SIZES[2:]]
            out[f"{mtag}{ptag}RateSpread"] = f"{(max(rates) / min(rates) - 1) * 100:.0f}"
    for policy, ptag in (("local-only", "Local"), ("carbon-greedy", "Carbon")):
        c = row(s, "compiled", policy, big)["place_s"]
        out[f"RatioReference{ptag}"] = f"{row(s, 'reference', policy, big)['place_s'] / c:.0f}"
        out[f"RatioEvent{ptag}"] = f"{row(s, 'event-level', policy, big)['place_s'] / c:.0f}"
        e = row(s, "event-level", policy, big)
        extra = e["peak_memory_mib"] - row(s, "build-only", "none", big)["peak_memory_mib"]
        out[f"EventExtra{ptag}MiB"] = f"{extra:.0f}"
        out[f"EventExtra{ptag}BytesPerTask"] = f"{extra * 2**20 / e['tasks']:.0f}"
        out[f"CompiledSmallRate{ptag}"] = f"{row(s, 'compiled', policy, SIZES[0])['tasks_per_s'] / 1e6:.3g}"
        out[f"CompileS{ptag}"] = f"{s.loc[('compile', policy, 1_000), 'compile_s']:.2f}"
        c_small = row(s, "compiled", policy, SIZES[0])["peak_memory_mib"]
        b_small = row(s, "build-only", "none", SIZES[0])["peak_memory_mib"]
        out[f"CompiledSmallExtra{ptag}MiB"] = f"{c_small - b_small:.0f}"
    within = []
    for model in ("compiled", "reference"):
        for policy, _ in POLICIES:
            for n in SIZES[3:]:
                within.append(abs(row(s, model, policy, n)["peak_memory_mib"]
                                  - row(s, "build-only", "none", n)["peak_memory_mib"]))
    out["SlottedLargeExtraMaxMiB"] = f"{max(within):.1f}"
    b = row(s, "build-only", "none", big)
    out["BuildBigS"] = f"{b['build_s']:.1f}"
    out["BuildBigMiB"] = f"{b['peak_memory_mib']:.0f}"
    out["BigTasks"] = f"{b['tasks']:,.0f}".replace(",", "{,}")
    exact = s.loc[[("exact", "none", n) for n in EXACT_SIZES]]
    out["ExactSmallS"] = f"{exact['exact_solve_s'].iloc[0]:.3f}"
    out["ExactBigS"] = f"{exact['exact_solve_s'].iloc[-1]:.2f}"
    out["ExactBigTasks"] = f"{exact['tasks'].iloc[-1]:.0f}"
    out["ExactSmallTasks"] = f"{exact['tasks'].iloc[0]:.0f}"
    out["ExactGapMax"] = gap_text(exact["mip_gap"].max())
    slope = np.polyfit(np.log(exact["tasks"].to_numpy(float)), np.log(exact["exact_solve_s"].to_numpy(float)), 1)[0]
    out["ExactSlope"] = f"{slope:.1f}"
    out["ExactAllOptimal"] = "yes" if (exact["status"] == "optimal").all() else "no"
    out["ExactRejectedMax"] = f"{exact['rejected'].max():.0f}"
    measured = runs[runs["status"].isin(["done", "optimal"])]
    out["Runs"] = str(len(measured))
    out["OverLimit"] = str(int(runs["status"].isin(["over-limit", "stopped", "skipped", "time-limit"]).sum()))
    out["LongestS"] = f"{runs['place_s'].max():.0f}"
    lines = ["% Written by studies/performance/make_tables.py from results/performance; do not edit."]
    lines += [rf"\newcommand{{\perf{name}}}{{{value}}}" for name, value in out.items()]
    (OUT / "numbers.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main():
    summary = load(RESULTS / "summary.csv")
    runs = load(RESULTS / "runs.csv")
    s = summary.set_index(["model", "policy", "target_size"])
    OUT.mkdir(parents=True, exist_ok=True)
    throughput_table(s, machine_text())
    memory_table(s)
    exact_table(s)
    values = numbers(s, runs)
    print(f"Wrote 3 tables and {len(values)} quoted values in {OUT}")


if __name__ == "__main__":
    main()
