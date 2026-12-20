"""Scenario files: what is read, and that every mistake stops with a message."""

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from verdhop import network
from verdhop.config import ConfigError, load_scenario
from verdhop.engine import Tasks, account, place
from verdhop.policies import POLICIES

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


def test_reads_a_complete_scenario(folder):
    sc = load_scenario(folder / "scenario.toml")
    assert [s.name for s in sc.sites] == NAMES
    assert sc.regions == ["A", "B"]
    assert [s.region for s in sc.sites] == [0, 1, 0]
    assert np.array_equal(sc.rtt_ms, RTT)
    # window starts at 00:00, two hours after the first row of ci.csv
    assert np.array_equal(sc.ci, [[120.0, 130.0, 140.0], [520.0, 530.0, 540.0]])
    assert sc.net_j_per_byte == pytest.approx(network.joules_per_byte_power_model())
    edge, cloud = sc.sites[0], sc.sites[2]
    assert edge.speed == 1.0
    assert cloud.speed == pytest.approx(cloud.host.ops_per_core / edge.host.ops_per_core)
    assert edge.hosts == 2 and cloud.hosts is None
    w = sc.world()
    assert w.horizon_slots == 180 and w.slot_s == 60.0
    assert w.capacity(0) == 2 * edge.host.cores * 60.0


def test_world_from_a_scenario_runs(folder):
    sc = load_scenario(folder / "scenario.toml")
    w = sc.world()
    t = Tasks(np.array([0, 61]), np.array([0, 1]), np.array([2.0, 3.0]),
              np.array([1e3, 1e3]), np.array([5e4, 5e4]))
    r = account(w, t, place(w, t, POLICIES["carbon-greedy"]))
    assert r["placed"] == 2


def test_worlds_do_not_share_their_ledger(folder):
    sc = load_scenario(folder / "scenario.toml")
    a, b = sc.world(), sc.world()
    a.add(0, 0, 10.0)
    assert b.used.sum() == 0.0


def test_slot_length_comes_from_the_file(folder):
    sc = load_scenario(write(folder, SCENARIO.replace("slot_s = 60", "slot_s = 10")))
    w = sc.world()
    assert w.slot_s == 10.0 and w.horizon_slots == 3 * 360


def test_paths_are_read_from_the_scenario_folder(folder, monkeypatch, tmp_path_factory):
    monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))
    assert len(load_scenario(folder / "scenario.toml").sites) == 3


@pytest.mark.parametrize("old, new, message", [
    ("hours = 3", "hours = 3\nseed = 1", "unknown key"),
    ("pue = 1.2", "pue_value = 1.2", "unknown key"),
    ("[network]", "[networks]", "unknown section"),
    ("hours = 3\n", "", "missing key"),
    ('reference = "edge"', 'reference = "laptop"', "reference"),
    ('host = "cloud"', 'host = "gpu"', "unknown host type"),
    ('role = "cloud"', 'role = "fog"', "role must be"),
    ('hosts = "on-demand"', 'hosts = "lots"', "whole number"),
    ("hosts = 1", "hosts = 0", "whole number"),
    ("hosts = 1", "hosts = 1.5", "whole number"),
    ("hosts = 1", "hosts = true", "whole number"),
    ("pue = 1.2", "pue = 0.9", "at least 1"),
    ('name = "edge-B"', 'name = "edge-A"', "used twice"),
    ("slot_s = 60", "slot_s = 7", "does not divide an hour"),
    ("slot_s = 60", "slot_s = 0", "positive"),
    ('start = "2021-04-05T00:00:00Z"', 'start = "2021-04-05T00:00:00"', "time zone"),
    ('start = "2021-04-05T00:00:00Z"', 'start = "2021-04-05T00:30:00Z"', "on the hour"),
    ('file = "ci.csv"', 'file = "missing.csv"', "file not found"),
    ('source = "hourly-csv"', 'source = "electricitymaps"', "source must be"),
    ('model = "power"', 'model = "intensity"', "missing key"),
    ('model = "power"', 'model = "power"\nyear = 2021', "unknown key"),
    ('model = "power"', 'model = "fixed"\nj_per_byte = -1', "at least 0"),
])
def test_mistakes_stop_with_a_message(folder, old, new, message):
    assert old in SCENARIO
    with pytest.raises(ConfigError, match=message):
        load_scenario(write(folder, SCENARIO.replace(old, new, 1)))


def test_network_models(folder):
    sc = load_scenario(write(folder, SCENARIO.replace('model = "power"', 'model = "intensity"\nyear = 2021')))
    assert sc.net_j_per_byte == pytest.approx(network.joules_per_byte("intensity", 2021))
    sc = load_scenario(write(folder, SCENARIO.replace('model = "power"', 'model = "fixed"\nj_per_byte = 2.5e-7')))
    assert sc.net_j_per_byte == 2.5e-7


def test_missing_latency_pair_stops(folder):
    df = pd.read_csv(folder / "rtt.csv")
    df[~((df.from_site == "edge-B") & (df.to_site == "cloud-A"))].to_csv(folder / "rtt.csv", index=False)
    with pytest.raises(ConfigError, match="no rtt_ms for 1 site pair"):
        load_scenario(folder / "scenario.toml")


def test_duplicate_latency_pair_stops(folder):
    df = pd.read_csv(folder / "rtt.csv")
    pd.concat([df, df.iloc[[1]]]).to_csv(folder / "rtt.csv", index=False)
    with pytest.raises(ConfigError, match="listed twice"):
        load_scenario(folder / "scenario.toml")


def test_latency_column_can_be_named(folder):
    df = pd.read_csv(folder / "rtt.csv")
    df["rtt_p90_ms"] = df["rtt_ms"] * 2
    df.to_csv(folder / "rtt.csv", index=False)
    sc = load_scenario(write(folder, SCENARIO.replace('file = "rtt.csv"', 'file = "rtt.csv"\ncolumn = "rtt_p90_ms"')))
    assert np.array_equal(sc.rtt_ms, RTT * 2)


def test_missing_carbon_hour_stops(folder):
    df = pd.read_csv(folder / "ci.csv")
    df.drop(index=3).to_csv(folder / "ci.csv", index=False)
    with pytest.raises(ValueError, match="missing hours"):
        load_scenario(folder / "scenario.toml")


def test_missing_carbon_region_stops(folder):
    pd.read_csv(folder / "ci.csv").drop(columns="B").to_csv(folder / "ci.csv", index=False)
    with pytest.raises(ValueError, match="no column for regions"):
        load_scenario(folder / "scenario.toml")


def test_carboncast_files_per_region(folder):
    times = pd.date_range("2021-04-05", periods=3, freq="h", tz="UTC").strftime("%Y-%m-%d %H:%M:%S")
    (folder / "cc").mkdir()
    for region, base in (("A", 200.0), ("B", 600.0)):
        pd.DataFrame({"UTC time": times, "carbon_intensity": base + np.arange(3), "other": 0.0}
                     ).to_csv(folder / "cc" / f"{region}_lifecycle_emissions.csv", index=False)
    text = SCENARIO.replace('source = "hourly-csv"\nfile = "ci.csv"',
                            'source = "carboncast"\ndir = "cc"\n'
                            'files = "{region}_lifecycle_emissions.csv"\ncolumn = "carbon_intensity"')
    sc = load_scenario(write(folder, text))
    assert np.array_equal(sc.ci, [[200.0, 201.0, 202.0], [600.0, 601.0, 602.0]])
    with pytest.raises(ConfigError, match="no file for region"):
        load_scenario(write(folder, text.replace("lifecycle", "direct")))
    with pytest.raises(ValueError, match="column carbon not found"):
        load_scenario(write(folder, text.replace('column = "carbon_intensity"', 'column = "carbon"')))
