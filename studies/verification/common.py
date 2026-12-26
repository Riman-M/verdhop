"""Shared parts of the verification study (see PLAN.md)."""

import os
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "studies" / "slot-accuracy"))

import cells  # noqa: E402

OUT = ROOT / "results" / "verification"
DATA = ROOT / "data" / "verification"
POLICIES = ("local-only", "cloud-only", "latency-greedy", "carbon-greedy", "drift-plus-penalty")
PARAMS = {"drift-plus-penalty": {"v": 50.0, "target": 0.6}}


def machine(extra=None) -> dict:
    """Platform, processor and library versions, recorded on every output row."""
    import numba
    import scipy
    out = {"machine": platform.platform(), "processor": platform.processor(),
           "logical_cpus": os.cpu_count(), "python": platform.python_version(),
           "numpy": np.__version__, "numba": numba.__version__, "scipy": scipy.__version__,
           "pandas": pd.__version__}
    out.update(extra or {})
    return out


def subset(tasks, keep):
    """The tasks at positions keep (a boolean mask or an index array), in order."""
    from verdhop.engine import Tasks
    arrival = None if tasks.arrival_s is None else tasks.arrival_s[keep]
    return Tasks(tasks.slot[keep], tasks.home[keep], tasks.work_s[keep], tasks.nbytes[keep],
                 tasks.budget_ms[keep], arrival_s=arrival)


def rel_diff(a: float, b: float) -> float:
    """|a - b| relative to the larger magnitude; 0 when both are 0."""
    scale = max(abs(a), abs(b))
    return 0.0 if scale == 0 else abs(a - b) / scale


def append_rows(path: Path, rows: list, columns: list):
    """Append rows to a CSV with a fixed column order; stop if the file has other columns."""
    df = pd.DataFrame(rows)
    missing = [c for c in columns if c not in df.columns]
    if missing:
        sys.exit(f"ERROR: rows for {path.name} lack columns {missing}")
    df = df[columns]
    if path.is_file():
        old = pd.read_csv(path, nrows=0).columns.tolist()
        if old != columns:
            sys.exit(f"ERROR: {path} has other columns than this script writes; move it away to start again")
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, mode="a", header=not path.is_file(), index=False)


def done_keys(path: Path, keys: list) -> set:
    """Key tuples already present in a results file, for resuming."""
    if not path.is_file():
        return set()
    df = pd.read_csv(path)
    return set(map(tuple, df[keys].itertuples(index=False, name=None)))
