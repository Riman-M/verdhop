"""Main runs of the slot accuracy study (PLAN.md): 720 runs.

For each family, load and seed (a cell) the tasks are built once per slot
length from the same scenario settings, and the script stops unless they are
the same tasks at every slot length. Each policy then runs once on the
event-level model and once per slot length on the compiled slotted engine.

Each run gives one row of results/slot-accuracy/runs.csv:
    factors      family, load, seed, policy, model (event-level or slotted), slot_s
    tasks        tasks, placed, rejection_rate
    energy       dynamic_it_j (IT dynamic energy summed over sites),
                 transmission_j (bytes of offloaded tasks x network J per byte),
                 dynamic_energy_j (sum of site PUE x IT dynamic energy, plus transmission)
    carbon       carbon_dynamic_g, carbon_attributed_g (hosts off when empty),
                 carbon_attributed_edge_always_on_g
    agreement    same_outcome_share (slotted rows only: share of tasks with the
                 same site, or rejected, in the slotted and the event-level run)
    runtime_s    placement plus accounting, in seconds

Rows are written as each cell finishes. If runs.csv already holds a cell,
the cell is skipped, so an interrupted study can be continued; delete
runs.csv to start again.

Usage, from the repository root, after azure_fraction.py:
    python studies/slot-accuracy/run_slot_accuracy.py
"""

import sys
import time

import numpy as np
import pandas as pd

import cells
from verdhop.config import load_scenario
from verdhop.engine import Tasks, account
from verdhop.events import account_events, place_events
from verdhop.policies import make_policy, run

OUT = cells.ROOT / "results" / "slot-accuracy" / "runs.csv"
SCENARIOS = cells.ROOT / "data" / "slot-accuracy" / "scenarios"
TASK_FIELDS = ("arrival_s", "work_s", "home", "nbytes", "budget_ms")


def azure_fractions():
    path = cells.ROOT / "results" / "slot-accuracy" / "azure-selection.csv"
    if not path.is_file():
        sys.exit(f"ERROR: {path} not found; run azure_fraction.py first")
    df = pd.read_csv(path).set_index("load")["fraction"]
    missing = [load for load in cells.LOADS if load not in df.index]
    if missing:
        sys.exit(f"ERROR: {path} has no fraction for loads {missing}")
    return df.to_dict()


def cell_scenarios(family, load, seed, fractions):
    """The scenario at each slot length; stops unless the tasks are the same."""
    fraction = fractions[load] if family == "azure" else None
    scenarios = {}
    for slot_s in cells.SLOTS_S:
        path = cells.write_scenario(SCENARIOS, family, load, seed, slot_s, fraction)
        scenarios[slot_s] = load_scenario(path)
    first = scenarios[cells.SLOTS_S[0]].tasks
    for slot_s, sc in scenarios.items():
        for name in TASK_FIELDS:
            if not np.array_equal(getattr(sc.tasks, name), getattr(first, name)):
                sys.exit(f"ERROR: {family} load {load} seed {seed}: {name} differs at slot {slot_s} s")
    return scenarios


def energy(sites, tasks, choice, result, net_j_per_byte):
    pue = {s.name: s.pue for s in sites}
    it_j = sum(row["dynamic_it_j"] for row in result["sites"])
    facility_j = sum(row["dynamic_it_j"] * pue[row["site"]] for row in result["sites"])
    moved = (choice >= 0) & (choice != tasks.home)
    trans_j = float(tasks.nbytes[moved].sum() * net_j_per_byte)
    return {"dynamic_it_j": it_j, "transmission_j": trans_j, "dynamic_energy_j": facility_j + trans_j}


def row(factors, sc, choice, result, seconds, same=np.nan):
    out = dict(factors)
    out.update({"tasks": result["tasks"], "placed": result["placed"],
                "rejection_rate": result["violation_rate"]})
    out.update(energy(sc.sites, sc.tasks, choice, result, sc.net_j_per_byte))
    out.update({k: result[k] for k in ("carbon_dynamic_g", "carbon_attributed_g",
                                       "carbon_attributed_edge_always_on_g")})
    out.update({"same_outcome_share": same, "runtime_s": seconds})
    return out


def warm_up(sc):
    """Compile the slotted kernels once on a few tasks, so runtimes exclude compilation."""
    t = sc.tasks
    few = Tasks(t.slot[:50], t.home[:50], t.work_s[:50], t.nbytes[:50], t.budget_ms[:50],
                arrival_s=t.arrival_s[:50])
    for policy in cells.POLICIES:
        world = sc.world()
        account(world, few, run(world, few, policy))


def run_cell(family, load, seed, scenarios):
    rows = []
    for policy in cells.POLICIES:
        base = {"family": family, "load": load, "seed": seed, "policy": policy}
        sc = scenarios[cells.SLOTS_S[0]]
        world = sc.event_world()
        t0 = time.perf_counter()
        event_choice = place_events(world, sc.tasks, make_policy(policy))
        result = account_events(world, sc.tasks, event_choice)
        seconds = time.perf_counter() - t0
        rows.append(row({**base, "model": "event-level", "slot_s": np.nan}, sc, event_choice, result, seconds))
        for slot_s in cells.SLOTS_S:
            sc = scenarios[slot_s]
            world = sc.world()
            t0 = time.perf_counter()
            choice = run(world, sc.tasks, policy)
            result = account(world, sc.tasks, choice)
            seconds = time.perf_counter() - t0
            same = float(np.mean(choice == event_choice))
            rows.append(row({**base, "model": "slotted", "slot_s": slot_s}, sc, choice, result, seconds, same))
    return rows


def main():
    cells.check_carbon_files()
    fractions = azure_fractions()
    done = set()
    if OUT.is_file():
        old = pd.read_csv(OUT)
        done = set(zip(old["family"], old["load"], old["seed"]))
    todo = [(f, l, s) for f in cells.FAMILIES for l in cells.LOADS for s in cells.SEEDS
            if (f, l, s) not in done]
    print(f"{len(done)} cells already in {OUT.name}; {len(todo)} to run", flush=True)
    warmed = False
    for i, (family, load, seed) in enumerate(todo, 1):
        t0 = time.perf_counter()
        scenarios = cell_scenarios(family, load, seed, fractions)
        if not warmed:
            warm_up(scenarios[cells.SLOTS_S[0]])
            warmed = True
        rows = run_cell(family, load, seed, scenarios)
        del scenarios
        OUT.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(OUT, mode="a", header=not OUT.is_file(), index=False)
        print(f"[{i}/{len(todo)}] {family} load {load} seed {seed}: {rows[0]['tasks']} tasks, "
              f"{time.perf_counter() - t0:.0f} s", flush=True)
    runs = pd.read_csv(OUT)
    expected = len(cells.FAMILIES) * len(cells.LOADS) * len(cells.SEEDS) * len(cells.POLICIES) * (1 + len(cells.SLOTS_S))
    if len(runs) != expected:
        sys.exit(f"ERROR: {OUT} has {len(runs)} rows, expected {expected}")
    print(f"All {expected} runs in {OUT}")


if __name__ == "__main__":
    main()
