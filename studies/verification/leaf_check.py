"""Part 3 of the verification study (PLAN.md): verdhop's event-level model against LEAF.

For each case written by leaf_cases.py, verdhop's event-level model places the tasks
with carbon-greedy, and LEAF replays that placement: each placed task takes one compute
unit of its node from its start to its end, and each task placed away from home opens a
data flow on a direct link from its home node for the first second of the task, at a bit
rate equal to its data size in bits (PLAN.md, Changes, 26 December 2026). LEAF's power meters measure every node and every home's
outgoing links each second with a delay of 0.5 s. verdhop's slotted model with 1 s
slots places the same tasks with carbon-greedy as well.

One row per case and site goes to results/verification/leaf-check.csv. Rows are written
as each case finishes; a case already in the file is skipped.

Needs LEAF: pip install -e .[verify]

Usage, from the repository root, after leaf_cases.py:

    python studies/verification/leaf_check.py
"""

import math
import sys
import time
from importlib.metadata import version

import numpy as np
import pandas as pd

import common
from common import cells
from leaf_cases import FOLDER, LOADS, SEEDS

from verdhop.config import load_scenario
from verdhop.engine import account
from verdhop.events import account_events, place_events
from verdhop.policies import make_policy, run

OUT = common.OUT / "leaf-check.csv"
POLICY = "carbon-greedy"
TOL = 1e-3
LEAF_VERSION = "0.4.2"
COLUMNS = ["load", "seed", "site", "tasks", "placed", "placed_here", "sent_away",
           "verdhop_dynamic_j", "leaf_dynamic_j", "dynamic_rel_diff",
           "verdhop_network_j", "leaf_network_j", "network_rel_diff", "agree",
           "slotted_same_placements", "slotted_dynamic_j", "slotted_dynamic_rel_diff",
           "leaf_measurements", "verdhop_s", "leaf_s",
           "machine", "processor", "logical_cpus", "python", "numpy", "numba", "scipy", "pandas",
           "leafsim", "simpy", "networkx"]


def leaf_versions():
    try:
        import networkx
        import simpy
        import leaf  # noqa: F401
    except ImportError as e:
        sys.exit(f"ERROR: {e}; install LEAF with: pip install -e .[verify]")
    found = version("leafsim")
    if found != LEAF_VERSION:
        sys.exit(f"ERROR: the plan fixes LEAF {LEAF_VERSION}, found leafsim {found}")
    return {"leafsim": found, "simpy": simpy.__version__, "networkx": networkx.__version__}


def replay(sc, tasks, choice, window_s):
    """Energy per site (dynamic, J) and per home site (network, J) as LEAF measures them."""
    import simpy
    from leaf.application import DataFlow, Task
    from leaf.infrastructure import Infrastructure, Link, Node
    from leaf.power import PowerMeter, PowerModelLink, PowerModelNode

    n = len(sc.sites)
    nodes = []
    for site in sc.sites:
        h = site.host
        if site.hosts != 1 or len(h.load) != 2:
            sys.exit(f"ERROR: {site.name}: the LEAF check needs one host with a two-point power curve")
        nodes.append(Node(site.name, cu=h.cores,
                          power_model=PowerModelNode(max_power=float(h.watts[-1]),
                                                     static_power=float(h.watts[0]))))
    infra = Infrastructure()
    links = {}
    for a in range(n):
        for b in range(n):
            if a != b:
                links[a, b] = Link(nodes[a], nodes[b], bandwidth=math.inf,
                                   power_model=PowerModelLink(sc.net_j_per_byte / 8.0))
                infra.add_link(links[a, b])

    placed = np.nonzero(choice >= 0)[0]
    speed = np.array([s.speed for s in sc.sites])
    duration = tasks.work_s[placed] / speed[choice[placed]]
    start = tasks.arrival_s[placed]
    end = start + duration
    if not (np.all(start == np.round(start)) and np.all(duration == np.round(duration))):
        sys.exit("ERROR: the LEAF check needs whole-second starts and execution times")
    starts, ends, flow_ends = {}, {}, {}
    for k, s0, e0 in zip(placed, start, end):
        starts.setdefault(float(s0), []).append(k)
        ends.setdefault(float(e0), []).append(k)
        if choice[k] != tasks.home[k]:
            flow_ends.setdefault(float(s0) + 1.0, []).append(k)
    times = sorted(set(starts) | set(ends) | set(flow_ends))
    if times and times[-1] > window_s:
        sys.exit("ERROR: a task ends after the window")

    env = simpy.Environment()
    running, flows = {}, {}

    def controller(env):
        for t in times:
            yield env.timeout(t - env.now)
            for k in flow_ends.get(t, []):
                flows.pop(k).deallocate()
            for k in ends.get(t, []):        # a core is free at the instant its task ends
                running.pop(k).deallocate()
            for k in starts.get(t, []):
                s, h = int(choice[k]), int(tasks.home[k])
                task = Task(cu=1)
                task.allocate(nodes[s])
                running[k] = task
                if s != h:
                    # whole bits per second keep LEAF's bandwidth sums exact
                    flow = DataFlow(bit_rate=float(tasks.nbytes[k]) * 8.0)
                    flow.allocate([links[h, s]])
                    flows[k] = flow

    node_meters = [PowerMeter(node, name=f"node-{node.name}", measurement_interval=1) for node in nodes]
    link_meters = [PowerMeter([links[h, s] for s in range(n) if s != h], name=f"links-from-{h}",
                              measurement_interval=1) for h in range(n)]
    for meter in node_meters + link_meters:
        env.process(meter.run(env, delay=0.5))
    env.process(controller(env))
    env.run(until=window_s)
    if running or flows:
        sys.exit(f"ERROR: {len(running)} tasks and {len(flows)} data flows still run in LEAF "
                 "at the end of the window")
    counts = {len(m.measurements) for m in node_meters + link_meters}
    if counts != {int(window_s)}:
        sys.exit(f"ERROR: LEAF took {sorted(counts)} measurements, expected {int(window_s)}")
    dynamic = [sum(m.dynamic for m in meter.measurements) * 1.0 for meter in node_meters]
    network = [sum(m.dynamic for m in meter.measurements) * 1.0 for meter in link_meters]
    return dynamic, network, int(window_s)


def run_case(load, seed, versions):
    path = FOLDER / f"load{load:g}-seed{seed}.toml"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found; run leaf_cases.py first")
    sc = load_scenario(path)
    tasks = sc.tasks
    t = time.perf_counter()
    we = sc.event_world()
    choice = place_events(we, tasks, make_policy(POLICY))
    result = account_events(we, tasks, choice)
    verdhop_s = time.perf_counter() - t
    ws = sc.world()
    choice_s = run(ws, tasks, POLICY)
    result_s = account(ws, tasks, choice_s)
    same = bool(np.array_equal(choice, choice_s))
    t = time.perf_counter()
    dynamic, network, measurements = replay(sc, tasks, choice, we.window_s)
    leaf_s = time.perf_counter() - t
    rows = []
    for s, site in enumerate(sc.sites):
        ve, vs = result["sites"][s], result_s["sites"][s]
        if ve["site"] != site.name or vs["site"] != site.name:
            sys.exit("ERROR: site order differs between the models")
        d = common.rel_diff(ve["dynamic_it_j"], dynamic[s])
        nd = common.rel_diff(ve["transmission_from_j"], network[s])
        rows.append({"load": load, "seed": seed, "site": site.name, "tasks": len(tasks),
                     "placed": result["placed"], "placed_here": int(np.sum(choice == s)),
                     "sent_away": int(np.sum((choice >= 0) & (choice != s) & (tasks.home == s))),
                     "verdhop_dynamic_j": ve["dynamic_it_j"], "leaf_dynamic_j": dynamic[s],
                     "dynamic_rel_diff": d, "verdhop_network_j": ve["transmission_from_j"],
                     "leaf_network_j": network[s], "network_rel_diff": nd,
                     "agree": d <= TOL and nd <= TOL, "slotted_same_placements": same,
                     "slotted_dynamic_j": vs["dynamic_it_j"],
                     "slotted_dynamic_rel_diff": common.rel_diff(ve["dynamic_it_j"], vs["dynamic_it_j"]),
                     "leaf_measurements": measurements, "verdhop_s": verdhop_s, "leaf_s": leaf_s,
                     **common.machine(versions)})
    return rows


def main():
    versions = leaf_versions()
    cells.check_carbon_files()
    done = common.done_keys(OUT, ["load", "seed"])
    todo = [(l, s) for l in LOADS for s in SEEDS if (l, s) not in done]
    print(f"{len(done)} cases done, {len(todo)} to run")
    for i, (load, seed) in enumerate(todo, 1):
        rows = run_case(load, seed, versions)
        common.append_rows(OUT, rows, COLUMNS)
        worst = max(max(r["dynamic_rel_diff"], r["network_rel_diff"]) for r in rows)
        print(f"[{i}/{len(todo)}] load {load} seed {seed}: {rows[0]['tasks']} tasks, "
              f"{sum(r['agree'] for r in rows)} of {len(rows)} sites agree, largest difference "
              f"{worst:.2e}, slotted placements same: {rows[0]['slotted_same_placements']}, "
              f"LEAF {rows[0]['leaf_s']:.0f} s", flush=True)
    df = pd.read_csv(OUT)
    expected = len(LOADS) * len(SEEDS) * 5
    if len(df) != expected:
        sys.exit(f"ERROR: {OUT} has {len(df)} rows, expected {expected}")
    print(f"{int(df['agree'].sum())} of {len(df)} site rows agree; written to {OUT}")


if __name__ == "__main__":
    main()
