"""Command line: verdhop <command> ...

    verdhop prepare-azure --trace-dir DIR --days 1-7 [--out-dir DIR]
    verdhop check SCENARIO.toml
    verdhop run SCENARIO.toml --policy carbon-greedy [--policy ...] --out RESULTS.csv
"""

import argparse
import csv
import platform
import sys
import time
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np

from . import azure
from .config import load_scenario
from .engine import account
from .events import account_events, place_events
from .policies import BUILT_IN, make_policy, run

RUN_COLUMNS = ["scenario", "model", "slot_s", "policy", "tasks", "placed", "rejected",
               "share_local", "share_peer_edge", "share_cloud", "carbon_dynamic_g",
               "carbon_attributed_g", "carbon_attributed_edge_always_on_g",
               "carbon_transmission_g", "place_s", "account_s", "verdhop", "python"]


def _prepare_azure(args):
    azure.prepare(args.trace_dir, azure.parse_days(args.days), args.out_dir)


def _check(args):
    sc = load_scenario(args.scenario)
    n_edge = sum(s.role == "edge" for s in sc.sites)
    print(f"{sc.path}: {len(sc.sites)} sites ({n_edge} edge), {len(sc.regions)} regions, "
          f"{sc.hours} hours from {sc.start.isoformat()}, slot {sc.slot_s:g} s")
    for s in sc.sites:
        fleet = "on demand" if s.hosts is None else f"{s.hosts} hosts"
        print(f"  {s.name}: {s.role}, region {sc.regions[s.region]}, {s.host.name}, "
              f"PUE {s.pue:g}, speed {s.speed:.3f}, {fleet}")
    if sc.tasks is not None:
        print(f"  workload: {len(sc.tasks)} tasks")


def _shares(sites, tasks, choice):
    placed = choice >= 0
    n = len(choice)
    roles = np.array([site.role for site in sites])
    local = placed & (choice == tasks.home)
    cloud = placed & (roles[np.maximum(choice, 0)] == "cloud")
    peer = placed & ~local & ~cloud
    return {name: float(mask.sum() / n) if n else 0.0
            for name, mask in (("share_local", local), ("share_peer_edge", peer), ("share_cloud", cloud))}


def _verdhop_version():
    try:
        return version("verdhop")
    except PackageNotFoundError:
        return "not installed"


def _run(args):
    sc = load_scenario(args.scenario)
    if sc.tasks is None:
        raise ValueError(f"{sc.path} has no [workload] section, so there are no tasks to place")
    params = {}
    if args.v is not None or args.target is not None:
        if args.v is None or args.target is None:
            raise ValueError("drift-plus-penalty needs both --v and --target")
        params = {"v": args.v, "target": args.target}
    if params and "drift-plus-penalty" not in args.policy:
        raise ValueError("--v and --target belong to drift-plus-penalty, which is not among the policies")
    if "drift-plus-penalty" in args.policy and not params:
        raise ValueError("drift-plus-penalty needs --v and --target")
    if args.model == "event-level" and args.engine != "compiled":
        raise ValueError("--engine applies to the slotted model only")
    if len(set(args.policy)) != len(args.policy):
        raise ValueError("a policy is given more than once")
    out = Path(args.out)
    rows = []
    for name in args.policy:
        p = params if name == "drift-plus-penalty" else {}
        t = time.perf_counter()
        if args.model == "slotted":
            world = sc.world()
            choice = run(world, sc.tasks, name, engine=args.engine, **p)
            place_s = time.perf_counter() - t
            t = time.perf_counter()
            result = account(world, sc.tasks, choice)
        else:
            world = sc.event_world()
            choice = place_events(world, sc.tasks, make_policy(name, **p))
            place_s = time.perf_counter() - t
            t = time.perf_counter()
            result = account_events(world, sc.tasks, choice)
        account_s = time.perf_counter() - t
        row = {"scenario": str(sc.path), "model": args.model,
               "slot_s": sc.slot_s if args.model == "slotted" else "", "policy": name,
               "tasks": len(sc.tasks), "placed": int(result["placed"]),
               "rejected": len(sc.tasks) - int(result["placed"]),
               **_shares(sc.sites, sc.tasks, choice),
               "carbon_dynamic_g": result["carbon_dynamic_g"],
               "carbon_attributed_g": result["carbon_attributed_g"],
               "carbon_attributed_edge_always_on_g": result["carbon_attributed_edge_always_on_g"],
               "carbon_transmission_g": result["carbon_transmission_g"],
               "place_s": place_s, "account_s": account_s,
               "verdhop": _verdhop_version(), "python": platform.python_version()}
        rows.append(row)
        print(f"{name}: {row['placed']} of {row['tasks']} tasks placed, "
              f"dynamic carbon {row['carbon_dynamic_g']:.6g} g, attributed {row['carbon_attributed_g']:.6g} g")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=RUN_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} rows to {out}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="verdhop")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare-azure", help="prepare days of the Azure Functions 2019 trace")
    p.add_argument("--trace-dir", required=True, help="folder with the extracted trace files")
    p.add_argument("--days", required=True, help="for example 1-7 or 1,3")
    p.add_argument("--out-dir", default="data/functions", help="where to write (default data/functions)")
    p.set_defaults(func=_prepare_azure)
    p = sub.add_parser("check", help="read a scenario file and print what it describes")
    p.add_argument("scenario")
    p.set_defaults(func=_check)
    p = sub.add_parser("run", help="place a scenario's tasks with one or more policies and write the results")
    p.add_argument("scenario")
    p.add_argument("--policy", action="append", required=True, choices=BUILT_IN,
                   help="a built-in policy; give it more than once to run several")
    p.add_argument("--model", choices=("slotted", "event-level"), default="slotted",
                   help="slotted (default) or event-level")
    p.add_argument("--engine", choices=("compiled", "reference"), default="compiled",
                   help="version of the slotted model (default compiled)")
    p.add_argument("--v", type=float, help="drift-plus-penalty: weight of carbon")
    p.add_argument("--target", type=float, help="drift-plus-penalty: target utilisation")
    p.add_argument("--out", required=True, help="CSV file to write, one row per policy")
    p.set_defaults(func=_run)
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, FileNotFoundError) as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
