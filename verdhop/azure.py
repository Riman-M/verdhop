"""Prepare the Azure Functions 2019 trace for the azure-functions-2019 workload.

For each requested day NN it reads
    invocations_per_function_md.anon.dNN.csv
    function_durations_percentiles.anon.dNN.csv
and writes, in the output folder,
    functions-dNN.parquet   one row per function: day, function_id, function_key,
                            app_hash, trigger, avg_duration_ms, invocations
    arrivals-dNN.parquet    non-zero counts: day, minute (0 to 1439), function_id, count
    prepare-summary.csv     kept and dropped functions and invocations per day

Each invocation later becomes one task whose execution time is the function's
average duration on that day. The trace gives percentiles of per-function
averages, not of single invocations, so the average is used. Functions with
invocations but no usable duration record are dropped, and the summary
reports how many invocations this removes.
"""

from pathlib import Path

import numpy as np
import pandas as pd

KEYS = ["HashOwner", "HashApp", "HashFunction"]
MINUTE_COLUMNS = [str(m) for m in range(1, 1441)]
CHUNK_ROWS = 5000


def parse_days(text: str) -> list:
    """'1-7' or '1,3,5' or '2' to a sorted list of days between 1 and 14."""
    days = set()
    for part in text.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-")
            days.update(range(int(lo), int(hi) + 1))
        else:
            days.add(int(part))
    bad = sorted(d for d in days if not 1 <= d <= 14)
    if bad:
        raise ValueError(f"the trace has days 1 to 14; not: {bad}")
    return sorted(days)


def prepare_day(trace_dir: Path, day: int):
    inv_path = trace_dir / f"invocations_per_function_md.anon.d{day:02d}.csv"
    dur_path = trace_dir / f"function_durations_percentiles.anon.d{day:02d}.csv"
    for path in (inv_path, dur_path):
        if not path.is_file():
            raise FileNotFoundError(f"file not found: {path}")

    durations = pd.read_csv(dur_path, usecols=KEYS + ["Average"])
    durations = durations.drop_duplicates(subset=KEYS)
    duration_of = {tuple(k): v for k, v in
                   zip(durations[KEYS].itertuples(index=False), durations["Average"])}

    functions, arrivals = [], []
    total_inv = dropped_inv = dropped_fn = 0
    for chunk in pd.read_csv(inv_path, chunksize=CHUNK_ROWS):
        missing = [c for c in KEYS + ["Trigger"] + MINUTE_COLUMNS if c not in chunk.columns]
        if missing:
            raise ValueError(f"{inv_path.name} lacks columns, first missing: {missing[0]}")
        counts = chunk[MINUTE_COLUMNS].to_numpy(dtype=np.int64)
        per_fn = counts.sum(axis=1)
        total_inv += int(per_fn.sum())
        for i, row in enumerate(chunk[KEYS + ["Trigger"]].itertuples(index=False)):
            if per_fn[i] == 0:
                continue
            avg = duration_of.get((row.HashOwner, row.HashApp, row.HashFunction))
            if avg is None or not np.isfinite(avg) or avg <= 0:
                dropped_inv += int(per_fn[i])
                dropped_fn += 1
                continue
            fid = len(functions)
            functions.append((day, fid, f"{row.HashOwner}|{row.HashApp}|{row.HashFunction}",
                              row.HashApp, row.Trigger, float(avg), int(per_fn[i])))
            minutes = np.nonzero(counts[i])[0]
            arrivals.append(np.column_stack([np.full(len(minutes), day), minutes,
                                             np.full(len(minutes), fid), counts[i, minutes]]))

    fn = pd.DataFrame(functions, columns=["day", "function_id", "function_key", "app_hash",
                                          "trigger", "avg_duration_ms", "invocations"])
    fn = fn.astype({"day": np.int16, "function_id": np.int32, "invocations": np.int64})
    arr = np.vstack(arrivals) if arrivals else np.empty((0, 4), dtype=np.int64)
    arr = pd.DataFrame({"day": arr[:, 0].astype(np.int16), "minute": arr[:, 1].astype(np.int16),
                        "function_id": arr[:, 2].astype(np.int32), "count": arr[:, 3].astype(np.int32)})
    summary = {"day": day, "functions_kept": len(fn), "functions_dropped_no_duration": dropped_fn,
               "invocations_total": total_inv, "invocations_kept": int(fn["invocations"].sum()),
               "invocations_dropped_no_duration": dropped_inv,
               "dropped_share": dropped_inv / total_inv if total_inv else float("nan")}
    return fn, arr, summary


def prepare(trace_dir, days: list, out_dir) -> pd.DataFrame:
    """Write the prepared files for each day; returns the summary table."""
    trace_dir, out_dir = Path(trace_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for day in days:
        fn, arr, summary = prepare_day(trace_dir, day)
        fn.to_parquet(out_dir / f"functions-d{day:02d}.parquet", index=False)
        arr.to_parquet(out_dir / f"arrivals-d{day:02d}.parquet", index=False)
        rows.append(summary)
        print(f"day {day:02d}: kept {summary['functions_kept']} functions, "
              f"{summary['invocations_kept']} invocations; dropped share {summary['dropped_share']:.4f}",
              flush=True)
    summary = pd.DataFrame(rows)
    path = out_dir / "prepare-summary.csv"
    if path.is_file():
        old = pd.read_csv(path)
        summary = pd.concat([old[~old["day"].isin(days)], summary]).sort_values("day")
    summary.to_csv(path, index=False)
    return summary
