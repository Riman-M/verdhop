"""Shared fixtures: a small scenario folder with three sites and three hours."""

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

INPUTS = Path(__file__).resolve().parents[1] / "inputs"

SCENARIO = """
[simulation]
slot_s = 60
start = "2021-04-05T00:00:00Z"
hours = 3

[hosts]
types = "hosts/host-types.csv"
curves = "hosts/specpower-curves.csv"
reference = "edge"

[[site]]
name = "edge-A"
role = "edge"
region = "A"
host = "edge"
pue = 1.5
hosts = 2

[[site]]
name = "edge-B"
role = "edge"
region = "B"
host = "edge"
pue = 1.5
hosts = 1

[[site]]
name = "cloud-A"
role = "cloud"
region = "A"
host = "cloud"
pue = 1.2
hosts = "on-demand"

[latency]
file = "rtt.csv"

[carbon]
source = "hourly-csv"
file = "ci.csv"

[network]
model = "power"
"""

NAMES = ["edge-A", "edge-B", "cloud-A"]
RTT = np.array([[0.0, 12.0, 30.0], [12.0, 0.0, 25.0], [30.0, 25.0, 0.0]])


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "hosts").mkdir()
    for name in ("host-types.csv", "specpower-curves.csv"):
        shutil.copy(INPUTS / name, tmp_path / "hosts" / name)
    rows = [(a, b, RTT[i, j]) for i, a in enumerate(NAMES) for j, b in enumerate(NAMES)]
    pd.DataFrame(rows, columns=["from_site", "to_site", "rtt_ms"]).to_csv(tmp_path / "rtt.csv", index=False)
    times = pd.date_range("2021-04-04 22:00", periods=8, freq="h", tz="UTC")
    pd.DataFrame({"UTC time": times.strftime("%Y-%m-%d %H:%M:%S"),
                  "A": np.arange(8) * 10.0 + 100.0, "B": np.arange(8) * 10.0 + 500.0}
                 ).to_csv(tmp_path / "ci.csv", index=False)
    (tmp_path / "scenario.toml").write_text(SCENARIO)
    return tmp_path


def write(folder, text):
    (folder / "scenario.toml").write_text(text)
    return folder / "scenario.toml"
