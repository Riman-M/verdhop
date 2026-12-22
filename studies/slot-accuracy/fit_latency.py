"""Fit rtt_ms = a + b x great-circle distance on the European Azure P50 table.

Each pair of regions enters once, with the mean of its two published
directions. Coordinates come from region_coordinates.load_regions, which
applies the corrections recorded in inputs/coordinate-corrections.csv.

Usage, from the repository root:
    python studies/slot-accuracy/fit_latency.py

Writes results/slot-accuracy/latency-fit.csv (a, b, r_squared, pairs,
max_abs_residual_ms) and results/slot-accuracy/latency-fit-pairs.csv. For the
record it also writes latency-fit-published.csv, the same fit with the
coordinates as published (no corrections); the study uses latency-fit.csv.
Stops with a message if a region lacks coordinates or a pair lacks a direction.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from region_coordinates import COORDS, CORRECTIONS, HERE, great_circle_km, load_regions


def load_pairs(coords, rtt):
    names = set(rtt["source"]) | set(rtt["destination"])
    unknown = names - set(coords.index)
    if unknown:
        sys.exit(f"ERROR: regions without coordinates: {sorted(unknown)}")
    lookup = {(r.source, r.destination): float(r.rtt_ms) for r in rtt.itertuples()}
    if len(lookup) != len(rtt):
        sys.exit("ERROR: a directed pair is listed twice in the latency table")
    regions = sorted(names)
    rows = []
    for i, s in enumerate(regions):
        for d in regions[i + 1:]:
            if (s, d) not in lookup or (d, s) not in lookup:
                sys.exit(f"ERROR: missing round-trip time for {s} / {d}")
            rows.append({
                "region_a": s, "region_b": d,
                "distance_km": great_circle_km(coords.at[s, "latitude"], coords.at[s, "longitude"],
                                               coords.at[d, "latitude"], coords.at[d, "longitude"]),
                "rtt_ms_observed": (lookup[(s, d)] + lookup[(d, s)]) / 2,
            })
    return pd.DataFrame(rows)


def fit(pairs):
    x = pairs["distance_km"].to_numpy()
    y = pairs["rtt_ms_observed"].to_numpy()
    b, a = np.polyfit(x, y, 1)
    residual = y - (a + b * x)
    pairs = pairs.assign(rtt_ms_fitted=a + b * x, residual_ms=residual)
    summary = pd.DataFrame([{
        "a_ms": a, "b_ms_per_km": b,
        "r_squared": 1 - np.sum(residual ** 2) / np.sum((y - y.mean()) ** 2),
        "pairs": len(pairs), "max_abs_residual_ms": np.abs(residual).max(),
    }])
    return pairs, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rtt", type=Path, default=HERE / "inputs" / "azure-rtt-p50-europe-2026-07.csv")
    parser.add_argument("--coords", type=Path, default=COORDS)
    parser.add_argument("--corrections", type=Path, default=CORRECTIONS)
    parser.add_argument("--out-dir", type=Path, default=Path("results/slot-accuracy"))
    args = parser.parse_args()

    if not args.rtt.is_file():
        sys.exit(f"ERROR: input not found: {args.rtt}")
    rtt = pd.read_csv(args.rtt)
    pairs, summary = fit(load_pairs(load_regions(args.coords, args.corrections), rtt))
    _, published = fit(load_pairs(load_regions(args.coords, args.corrections, apply=False), rtt))

    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary.to_csv(args.out_dir / "latency-fit.csv", index=False)
    pairs.to_csv(args.out_dir / "latency-fit-pairs.csv", index=False)
    published.to_csv(args.out_dir / "latency-fit-published.csv", index=False)
    print(summary.to_string(index=False))
    print("With the coordinates as published (record only):")
    print(published.to_string(index=False))
    print(f"Wrote latency-fit.csv, latency-fit-pairs.csv and latency-fit-published.csv in {args.out_dir}")


if __name__ == "__main__":
    main()
