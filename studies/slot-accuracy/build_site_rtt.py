"""Build the round-trip latency file for the ten sites of the slot accuracy study.

Edge sites take their coordinates from inputs/edge-city-coordinates.csv
(GeoNames), cloud sites from region_coordinates.load_regions (the same points
as the fit). rtt_ms = a + b x great-circle distance, with a and b read from
results/slot-accuracy/latency-fit.csv. A site has zero round trip to itself.

Usage, from the repository root, after fit_latency.py:
    python studies/slot-accuracy/build_site_rtt.py

Writes results/slot-accuracy/site-coordinates.csv and
results/slot-accuracy/site-rtt.csv (from_site, to_site, distance_km, rtt_ms),
the file a scenario names under [latency].
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from region_coordinates import COORDS, CORRECTIONS, HERE, great_circle_km, load_regions


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sites", type=Path, default=HERE / "inputs" / "sites.csv")
    parser.add_argument("--cities", type=Path, default=HERE / "inputs" / "edge-city-coordinates.csv")
    parser.add_argument("--coords", type=Path, default=COORDS)
    parser.add_argument("--corrections", type=Path, default=CORRECTIONS)
    parser.add_argument("--fit", type=Path, default=Path("results/slot-accuracy/latency-fit.csv"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/slot-accuracy"))
    args = parser.parse_args()

    for path in (args.sites, args.cities, args.fit):
        if not path.is_file():
            sys.exit(f"ERROR: input not found: {path}")
    sites = pd.read_csv(args.sites, dtype=str)
    cities = pd.read_csv(args.cities, dtype={"geonameid": str}).set_index("geonameid")
    regions = load_regions(args.coords, args.corrections)
    fit = pd.read_csv(args.fit).iloc[0]
    a, b = float(fit["a_ms"]), float(fit["b_ms_per_km"])

    rows = []
    for s in sites.itertuples():
        if s.coordinate_source == "geonames":
            if s.coordinate_key not in cities.index:
                sys.exit(f"ERROR: GeoNames id {s.coordinate_key} of {s.site} not in {args.cities}")
            c = cities.loc[s.coordinate_key]
            label, lat, lon = f"{c['name']}, {c['country']}", float(c["latitude"]), float(c["longitude"])
        elif s.coordinate_source == "azure-region":
            if s.coordinate_key not in regions.index:
                sys.exit(f"ERROR: Azure region {s.coordinate_key} of {s.site} has no coordinates")
            label = s.coordinate_key
            lat, lon = regions.at[s.coordinate_key, "latitude"], regions.at[s.coordinate_key, "longitude"]
        else:
            sys.exit(f"ERROR: unknown coordinate source {s.coordinate_source} for {s.site}")
        rows.append({"site": s.site, "role": s.role, "region": s.region,
                     "label": label, "latitude": lat, "longitude": lon})
    coords = pd.DataFrame(rows)
    if coords["site"].duplicated().any():
        sys.exit(f"ERROR: {args.sites}: a site is listed twice")

    pairs = []
    for x in coords.itertuples():
        for y in coords.itertuples():
            same = x.site == y.site
            dist = 0.0 if same else great_circle_km(x.latitude, x.longitude, y.latitude, y.longitude)
            pairs.append({"from_site": x.site, "to_site": y.site, "distance_km": dist,
                          "rtt_ms": 0.0 if same else a + b * dist})

    args.out_dir.mkdir(parents=True, exist_ok=True)
    coords.to_csv(args.out_dir / "site-coordinates.csv", index=False)
    rtt = pd.DataFrame(pairs)
    rtt.to_csv(args.out_dir / "site-rtt.csv", index=False)
    order = list(coords["site"])
    print(rtt.pivot(index="from_site", columns="to_site", values="rtt_ms").round(1).loc[order, order].to_string())
    print(f"Wrote {args.out_dir / 'site-coordinates.csv'} and {args.out_dir / 'site-rtt.csv'}")


if __name__ == "__main__":
    main()
