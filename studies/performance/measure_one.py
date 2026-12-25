"""One run of the performance study (PLAN.md), in a fresh process.

run_performance.py starts this script once per run and reads the last line
it prints, a JSON record. It can also be run by hand:

    python studies/performance/measure_one.py --model compiled --policy local-only --size 1000

Models: build-only, compiled, reference, event-level, exact, compile.
"""

import argparse
import ctypes
import json
import math
import os
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "studies" / "slot-accuracy"))

import cells  # noqa: E402

FAMILY, LOAD, SEED, SLOT_S = "ten-second", 0.6, 0, 60
LIMIT_S = 600.0
WARM_TASKS = 50
MODELS = ("build-only", "compiled", "reference", "event-level", "exact", "compile")


def peak_memory_mib():
    """Peak resident memory of this process, in MiB."""
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters),
                                                     wintypes.DWORD]
        kernel32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        ok = kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters),
                                              counters.cb)
        if not ok:
            sys.exit(f"ERROR: Windows did not report the process memory (error {ctypes.get_last_error()})")
        return counters.PeakWorkingSetSize / 2**20
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 2**20 if sys.platform == "darwin" else peak / 2**10


def arrival_s(size):
    return size / (5 * cells.edge_rate_per_s(FAMILY, LOAD))


def scenario_path(size):
    folder = ROOT / "data" / "performance" / "scenarios"
    folder.mkdir(parents=True, exist_ok=True)
    window = arrival_s(size)
    hours = math.ceil(window / 3600) + 2
    path = folder / f"{FAMILY}-n{size}.toml"
    path.write_text(cells.scenario_text(FAMILY, LOAD, SEED, SLOT_S, arrival_s=window, hours=hours),
                    encoding="utf-8")
    return path


def first(tasks, n):
    from verdhop.engine import Tasks
    return Tasks(tasks.slot[:n], tasks.home[:n], tasks.work_s[:n], tasks.nbytes[:n],
                 tasks.budget_ms[:n], arrival_s=tasks.arrival_s[:n])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, choices=MODELS)
    parser.add_argument("--policy", default="none")
    parser.add_argument("--size", type=int, required=True)
    parser.add_argument("--repeat", type=int, default=0)
    args = parser.parse_args()

    import numba
    import numpy as np
    from verdhop.config import load_scenario
    from verdhop.engine import account
    from verdhop.events import account_events, place_events
    from verdhop.exact import place_full
    from verdhop.policies import make_policy, run

    cells.check_carbon_files()
    record = {"model": args.model, "policy": args.policy, "target_size": args.size,
              "repeat": args.repeat}
    t0 = time.perf_counter()
    sc = load_scenario(scenario_path(args.size))
    record["build_s"] = time.perf_counter() - t0
    record["tasks"] = len(sc.tasks)

    place_s = account_s = float("nan")
    if args.model == "compile":
        world = sc.world()
        t = time.perf_counter()
        run(world, first(sc.tasks, WARM_TASKS), args.policy)
        record["compile_s"] = time.perf_counter() - t
    elif args.model == "compiled":
        warm = first(sc.tasks, WARM_TASKS)
        world = sc.world()
        account(world, warm, run(world, warm, args.policy))
        world = sc.world()
        t = time.perf_counter()
        choice = run(world, sc.tasks, args.policy)
        place_s = time.perf_counter() - t
        account(world, sc.tasks, choice)
        account_s = time.perf_counter() - t - place_s
    elif args.model == "reference":
        world = sc.world()
        t = time.perf_counter()
        choice = run(world, sc.tasks, args.policy, engine="reference")
        place_s = time.perf_counter() - t
        account(world, sc.tasks, choice)
        account_s = time.perf_counter() - t - place_s
    elif args.model == "event-level":
        world = sc.event_world()
        t = time.perf_counter()
        choice = place_events(world, sc.tasks, make_policy(args.policy))
        place_s = time.perf_counter() - t
        account_events(world, sc.tasks, choice)
        account_s = time.perf_counter() - t - place_s
    elif args.model == "exact":
        world = sc.world()
        choice, status, objective, info = place_full(world, sc.tasks, time_limit_s=LIMIT_S)
        place_s = info["build_s"] + info["solve_s"]
        record.update({"status": status, "exact_build_s": info["build_s"],
                       "exact_solve_s": info["solve_s"], "variables": info["variables"],
                       "rejected": info["rejected"], "rejection_lower_bound": info["rejection_lower_bound"],
                       "carbon_g": info["carbon_g"], "carbon_lower_bound_g": info["carbon_lower_bound_g"],
                       "mip_gap": info["mip_gap"]})

    record.update({"place_s": place_s, "account_s": account_s,
                   "tasks_per_s": record["tasks"] / place_s if place_s and place_s > 0 else float("nan"),
                   "peak_memory_mib": peak_memory_mib(),
                   "machine": platform.platform(), "processor": platform.processor(),
                   "logical_cpus": os.cpu_count(), "python": platform.python_version(),
                   "numpy": np.__version__, "numba": numba.__version__})
    print(json.dumps(record))


if __name__ == "__main__":
    main()
