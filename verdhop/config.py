"""Scenario configuration from a TOML file.

A scenario file gives the slot length and carbon window, the host types, the
sites, the latency matrix, the carbon-intensity source and the network
energy model. Every key is checked: an unknown key, a missing key or a value
of the wrong kind stops with a message that names it. Relative paths are read
from the folder that holds the scenario file.

    [simulation]   slot_s, start, hours
    [hosts]        types, curves, reference
    [[site]]       name, role, region, host, pue, hosts
    [latency]      file, column (optional, default rtt_ms)
    [carbon]       source = "carboncast": dir, files, column
                   source = "hourly-csv": file
    [network]      model = "power"; "intensity" with year; "fixed" with j_per_byte
    [workload]     optional; see verdhop.workload

A site's hosts is a whole number, "on-demand" (no fixed fleet), or, for an
edge site, "local-peak": the fewest hosts that carry the peak per-slot load
of the workload if every task ran at its home site (at least one).
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import carbon, network
from .engine import Site, Tasks, World
from .power import load_host_types
from .workload import load_workload, local_peak_hosts

ROLES = ("edge", "cloud")
ON_DEMAND = "on-demand"
LOCAL_PEAK = "local-peak"
REQUIRED = {"simulation", "hosts", "site", "latency", "carbon", "network"}
TOP = REQUIRED | {"workload"}


class ConfigError(ValueError):
    """A scenario file that cannot be used as written."""


def _keys(table, where, required, optional=()):
    if not isinstance(table, dict):
        raise ConfigError(f"{where} must be a table")
    unknown = sorted(set(table) - set(required) - set(optional))
    if unknown:
        allowed = ", ".join(sorted(set(required) | set(optional)))
        raise ConfigError(f"{where}: unknown key(s) {unknown}; allowed: {allowed}")
    missing = [k for k in required if k not in table]
    if missing:
        raise ConfigError(f"{where}: missing key(s) {missing}")


def _number(value, where, minimum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{where} must be a number, got {value!r}")
    value = float(value)
    if not np.isfinite(value) or (minimum is not None and value < minimum):
        raise ConfigError(f"{where} must be a finite number of at least {minimum}, got {value}")
    return value


def _integer(value, where, minimum):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"{where} must be a whole number of at least {minimum}, got {value!r}")
    return value


def _text(value, where):
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where} must be a non-empty string, got {value!r}")
    return value


def _path(base, value, where):
    path = base / _text(value, where)
    if not path.is_file():
        raise ConfigError(f"{where}: file not found: {path}")
    return path


@dataclass
class Scenario:
    """Everything a World needs, read and checked once from a scenario file."""
    path: Path
    slot_s: float
    start: pd.Timestamp
    hours: int
    sites: list
    regions: list
    rtt_ms: np.ndarray
    ci: np.ndarray
    net_j_per_byte: float
    tasks: Tasks | None = None

    def world(self, horizon_slots: int | None = None) -> World:
        """A fresh World (empty ledger). The default horizon covers the carbon window."""
        per_hour = 3600.0 / self.slot_s
        horizon = int(round(self.hours * per_hour)) if horizon_slots is None else horizon_slots
        return World(sites=self.sites, rtt_ms=self.rtt_ms.copy(), ci=self.ci.copy(),
                     net_j_per_byte=self.net_j_per_byte, horizon_slots=horizon, slot_s=self.slot_s)

    def event_world(self):
        """A fresh event-level world over the whole carbon window (see verdhop.events)."""
        from .events import EventWorld
        return EventWorld(sites=self.sites, rtt_ms=self.rtt_ms.copy(), ci=self.ci.copy(),
                          net_j_per_byte=self.net_j_per_byte, window_s=self.hours * 3600.0)


def _simulation(table):
    _keys(table, "[simulation]", ("slot_s", "start", "hours"))
    slot_s = _number(table["slot_s"], "[simulation] slot_s")
    if slot_s <= 0:
        raise ConfigError("[simulation] slot_s must be positive")
    per_hour = 3600.0 / slot_s
    if abs(per_hour - round(per_hour)) > 1e-9:
        raise ConfigError(f"[simulation] slot_s = {slot_s} does not divide an hour")
    text = _text(table["start"], "[simulation] start")
    try:
        start = pd.Timestamp(text)
    except ValueError as err:
        raise ConfigError(f"[simulation] start: cannot read {text!r} as a time") from err
    if start.tzinfo is None:
        raise ConfigError("[simulation] start needs a time zone, for example 2021-04-05T00:00:00Z")
    start = start.tz_convert("UTC")
    if start != start.floor("h"):
        raise ConfigError("[simulation] start must be on the hour")
    hours = _integer(table["hours"], "[simulation] hours", 1)
    return slot_s, start, hours


def _host_types(table, base):
    _keys(table, "[hosts]", ("types", "curves", "reference"))
    meta = pd.read_csv(_path(base, table["types"], "[hosts] types"))
    curves = pd.read_csv(_path(base, table["curves"], "[hosts] curves"))
    hosts = load_host_types(meta, curves)
    reference = _text(table["reference"], "[hosts] reference")
    if reference not in hosts:
        raise ConfigError(f"[hosts] reference {reference!r} is not a host type; known: {sorted(hosts)}")
    return hosts, reference


def _sites(rows, hosts, reference):
    if not isinstance(rows, list) or not rows:
        raise ConfigError("at least one [[site]] is needed")
    ref_speed = hosts[reference].ops_per_core
    sites, regions, names, peak = [], [], set(), []
    for i, row in enumerate(rows):
        where = f"[[site]] number {i + 1}"
        _keys(row, where, ("name", "role", "region", "host", "pue", "hosts"))
        name = _text(row["name"], f"{where} name")
        where = f"[[site]] {name}"
        if name in names:
            raise ConfigError(f"{where}: site name used twice")
        names.add(name)
        role = row["role"]
        if role not in ROLES:
            raise ConfigError(f"{where}: role must be one of {ROLES}, got {role!r}")
        region = _text(row["region"], f"{where} region")
        host = _text(row["host"], f"{where} host")
        if host not in hosts:
            raise ConfigError(f"{where}: unknown host type {host!r}; known: {sorted(hosts)}")
        pue = _number(row["pue"], f"{where} pue", minimum=1.0)
        fleet = row["hosts"]
        if fleet == ON_DEMAND:
            fleet = None
        elif fleet == LOCAL_PEAK:
            if role != "edge":
                raise ConfigError(f"{where}: hosts = \"{LOCAL_PEAK}\" is for edge sites only")
            fleet = None
            peak.append(len(sites))
        else:
            fleet = _integer(fleet, f"{where} hosts (or \"{ON_DEMAND}\" or \"{LOCAL_PEAK}\")", 1)
        if region not in regions:
            regions.append(region)
        sites.append(Site(name=name, role=role, region=regions.index(region), host=hosts[host],
                          pue=pue, speed=hosts[host].ops_per_core / ref_speed, hosts=fleet))
    return sites, regions, peak


def _latency(table, base, names):
    _keys(table, "[latency]", ("file",), ("column",))
    path = _path(base, table["file"], "[latency] file")
    column = _text(table.get("column", "rtt_ms"), "[latency] column")
    df = pd.read_csv(path)
    for col in ("from_site", "to_site", column):
        if col not in df.columns:
            raise ConfigError(f"{path}: no column {col}")
    pairs = df[["from_site", "to_site"]].astype(str)
    if pairs.duplicated().any():
        dup = pairs[pairs.duplicated()].head(3).values.tolist()
        raise ConfigError(f"{path}: site pairs listed twice, for example {dup}")
    m = df.pivot(index="from_site", columns="to_site", values=column)
    m = m.reindex(index=names, columns=names)
    if m.isna().to_numpy().any():
        gaps = [(a, b) for a in names for b in names if pd.isna(m.loc[a, b])]
        raise ConfigError(f"{path}: no {column} for {len(gaps)} site pair(s), for example {gaps[:3]}")
    rtt = m.to_numpy(dtype=float)
    if np.any(rtt < 0):
        raise ConfigError(f"{path}: negative round-trip times")
    return rtt


def _carbon(table, base, regions, start, hours):
    if not isinstance(table, dict) or "source" not in table:
        raise ConfigError("[carbon]: missing key(s) ['source']")
    source = table["source"]
    if source == "carboncast":
        _keys(table, "[carbon]", ("source", "dir", "files", "column"))
        folder = base / _text(table["dir"], "[carbon] dir")
        pattern = _text(table["files"], "[carbon] files")
        if "{region}" not in pattern:
            raise ConfigError("[carbon] files must contain {region}, for example "
                              "\"{region}_lifecycle_emissions.csv\"")
        paths = {r: folder / pattern.format(region=r) for r in regions}
        for r, p in paths.items():
            if not p.is_file():
                raise ConfigError(f"[carbon]: no file for region {r}: {p}")
        column = _text(table["column"], "[carbon] column")
        return carbon.read_region_files(paths, start, hours, column)
    if source == "hourly-csv":
        _keys(table, "[carbon]", ("source", "file"))
        return carbon.read_hourly_csv(_path(base, table["file"], "[carbon] file"), regions, start, hours)
    raise ConfigError(f"[carbon] source must be \"carboncast\" or \"hourly-csv\", got {source!r}")


def _network(table):
    if not isinstance(table, dict) or "model" not in table:
        raise ConfigError("[network]: missing key(s) ['model']")
    model = table["model"]
    if model == "power":
        _keys(table, "[network]", ("model",))
        return network.joules_per_byte_power_model()
    if model == "intensity":
        _keys(table, "[network]", ("model", "year"))
        return network.joules_per_byte("intensity", _integer(table["year"], "[network] year", 2015))
    if model == "fixed":
        _keys(table, "[network]", ("model", "j_per_byte"))
        return _number(table["j_per_byte"], "[network] j_per_byte", minimum=0.0)
    raise ConfigError(f"[network] model must be \"power\", \"intensity\" or \"fixed\", got {model!r}")


def load_scenario(path) -> Scenario:
    """Read and check a scenario file; returns a Scenario ready to build worlds."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"scenario file not found: {path}")
    with open(path, "rb") as fh:
        try:
            doc = tomllib.load(fh)
        except tomllib.TOMLDecodeError as err:
            raise ConfigError(f"{path}: {err}") from err
    unknown = sorted(set(doc) - TOP)
    if unknown:
        raise ConfigError(f"{path}: unknown section(s) {unknown}; allowed: {', '.join(sorted(TOP))}")
    missing = sorted(REQUIRED - set(doc))
    if missing:
        raise ConfigError(f"{path}: missing section(s) {missing}")
    base = path.parent
    slot_s, start, hours = _simulation(doc["simulation"])
    hosts, reference = _host_types(doc["hosts"], base)
    sites, regions, peak = _sites(doc["site"], hosts, reference)
    rtt = _latency(doc["latency"], base, [s.name for s in sites])
    ci = _carbon(doc["carbon"], base, regions, start, hours)
    j_per_byte = _network(doc["network"])
    tasks = None
    if "workload" in doc:
        tasks = load_workload(doc["workload"], base, sites, slot_s, hours * 3600.0)
    if peak:
        if tasks is None:
            names = [sites[i].name for i in peak]
            raise ConfigError(f"hosts = \"{LOCAL_PEAK}\" needs a [workload] section; sites {names}")
        horizon = int(round(hours * 3600.0 / slot_s))
        for i in peak:
            sites[i].hosts = local_peak_hosts(tasks, i, sites[i], slot_s, horizon)
    return Scenario(path=path, slot_s=slot_s, start=start, hours=hours, sites=sites,
                    regions=regions, rtt_ms=rtt, ci=ci, net_j_per_byte=j_per_byte, tasks=tasks)
