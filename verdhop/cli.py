"""Command line: verdhop <command> ...

    verdhop prepare-azure --trace-dir DIR --days 1-7 [--out-dir DIR]
    verdhop check SCENARIO.toml
"""

import argparse
import sys

from . import azure
from .config import load_scenario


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
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, FileNotFoundError) as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
