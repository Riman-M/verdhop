"""Tasks for a scenario, from one of three sources.

    task-csv               a file of tasks: arrival_s, home_site, work_s, bytes, budget_ms
    synthetic              Poisson arrivals at each home site, over the whole
                           window or over its first arrival_window_s seconds
    azure-functions-2019   the Azure Functions 2019 trace, prepared once by
                           "verdhop prepare-azure" (see verdhop.azure); optional
                           keys select a range of minutes and drop functions
                           whose average duration is above a limit

Homes are edge sites. A task arriving at arrival_s seconds after the scenario
start goes in slot floor(arrival_s / slot_s); every arrival must fall inside
the carbon window. For the synthetic and trace sources, a task's latency
budget is its execution time on the reference core plus allowance_ms. All
random draws come from numpy generators seeded by the workload seed.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from .engine import Tasks

TASK_COLUMNS = ("arrival_s", "home_site", "work_s", "bytes", "budget_ms")
SECONDS_PER_MINUTE = 60.0
MINUTES_PER_DAY = 1440


class WorkloadError(ValueError):
    """A workload section or file that cannot be used as written."""


def _keys(table, required, optional=()):
    unknown = sorted(set(table) - set(required) - set(optional))
    if unknown:
        allowed = ", ".join(sorted(set(required) | set(optional)))
        raise WorkloadError(f"[workload]: unknown key(s) {unknown}; allowed: {allowed}")
    missing = [k for k in required if k not in table]
    if missing:
        raise WorkloadError(f"[workload]: missing key(s) {missing}")


def _number(value, where, minimum, strict=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WorkloadError(f"{where} must be a number, got {value!r}")
    value = float(value)
    if not np.isfinite(value) or value < minimum or (strict and value == minimum):
        kind = "greater than" if strict else "at least"
        raise WorkloadError(f"{where} must be a finite number {kind} {minimum}, got {value}")
    return value


def _integer(value, where, minimum):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise WorkloadError(f"{where} must be a whole number of at least {minimum}, got {value!r}")
    return value


def _bytes_values(value):
    """A fixed byte count, or a list to draw from."""
    if isinstance(value, list):
        if not value:
            raise WorkloadError("[workload] bytes list is empty")
        return np.array([_number(v, "[workload] bytes", 0.0) for v in value])
    return np.array([_number(value, "[workload] bytes", 0.0)])


def _edge_homes(sites):
    return {s.name: i for i, s in enumerate(sites) if s.role == "edge"}


def _finish(arrival_s, home, work_s, nbytes, budget_ms, slot_s, window_s, tiebreak):
    if len(arrival_s) and (arrival_s.min() < 0 or arrival_s.max() >= window_s):
        raise WorkloadError(f"arrivals must lie in [0, {window_s:g}) seconds, the carbon window")
    slot = np.floor(arrival_s / slot_s).astype(np.int64)
    order = np.lexsort((tiebreak, arrival_s))
    return Tasks(slot[order], home[order].astype(np.int64), work_s[order].astype(float),
                 nbytes[order].astype(float), budget_ms[order].astype(float),
                 arrival_s=arrival_s[order].astype(float))


def from_task_csv(table, base: Path, sites, slot_s, window_s) -> Tasks:
    _keys(table, ("source", "file"))
    path = base / str(table["file"])
    if not path.is_file():
        raise WorkloadError(f"[workload] file not found: {path}")
    df = pd.read_csv(path)
    missing = [c for c in TASK_COLUMNS if c not in df.columns]
    if missing:
        raise WorkloadError(f"{path}: missing column(s) {missing}")
    if df[list(TASK_COLUMNS)].isna().any().any():
        raise WorkloadError(f"{path}: empty cells")
    homes = _edge_homes(sites)
    unknown = sorted(set(df["home_site"].astype(str)) - set(homes))
    if unknown:
        raise WorkloadError(f"{path}: home_site must be an edge site of the scenario; not: {unknown[:5]}")
    home = df["home_site"].astype(str).map(homes).to_numpy()
    work = df["work_s"].to_numpy(dtype=float)
    nbytes = df["bytes"].to_numpy(dtype=float)
    budget = df["budget_ms"].to_numpy(dtype=float)
    if np.any(work <= 0) or np.any(budget <= 0) or np.any(nbytes < 0):
        raise WorkloadError(f"{path}: work_s and budget_ms must be positive and bytes not negative")
    arrival = df["arrival_s"].to_numpy(dtype=float)
    return _finish(arrival, home, work, nbytes, budget, slot_s, window_s, np.arange(len(df)))


def _work_draw(spec, rng, n):
    if not isinstance(spec, dict):
        raise WorkloadError("[workload] work_s must be a table: { fixed = ... } or "
                            "{ lognormal_mean = ..., lognormal_sigma = ... }")
    if set(spec) == {"fixed"}:
        return np.full(n, _number(spec["fixed"], "[workload] work_s fixed", 0.0, strict=True))
    if set(spec) == {"lognormal_mean", "lognormal_sigma"}:
        mu = _number(spec["lognormal_mean"], "[workload] work_s lognormal_mean", -np.inf)
        sigma = _number(spec["lognormal_sigma"], "[workload] work_s lognormal_sigma", 0.0)
        return rng.lognormal(mean=mu, sigma=sigma, size=n)
    raise WorkloadError(f"[workload] work_s: use fixed, or lognormal_mean with lognormal_sigma; got {sorted(spec)}")


def synthetic(table, sites, slot_s, window_s) -> Tasks:
    _keys(table, ("source", "seed", "rate_per_s", "work_s", "bytes", "allowance_ms"),
          ("arrival_window_s",))
    seed = _integer(table["seed"], "[workload] seed", 0)
    span_s = window_s
    if "arrival_window_s" in table:
        span_s = _number(table["arrival_window_s"], "[workload] arrival_window_s", 0.0, strict=True)
        if span_s > window_s:
            raise WorkloadError(f"[workload] arrival_window_s = {span_s:g} is longer than "
                                f"the scenario window ({window_s:g} s)")
    rates = table["rate_per_s"]
    if not isinstance(rates, dict) or not rates:
        raise WorkloadError("[workload] rate_per_s must be a table of edge site = arrivals per second")
    homes = _edge_homes(sites)
    unknown = sorted(set(rates) - set(homes))
    if unknown:
        raise WorkloadError(f"[workload] rate_per_s: not edge sites of the scenario: {unknown}")
    values = _bytes_values(table["bytes"])
    allowance = _number(table["allowance_ms"], "[workload] allowance_ms", 0.0)
    parts = []
    for name in sorted(rates, key=lambda n: homes[n]):
        rate = _number(rates[name], f"[workload] rate_per_s {name}", 0.0)
        rng = np.random.default_rng([seed, homes[name]])
        n = rng.poisson(rate * span_s)
        arrival = rng.uniform(0.0, span_s, n)
        work = _work_draw(table["work_s"], rng, n)
        nbytes = rng.choice(values, n)
        parts.append((arrival, np.full(n, homes[name]), work, nbytes))
    arrival, home, work, nbytes = (np.concatenate(x) for x in zip(*parts))
    tiebreak = np.random.default_rng([seed, len(sites)]).random(len(arrival))
    return _finish(arrival, home, work, nbytes, work * 1000.0 + allowance,
                   slot_s, window_s, tiebreak)


AZURE_KEYS = ("source", "dir", "days", "fraction", "seed", "bytes", "allowance_ms")
AZURE_OPTIONAL = ("minutes", "max_avg_duration_s")


def _pair(value, where, minimum):
    if (not isinstance(value, list) or len(value) != 2
            or not all(isinstance(v, int) and not isinstance(v, bool) for v in value)
            or not minimum <= value[0] <= value[1]):
        raise WorkloadError(f"{where} must be [first, last], whole numbers with "
                            f"{minimum} <= first <= last")
    return value


def azure_selection(table, base: Path):
    """The trace invocations a workload table selects, before thinning.

    Returns (joined, summary). joined has one row per function and minute
    with a non-zero count: day, minute, function_id, count, function_key,
    app_hash, avg_duration_ms and t_minute, the minute counted from the
    first selected minute. summary gives the invocations and functions in
    the selected minutes, those dropped for an average duration above
    max_avg_duration_s, the share dropped, and the offered core-seconds on
    the reference core of the invocations kept. The selection uses the
    prepared trace only.
    """
    _keys(table, AZURE_KEYS, AZURE_OPTIONAL)
    folder = base / str(table["dir"])
    first, last = _pair(table["days"], "[workload] days", 1)
    span = (last - first + 1) * MINUTES_PER_DAY
    lo, hi = _pair(table.get("minutes", [0, span - 1]), "[workload] minutes", 0)
    if hi >= span:
        raise WorkloadError(f"[workload] minutes must lie in [0, {span - 1}] for days {first} to {last}")
    limit_ms = np.inf
    if "max_avg_duration_s" in table:
        limit_ms = _number(table["max_avg_duration_s"], "[workload] max_avg_duration_s",
                           0.0, strict=True) * 1000.0

    fn_parts, arr_parts = [], []
    for day in range(first, last + 1):
        f_path = folder / f"functions-d{day:02d}.parquet"
        a_path = folder / f"arrivals-d{day:02d}.parquet"
        for p in (f_path, a_path):
            if not p.is_file():
                raise WorkloadError(f"[workload] prepared file not found: {p} "
                                    f"(run: verdhop prepare-azure --trace-dir ... --days {day})")
        fn_parts.append(pd.read_parquet(f_path))
        arr_parts.append(pd.read_parquet(a_path))
    functions = pd.concat(fn_parts, ignore_index=True)
    arrivals = pd.concat(arr_parts, ignore_index=True)

    info = functions.set_index(["day", "function_id"])
    if not info.index.is_unique:
        raise WorkloadError(f"{folder}: a function id is listed twice in one day")
    t_minute = ((arrivals["day"].to_numpy(np.int64) - first) * MINUTES_PER_DAY
                + arrivals["minute"].to_numpy(np.int64))
    in_window = (t_minute >= lo) & (t_minute <= hi)
    joined = arrivals[in_window].join(info[["function_key", "app_hash", "avg_duration_ms"]],
                                      on=["day", "function_id"])
    if joined["avg_duration_ms"].isna().any():
        raise WorkloadError(f"{folder}: arrivals without a duration record")
    joined["t_minute"] = t_minute[in_window] - lo

    long_run = joined["avg_duration_ms"].to_numpy(float) > limit_ms
    total = int(joined["count"].sum())
    dropped = int(joined["count"][long_run].sum())
    dropped_fn = joined.loc[long_run, ["day", "function_id"]].drop_duplicates()
    kept = joined[~long_run].reset_index(drop=True)
    summary = {
        "minutes": hi - lo + 1,
        "functions_total": len(joined[["day", "function_id"]].drop_duplicates()),
        "functions_dropped_long": len(dropped_fn),
        "invocations_total": total,
        "invocations_dropped_long": dropped,
        "dropped_share": dropped / total if total else float("nan"),
        "invocations_kept": total - dropped,
        "core_seconds_kept": float((kept["count"].to_numpy(float)
                                    * kept["avg_duration_ms"].to_numpy(float)).sum() / 1000.0),
    }
    return kept, summary


def azure_functions(table, base: Path, sites, slot_s, window_s) -> Tasks:
    kept, summary = azure_selection(table, base)
    fraction = _number(table["fraction"], "[workload] fraction", 0.0, strict=True)
    if fraction > 1:
        raise WorkloadError("[workload] fraction must be at most 1")
    seed = _integer(table["seed"], "[workload] seed", 0)
    values = _bytes_values(table["bytes"])
    allowance = _number(table["allowance_ms"], "[workload] allowance_ms", 0.0)
    span_s = summary["minutes"] * SECONDS_PER_MINUTE
    if span_s > window_s:
        raise WorkloadError(f"[workload] the selected minutes need {span_s / 3600:g} hours; "
                            f"the scenario window has {window_s / 3600:g}")

    homes = sorted(_edge_homes(sites).values())
    rng = np.random.default_rng([seed, 1])
    apps = np.sort(kept["app_hash"].unique())
    app_home = dict(zip(apps, np.asarray(homes)[rng.integers(0, len(homes), len(apps))]))
    keys = np.sort(kept["function_key"].unique())
    rng = np.random.default_rng([seed, 2])
    fn_bytes = dict(zip(keys, rng.choice(values, len(keys))))

    rng = np.random.default_rng([seed, 3])
    count = rng.binomial(kept["count"].to_numpy(np.int64), fraction)
    rows = np.repeat(np.arange(len(kept)), count)
    minute = kept["t_minute"].to_numpy(np.int64)[rows]
    rng = np.random.default_rng([seed, 4])
    # Spread within the minute whatever the slot length, so that every slot
    # length and the event-level model see the same arrival times.
    offset = rng.uniform(0.0, SECONDS_PER_MINUTE, len(rows))
    arrival = minute * SECONDS_PER_MINUTE + offset
    work = kept["avg_duration_ms"].to_numpy(float)[rows] / 1000.0
    home = kept["app_hash"].map(app_home).to_numpy()[rows]
    nbytes = kept["function_key"].map(fn_bytes).to_numpy(float)[rows]
    tiebreak = rng.random(len(rows))
    return _finish(arrival, home, work, nbytes, work * 1000.0 + allowance,
                   slot_s, window_s, tiebreak)


def load_workload(table, base: Path, sites, slot_s, window_s) -> Tasks:
    if not isinstance(table, dict) or "source" not in table:
        raise WorkloadError("[workload]: missing key(s) ['source']")
    if not _edge_homes(sites):
        raise WorkloadError("[workload]: the scenario has no edge site to act as a home")
    source = table["source"]
    if source == "task-csv":
        return from_task_csv(table, base, sites, slot_s, window_s)
    if source == "synthetic":
        return synthetic(table, sites, slot_s, window_s)
    if source == "azure-functions-2019":
        return azure_functions(table, base, sites, slot_s, window_s)
    raise WorkloadError("[workload] source must be \"task-csv\", \"synthetic\" or "
                        f"\"azure-functions-2019\", got {source!r}")


def local_peak_hosts(tasks: Tasks, site_index: int, site, slot_s: float, horizon: int) -> int:
    """Hosts needed for the peak per-slot load if every task homed at the site ran there."""
    sel = tasks.home == site_index
    used = np.zeros(horizon)
    seconds = tasks.work_s[sel] / site.speed
    span = np.ceil(seconds / slot_s).astype(np.int64)
    if len(span) and np.any(tasks.slot[sel] + span > horizon):
        raise WorkloadError(f"{site.name}: a task runs past the end of the carbon window; "
                            "lengthen [simulation] hours")
    for i in range(int(span.max()) if len(span) else 0):
        live = span > i
        chunk = np.where(i < span[live] - 1, slot_s, seconds[live] - slot_s * (span[live] - 1))
        np.add.at(used, tasks.slot[sel][live] + i, chunk)
    return max(int(np.ceil(used.max() / (site.host.cores * slot_s) - 1e-9)), 1)
