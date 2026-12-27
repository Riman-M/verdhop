"""The verdhop run command: rows written, values equal to the library's, and misuse refused."""

import csv

import pytest

from conftest import SCENARIO, write
from verdhop import cli
from verdhop.config import load_scenario
from verdhop.engine import account
from verdhop.events import account_events, place_events
from verdhop.policies import make_policy, run

WORKLOAD = """
[workload]
source = "synthetic"
seed = 3
rate_per_s = { "edge-A" = 0.02, "edge-B" = 0.02 }
work_s = { lognormal_mean = 5.0, lognormal_sigma = 0.8 }
bytes = [1000, 150528]
allowance_ms = 1000
arrival_window_s = 3600
"""


@pytest.fixture
def scenario(folder):
    return write(folder, SCENARIO + WORKLOAD)


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_run_writes_one_row_per_policy_with_the_library_values(scenario, tmp_path, capsys):
    out = tmp_path / "results" / "runs.csv"
    assert cli.main(["run", str(scenario), "--policy", "local-only", "--policy", "carbon-greedy",
                     "--out", str(out)]) == 0
    rows = read(out)
    assert [r["policy"] for r in rows] == ["local-only", "carbon-greedy"]
    assert list(rows[0]) == cli.RUN_COLUMNS
    sc = load_scenario(scenario)
    for r in rows:
        world = sc.world()
        expected = account(world, sc.tasks, run(world, sc.tasks, r["policy"]))
        assert int(r["tasks"]) == len(sc.tasks)
        assert int(r["placed"]) == expected["placed"]
        for key in ("carbon_dynamic_g", "carbon_attributed_g", "carbon_attributed_edge_always_on_g",
                    "carbon_transmission_g"):
            assert float(r[key]) == pytest.approx(expected[key], rel=1e-12)
        shares = float(r["share_local"]) + float(r["share_peer_edge"]) + float(r["share_cloud"])
        assert shares == pytest.approx(int(r["placed"]) / int(r["tasks"]))
    assert "wrote 2 rows" in capsys.readouterr().out


def test_run_event_level_and_drift_plus_penalty(scenario, tmp_path):
    out = tmp_path / "event.csv"
    assert cli.main(["run", str(scenario), "--policy", "latency-greedy", "--model", "event-level",
                     "--out", str(out)]) == 0
    r = read(out)[0]
    sc = load_scenario(scenario)
    world = sc.event_world()
    expected = account_events(world, sc.tasks, place_events(world, sc.tasks, make_policy("latency-greedy")))
    assert float(r["carbon_attributed_g"]) == pytest.approx(expected["carbon_attributed_g"], rel=1e-12)
    assert r["slot_s"] == ""
    out = tmp_path / "dpp.csv"
    assert cli.main(["run", str(scenario), "--policy", "drift-plus-penalty", "--v", "50",
                     "--target", "0.6", "--out", str(out)]) == 0
    assert read(out)[0]["policy"] == "drift-plus-penalty"


@pytest.mark.parametrize("extra, message", [
    (["--policy", "drift-plus-penalty"], "needs --v and --target"),
    (["--policy", "carbon-greedy", "--v", "50", "--target", "0.6"], "belong to drift-plus-penalty"),
    (["--policy", "drift-plus-penalty", "--v", "50"], "both --v and --target"),
    (["--policy", "carbon-greedy", "--policy", "carbon-greedy"], "more than once"),
    (["--policy", "carbon-greedy", "--model", "event-level", "--engine", "reference"], "slotted model only"),
    (["--policy", "drift-plus-penalty", "--v", "50", "--target", "0.6", "--model", "event-level"],
     "no event-level form"),
])
def test_run_misuse_stops(scenario, tmp_path, capsys, extra, message):
    assert cli.main(["run", str(scenario), *extra, "--out", str(tmp_path / "x.csv")]) == 1
    assert message in capsys.readouterr().err
    assert not (tmp_path / "x.csv").exists()


def test_run_needs_a_workload(folder, tmp_path, capsys):
    assert cli.main(["run", str(folder / "scenario.toml"), "--policy", "carbon-greedy",
                     "--out", str(tmp_path / "x.csv")]) == 1
    assert "no [workload]" in capsys.readouterr().err
