"""Hourly carbon intensity in gCO2 per kWh, read by timestamp.

Two layouts are read:
- one file per region (as CarbonCast publishes them), each with a timestamp
  column and one or more value columns;
- one file for all regions, with a timestamp column and one column per region.

Timestamps are read as UTC. Every hour of the requested window must be
present exactly once after duplicates are dropped; a missing hour stops the
run.
"""

import numpy as np
import pandas as pd


def _start(start) -> pd.Timestamp:
    t0 = pd.Timestamp(start)
    return t0.tz_localize("UTC") if t0.tzinfo is None else t0.tz_convert("UTC")


def _time_column(df, path):
    tcol = next((c for c in df.columns if "time" in c.lower()), None)
    if tcol is None:
        raise ValueError(f"{path}: no timestamp column (a column whose name contains 'time')")
    return tcol


def _window(values, times, t0, hours, path, label):
    expected = pd.date_range(t0, periods=hours, freq="h")
    series = pd.Series(values, index=times)
    series = series[~series.index.duplicated()].reindex(expected)
    if series.isna().any():
        raise ValueError(f"{path}: {label}: {int(series.isna().sum())} missing hours in the window")
    return series.to_numpy(dtype=float)


def read_region_files(paths: dict, start, hours: int, column: str | None) -> np.ndarray:
    """[region, hour] from one file per region, in the order of paths.

    With column None, a file must have exactly one numeric column besides the
    timestamp.
    """
    t0 = _start(start)
    rows = []
    for region, path in paths.items():
        df = pd.read_csv(path)
        tcol = _time_column(df, path)
        if column is None:
            numeric = [c for c in df.columns if c != tcol and pd.api.types.is_numeric_dtype(df[c])]
            if len(numeric) != 1:
                raise ValueError(f"{path}: name the carbon column, one of {numeric}")
            col = numeric[0]
        elif column not in df.columns:
            raise ValueError(f"{path}: column {column} not found")
        else:
            col = column
        times = pd.to_datetime(df[tcol], utc=True)
        rows.append(_window(df[col].to_numpy(dtype=float), times, t0, hours, path, region))
    return np.vstack(rows)


def read_hourly_csv(path, regions: list, start, hours: int) -> np.ndarray:
    """[region, hour] from one file with a timestamp column and one column per region."""
    t0 = _start(start)
    df = pd.read_csv(path)
    tcol = _time_column(df, path)
    missing = [r for r in regions if r not in df.columns]
    if missing:
        raise ValueError(f"{path}: no column for regions {missing}")
    times = pd.to_datetime(df[tcol], utc=True)
    return np.vstack([_window(df[r].to_numpy(dtype=float), times, t0, hours, path, r)
                      for r in regions])
