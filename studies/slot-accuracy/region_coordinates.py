"""Azure region coordinates for the slot accuracy study, with recorded corrections.

The coordinates file holds the values as published. The corrections file
lists each value that is replaced, the published value it replaces and the
reason. A correction is applied only if the published value in the
coordinates file is the one the correction names, so a change in either file
stops the scripts instead of passing unnoticed.
"""

import math
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
COORDS = HERE / "inputs" / "azure-region-coordinates-europe.csv"
CORRECTIONS = HERE / "inputs" / "coordinate-corrections.csv"
EARTH_RADIUS_KM = 6371.0


def great_circle_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def load_regions(coords_path=COORDS, corrections_path=CORRECTIONS, apply=True):
    """Return the region table (index region; latitude, longitude), corrected unless apply is False."""
    for path in (coords_path, corrections_path):
        if not Path(path).is_file():
            sys.exit(f"ERROR: input not found: {path}")
    coords = pd.read_csv(coords_path).set_index("region")
    if coords.index.duplicated().any():
        sys.exit(f"ERROR: {coords_path}: a region is listed twice")
    fixes = pd.read_csv(corrections_path)
    for f in fixes.itertuples():
        if f.region not in coords.index:
            sys.exit(f"ERROR: {corrections_path}: region {f.region} is not in {coords_path}")
        if f.field not in ("latitude", "longitude"):
            sys.exit(f"ERROR: {corrections_path}: field must be latitude or longitude, not {f.field}")
        current = float(coords.at[f.region, f.field])
        if current != float(f.published):
            sys.exit(f"ERROR: {f.region} {f.field} is {current} in {coords_path}, "
                     f"but the correction names the published value {f.published}")
        if apply:
            coords.at[f.region, f.field] = float(f.used)
    return coords[["latitude", "longitude"]].astype(float)
