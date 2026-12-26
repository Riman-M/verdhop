"""Inputs for Part 3 of the verification study (PLAN.md): the cases of the LEAF check.

Writes into data/verification/leaf/:

    host-types-linear.csv, curves-linear.csv  the edge host of inputs/ with a two-point
                                              curve between its idle and full-load power
    tasks-load<L>-seed<S>.csv                 one task file per case (source task-csv)
    load<L>-seed<S>.toml                      one scenario per case: the five edge sites
                                              of the slot accuracy study, one host each

Tasks of a case: for each edge site, a Poisson number of arrivals over one hour at the
rate of the slot accuracy study (ten-second family), placed uniformly in the hour and
rounded down to whole seconds; work lognormal (median 10 s, sigma 1) rounded up to
whole seconds; data size drawn with equal chance from the three sizes of that study;
budget = execution time + the largest round trip between two edge sites + 1 ms. The
random draws of a case come from numpy's default generator seeded with [10 x load, seed].

Usage, from the repository root:

    python studies/verification/leaf_cases.py
"""

import math
import sys

import numpy as np
import pandas as pd

import common
from common import cells

FOLDER = common.DATA / "leaf"
LOADS = (0.3, 0.6, 0.9)
SEEDS = tuple(range(10))
HOUR_S = 3600
HOURS = 2
FAMILY = "ten-second"
HOST = "edge-linear"


def linear_host():
    """Host type and two-point curve of the edge host, written from the files in inputs/."""
    meta = pd.read_csv(common.ROOT / "inputs" / "host-types.csv")
    curves = pd.read_csv(common.ROOT / "inputs" / "specpower-curves.csv")
    edge = meta[meta["host_type"] == "edge"]
    if len(edge) != 1:
        sys.exit("ERROR: inputs/host-types.csv must hold exactly one edge host type")
    c = curves[curves["host_type"] == "edge"].set_index("load_pct")["watts"]
    if 0 not in c.index or 100 not in c.index:
        sys.exit("ERROR: the edge curve in inputs/specpower-curves.csv lacks the 0 or 100 percent point")
    out_meta = edge.assign(host_type=HOST)
    out_curves = pd.DataFrame({"host_type": HOST, "load_pct": [0, 100], "watts": [c[0], c[100]]})
    FOLDER.mkdir(parents=True, exist_ok=True)
    out_meta.to_csv(FOLDER / "host-types-linear.csv", index=False)
    out_curves.to_csv(FOLDER / "curves-linear.csv", index=False)
    return float(c[0]), float(c[100])


def edge_sites():
    sites = pd.read_csv(common.HERE.parent / "slot-accuracy" / "inputs" / "sites.csv")
    pue = pd.read_csv(common.HERE.parent / "slot-accuracy" / "inputs" / "pue.csv").set_index("site")["pue"]
    edges = sites[sites["role"] == "edge"].copy()
    if len(edges) != 5:
        sys.exit(f"ERROR: expected five edge sites, found {len(edges)}")
    edges["pue"] = edges["site"].map(pue)
    if edges["pue"].isna().any():
        sys.exit("ERROR: an edge site has no PUE in pue.csv")
    return edges


def largest_edge_rtt(names):
    if not cells.SITE_RTT.is_file():
        sys.exit(f"ERROR: {cells.SITE_RTT} not found; run studies/slot-accuracy/build_site_rtt.py first")
    rtt = pd.read_csv(cells.SITE_RTT)
    pairs = rtt[rtt["from_site"].isin(names) & rtt["to_site"].isin(names)]
    if len(pairs) != len(names) ** 2:
        sys.exit(f"ERROR: {cells.SITE_RTT} lacks some edge site pairs")
    return float(pairs["rtt_ms"].max())


def case_tasks(load, seed, names, budget_extra_ms):
    rng = np.random.default_rng([int(round(10 * load)), seed])
    rate = cells.edge_rate_per_s(FAMILY, load)
    parts = []
    for name in names:
        n = rng.poisson(rate * HOUR_S)
        arrival = np.floor(rng.uniform(0.0, HOUR_S, n))
        work = np.ceil(rng.lognormal(math.log(cells.MEDIAN_S[FAMILY]), cells.SIGMA, n))
        nbytes = rng.choice(np.array(cells.BYTES), n)
        parts.append(pd.DataFrame({"arrival_s": arrival, "home_site": name, "work_s": work,
                                   "bytes": nbytes, "budget_ms": work * 1000.0 + budget_extra_ms}))
    df = pd.concat(parts, ignore_index=True)
    return df.sort_values("arrival_s", kind="stable").reset_index(drop=True)


def scenario_text(edges, tasks_file):
    q = cells._q
    lines = ["[simulation]", "slot_s = 1", f'start = "{cells.START}"', f"hours = {HOURS}", "",
             "[hosts]", f"types = {q(FOLDER / 'host-types-linear.csv')}",
             f"curves = {q(FOLDER / 'curves-linear.csv')}", f'reference = "{HOST}"', ""]
    for s in edges.itertuples():
        lines += ["[[site]]", f'name = "{s.site}"', 'role = "edge"', f'region = "{s.region}"',
                  f'host = "{HOST}"', f"pue = {s.pue}", "hosts = 1", ""]
    lines += ["[latency]", f"file = {q(cells.SITE_RTT)}", "",
              "[carbon]", 'source = "carboncast"', f"dir = {q(cells.CARBON_DIR)}",
              'files = "{region}_lifecycle_emissions.csv"', 'column = "carbon_intensity"', "",
              "[network]", 'model = "power"', "",
              "[workload]", 'source = "task-csv"', f"file = {q(tasks_file)}", ""]
    return "\n".join(lines)


def main():
    cells.check_carbon_files()
    idle, full = linear_host()
    edges = edge_sites()
    names = list(edges["site"])
    extra = largest_edge_rtt(names) + 1.0
    print(f"edge host curve {idle:g} W to {full:g} W; budget allowance {extra:.3f} ms")
    for load in LOADS:
        for seed in SEEDS:
            tasks = case_tasks(load, seed, names, extra)
            tasks_file = FOLDER / f"tasks-load{load:g}-seed{seed}.csv"
            tasks.to_csv(tasks_file, index=False)
            (FOLDER / f"load{load:g}-seed{seed}.toml").write_text(scenario_text(edges, tasks_file),
                                                                encoding="utf-8")
            print(f"load {load} seed {seed}: {len(tasks)} tasks")


if __name__ == "__main__":
    main()
