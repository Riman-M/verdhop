"""Scenario files for the cells of the slot accuracy study (see PLAN.md).

A cell is a duration family, a load and a seed. scenario_text gives the
scenario for one cell at one slot length; the event-level model reads the
same file. Inputs are read from the repository:

    studies/slot-accuracy/inputs/sites.csv and pue.csv
    results/slot-accuracy/site-rtt.csv          (build_site_rtt.py)
    inputs/host-types.csv, inputs/specpower-curves.csv
    data/carboncast/<REGION>_lifecycle_emissions.csv
    data/azure-functions-2019/                  (verdhop prepare-azure, day 1)

data/ is not in Git; check_carbon_files compares the CarbonCast files with
the Git blob ids of CarbonCast commit 12d6989.
"""

import hashlib
import math
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

START = "2021-07-05T00:00:00Z"
CARBON_HOURS = 12
ARRIVAL_S = 6 * 3600
EDGE_CORES = 32
BYTES = [1000, 150528, 6220800]
ALLOWANCE_MS = 40
SIGMA = 1.0
MEDIAN_S = {"sub-second": 0.2, "ten-second": 10.0, "minutes": 120.0}
FAMILIES = ("sub-second", "ten-second", "minutes", "azure")
LOADS = (0.3, 0.6, 0.9)
SEEDS = (0, 1, 2, 3, 4)
SLOTS_S = (1, 10, 60)
POLICIES = ("local-only", "latency-greedy", "carbon-greedy")
AZURE_DAY = 1
AZURE_MINUTES = (0, 359)
AZURE_MAX_AVG_S = 3600

CARBON_DIR = ROOT / "data" / "carboncast"
AZURE_DIR = ROOT / "data" / "azure-functions-2019"
SITE_RTT = ROOT / "results" / "slot-accuracy" / "site-rtt.csv"
CARBONCAST_BLOBS = {  # git hash-object at CarbonCast commit 12d6989, data/<R>/<R>_lifecycle_emissions.csv
    "DE": "bece8ecd5154c8195b37a7ecba9a32936fa09412",
    "ES": "c0219d08d01d039b672800402eca3351195e9828",
    "NL": "28ef021ee119db0334d9b54614a95f2614369ad4",
    "PL": "4a536976361b289b2d776c808dfa73e118e65d0d",
    "SE": "2ec1e01b466a3cf20ea92a89c3b870b7d0e09847",
}


def _blob_id(path: Path) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def check_carbon_files():
    """Stop unless each CarbonCast file is present and equal to the one at commit 12d6989."""
    for region, blob in CARBONCAST_BLOBS.items():
        path = CARBON_DIR / f"{region}_lifecycle_emissions.csv"
        if not path.is_file():
            sys.exit(f"ERROR: CarbonCast file not found: {path} (see studies/slot-accuracy/inputs/SOURCES.md)")
        if _blob_id(path) != blob:
            sys.exit(f"ERROR: {path} differs from CarbonCast commit 12d6989")


def edge_rate_per_s(family: str, load: float) -> float:
    """Poisson rate per edge site: load x cores / E[work], E[work] = median x exp(sigma^2 / 2)."""
    return load * EDGE_CORES / (MEDIAN_S[family] * math.exp(SIGMA ** 2 / 2))


def _sites():
    sites = pd.read_csv(HERE / "inputs" / "sites.csv")
    pue = pd.read_csv(HERE / "inputs" / "pue.csv").set_index("site")["pue"]
    missing = sorted(set(sites["site"]) - set(pue.index))
    if missing:
        sys.exit(f"ERROR: no PUE for sites {missing}")
    sites["pue"] = sites["site"].map(pue)
    return sites


def _q(path: Path) -> str:
    return '"' + path.as_posix() + '"'


def azure_table(fraction: float, seed: int) -> dict:
    return {"source": "azure-functions-2019", "dir": str(AZURE_DIR),
            "days": [AZURE_DAY, AZURE_DAY], "minutes": list(AZURE_MINUTES),
            "max_avg_duration_s": AZURE_MAX_AVG_S, "fraction": fraction, "seed": seed,
            "bytes": BYTES, "allowance_ms": ALLOWANCE_MS}


def scenario_text(family: str, load: float, seed: int, slot_s: int = 60,
                  azure_fraction: float | None = None, arrival_s: float = ARRIVAL_S,
                  hours: int = CARBON_HOURS) -> str:
    """Scenario of one cell. arrival_s and hours default to the slot accuracy study;
    the performance study changes them to scale the instance."""
    if family not in FAMILIES:
        sys.exit(f"ERROR: unknown family {family}; use one of {FAMILIES}")
    if not SITE_RTT.is_file():
        sys.exit(f"ERROR: {SITE_RTT} not found; run build_site_rtt.py first")
    sites = _sites()
    edges = list(sites.loc[sites["role"] == "edge", "site"])
    lines = ["[simulation]", f"slot_s = {slot_s}", f'start = "{START}"', f"hours = {hours}", "",
             "[hosts]", f"types = {_q(ROOT / 'inputs' / 'host-types.csv')}",
             f"curves = {_q(ROOT / 'inputs' / 'specpower-curves.csv')}", 'reference = "edge"', ""]
    for s in sites.itertuples():
        fleet = "1" if s.role == "edge" else '"on-demand"'
        lines += ["[[site]]", f'name = "{s.site}"', f'role = "{s.role}"', f'region = "{s.region}"',
                  f'host = "{s.role}"', f"pue = {s.pue}", f"hosts = {fleet}", ""]
    lines += ["[latency]", f"file = {_q(SITE_RTT)}", "",
              "[carbon]", 'source = "carboncast"', f"dir = {_q(CARBON_DIR)}",
              'files = "{region}_lifecycle_emissions.csv"', 'column = "carbon_intensity"', "",
              "[network]", 'model = "power"', "", "[workload]"]
    bytes_list = "[" + ", ".join(str(b) for b in BYTES) + "]"
    if family == "azure":
        if azure_fraction is None:
            sys.exit("ERROR: the azure family needs its thinning fraction")
        t = azure_table(azure_fraction, seed)
        lines += ['source = "azure-functions-2019"', f"dir = {_q(AZURE_DIR)}",
                  f"days = [{AZURE_DAY}, {AZURE_DAY}]", f"minutes = [{AZURE_MINUTES[0]}, {AZURE_MINUTES[1]}]",
                  f"max_avg_duration_s = {AZURE_MAX_AVG_S}", f"fraction = {t['fraction']!r}"]
    else:
        rate = edge_rate_per_s(family, load)
        rates = ", ".join(f'"{e}" = {rate!r}' for e in edges)
        lines += ['source = "synthetic"', f"rate_per_s = {{ {rates} }}",
                  f"work_s = {{ lognormal_mean = {math.log(MEDIAN_S[family])!r}, lognormal_sigma = {SIGMA} }}",
                  f"arrival_window_s = {arrival_s!r}"]
    lines += [f"seed = {seed}", f"bytes = {bytes_list}", f"allowance_ms = {ALLOWANCE_MS}", ""]
    return "\n".join(lines)


def write_scenario(folder: Path, family: str, load: float, seed: int, slot_s: int = 60,
                   azure_fraction: float | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{family}-load{load:g}-seed{seed}-slot{slot_s}.toml"
    path.write_text(scenario_text(family, load, seed, slot_s, azure_fraction), encoding="utf-8")
    return path
