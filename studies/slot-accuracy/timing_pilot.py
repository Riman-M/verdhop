"""Timing pilot of the slot accuracy study (PLAN.md, Timing pilot).

Runs the heaviest cell (sub-second, load 0.9, seed 0, local-only) once on the
event-level model and records how long each step takes. It reports runtime
and task count only; placements and energy are not written or printed.

Usage, from the repository root:
    python studies/slot-accuracy/timing_pilot.py

Writes results/slot-accuracy/timing-pilot.csv.
"""

import os
import platform
import time
from pathlib import Path

import numpy as np
import pandas as pd

import cells
from verdhop.config import load_scenario
from verdhop.events import account_events, place_events
from verdhop.policies import make_policy

FAMILY, LOAD, SEED, POLICY = "sub-second", 0.9, 0, "local-only"
LIMIT_S = 600.0


def main():
    cells.check_carbon_files()
    path = cells.write_scenario(cells.ROOT / "data" / "slot-accuracy" / "scenarios", FAMILY, LOAD, SEED)

    t0 = time.perf_counter()
    scenario = load_scenario(path)
    t1 = time.perf_counter()
    world = scenario.event_world()
    choice = place_events(world, scenario.tasks, make_policy(POLICY))
    t2 = time.perf_counter()
    account_events(world, scenario.tasks, choice)
    t3 = time.perf_counter()

    model_s = t3 - t1
    row = {
        "family": FAMILY, "load": LOAD, "seed": SEED, "policy": POLICY, "model": "event-level",
        "tasks": len(scenario.tasks), "build_s": t1 - t0, "place_s": t2 - t1,
        "account_s": t3 - t2, "model_s": model_s, "limit_s": LIMIT_S,
        "over_limit": model_s > LIMIT_S,
        "machine": platform.platform(), "processor": platform.processor(),
        "logical_cpus": os.cpu_count(), "python": platform.python_version(), "numpy": np.__version__,
    }
    out = cells.ROOT / "results" / "slot-accuracy" / "timing-pilot.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([row]).to_csv(out, index=False)
    print(f"tasks {row['tasks']}; build {row['build_s']:.1f} s; place {row['place_s']:.1f} s; "
          f"account {row['account_s']:.1f} s; event-level model {model_s:.1f} s "
          f"({'over' if row['over_limit'] else 'within'} the {LIMIT_S:.0f} s limit)")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
