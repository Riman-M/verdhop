"""Workload sources, local-peak fleets and the command line."""

import tomllib

import numpy as np
import pandas as pd
import pytest

from conftest import SCENARIO, write
from verdhop import azure, cli
from verdhop.config import ConfigError, load_scenario
from verdhop.engine import account, place
from verdhop.policies import POLICIES
from verdhop.workload import WorkloadError
from verdhop.workload import azure_selection as selection

TASK_CSV = '\n[workload]\nsource = "task-csv"\nfile = "tasks.csv"\n'

SYNTHETIC = """
[workload]
source = "synthetic"
seed = 0
rate_per_s = { "edge-A" = 0.5, "edge-B" = 0.2 }
work_s = { lognormal_mean = -1.0, lognormal_sigma = 1.0 }
bytes = [1000, 150528]
allowance_ms = 40
"""


def tasks_file(folder, rows):
    pd.DataFrame(rows, columns=["arrival_s", "home_site", "work_s", "bytes", "budget_ms"]
                 ).to_csv(folder / "tasks.csv", index=False)


# task-csv

def test_task_csv_is_read_sorted_and_slotted(folder):
    tasks_file(folder, [(125.0, "edge-B", 2.0, 10.0, 5000.0),
                        (5.0, "edge-A", 1.0, 0.0, 4000.0),
                        (60.0, "edge-A", 3.0, 5.0, 3500.0)])
    sc = load_scenario(write(folder, SCENARIO + TASK_CSV))
    t = sc.tasks
    assert list(t.slot) == [0, 1, 2]
    assert list(t.home) == [0, 0, 1]
    assert list(t.work_s) == [1.0, 3.0, 2.0]
    assert list(t.budget_ms) == [4000.0, 3500.0, 5000.0]
    sc10 = load_scenario(write(folder, SCENARIO.replace("slot_s = 60", "slot_s = 10") + TASK_CSV))
    assert list(sc10.tasks.slot) == [0, 6, 12]
    w = sc.world()
    assert account(w, t, place(w, t, POLICIES["local-only"]))["placed"] == 3


@pytest.mark.parametrize("row, message", [
    ((5.0, "edge-C", 1.0, 0.0, 400.0), "edge site"),
    ((5.0, "cloud-A", 1.0, 0.0, 400.0), "edge site"),
    ((3 * 3600.0, "edge-A", 1.0, 0.0, 400.0), "carbon window"),
    ((-1.0, "edge-A", 1.0, 0.0, 400.0), "carbon window"),
    ((5.0, "edge-A", 0.0, 0.0, 400.0), "positive"),
    ((5.0, "edge-A", 1.0, -1.0, 400.0), "positive"),
])
def test_task_csv_mistakes_stop(folder, row, message):
    tasks_file(folder, [row])
    with pytest.raises(WorkloadError, match=message):
        load_scenario(write(folder, SCENARIO + TASK_CSV))


def test_task_csv_missing_column_stops(folder):
    pd.DataFrame({"arrival_s": [1.0], "home_site": ["edge-A"]}).to_csv(folder / "tasks.csv", index=False)
    with pytest.raises(WorkloadError, match="missing column"):
        load_scenario(write(folder, SCENARIO + TASK_CSV))


# synthetic

def test_synthetic_is_seeded_and_follows_its_settings(folder):
    a = load_scenario(write(folder, SCENARIO + SYNTHETIC)).tasks
    b = load_scenario(write(folder, SCENARIO + SYNTHETIC)).tasks
    c = load_scenario(write(folder, SCENARIO + SYNTHETIC.replace("seed = 0", "seed = 1"))).tasks
    assert np.array_equal(a.work_s, b.work_s) and np.array_equal(a.slot, b.slot)
    assert len(a) != len(c) or not np.array_equal(a.work_s, c.work_s)
    assert set(a.home) == {0, 1}
    assert set(a.nbytes) <= {1000.0, 150528.0}
    assert np.allclose(a.budget_ms, a.work_s * 1000.0 + 40.0)
    assert a.slot.min() >= 0 and a.slot.max() < 180
    assert np.all(np.diff(a.slot) >= 0)
    # expected counts 0.5 x 10800 = 5400 and 0.2 x 10800 = 2160
    assert 5000 < (a.home == 0).sum() < 5800 and 1900 < (a.home == 1).sum() < 2400


def test_synthetic_fixed_work(folder):
    text = SYNTHETIC.replace("{ lognormal_mean = -1.0, lognormal_sigma = 1.0 }", "{ fixed = 2.5 }")
    t = load_scenario(write(folder, SCENARIO + text)).tasks
    assert np.all(t.work_s == 2.5)


@pytest.mark.parametrize("old, new, message", [
    ('"edge-B" = 0.2', '"cloud-A" = 0.2', "not edge sites"),
    ("{ lognormal_mean = -1.0, lognormal_sigma = 1.0 }", "{ mean = 1.0 }", "work_s"),
    ("bytes = [1000, 150528]", "bytes = []", "empty"),
    ("seed = 0", "seed = 0\nsize = 3", "unknown key"),
    ("allowance_ms = 40", "allowance_ms = -5", "at least 0"),
])
def test_synthetic_mistakes_stop(folder, old, new, message):
    with pytest.raises(WorkloadError, match=message):
        load_scenario(write(folder, SCENARIO + SYNTHETIC.replace(old, new)))


def test_unknown_workload_source_stops(folder):
    with pytest.raises(WorkloadError, match="source must be"):
        load_scenario(write(folder, SCENARIO + '\n[workload]\nsource = "google"\n'))


def test_synthetic_arrivals_can_stop_before_the_window_ends(folder):
    text = SCENARIO + SYNTHETIC + "arrival_window_s = 3600\n"
    t = load_scenario(write(folder, text)).tasks
    full = load_scenario(write(folder, SCENARIO + SYNTHETIC)).tasks
    assert t.arrival_s.max() < 3600 and full.arrival_s.max() > 3600
    assert abs(len(t) / (0.7 * 3600) - 1) < 0.1
    with pytest.raises(WorkloadError, match="longer than the scenario window"):
        load_scenario(write(folder, SCENARIO + SYNTHETIC + "arrival_window_s = 20000\n"))


# Azure Functions 2019

FUNCTIONS = [  # owner, app, function, trigger, average ms (None: no duration record)
    ("o1", "app1", "f1", "http", 1500.0),
    ("o1", "app1", "f2", "queue", 250.0),
    ("o2", "app2", "f3", "timer", 40000.0),
    ("o2", "app3", "f4", "http", 75.0),
    ("o3", "app4", "f5", "http", None),
]


def raw_trace(folder, days=(1, 2)):
    raw = folder / "raw"
    raw.mkdir(exist_ok=True)
    rng = np.random.default_rng(5)
    for day in days:
        counts = np.zeros((len(FUNCTIONS), 1440), dtype=int)
        for i in range(len(FUNCTIONS)):
            minutes = rng.choice(1440, 40, replace=False)
            counts[i, minutes] = rng.integers(1, 30, 40)
        inv = pd.DataFrame(counts, columns=[str(m) for m in range(1, 1441)])
        inv.insert(0, "Trigger", [f[3] for f in FUNCTIONS])
        inv.insert(0, "HashFunction", [f[2] for f in FUNCTIONS])
        inv.insert(0, "HashApp", [f[1] for f in FUNCTIONS])
        inv.insert(0, "HashOwner", [f[0] for f in FUNCTIONS])
        inv.to_csv(raw / f"invocations_per_function_md.anon.d{day:02d}.csv", index=False)
        dur = pd.DataFrame([f[:3] + (f[4] * day, 10) for f in FUNCTIONS if f[4] is not None],
                           columns=["HashOwner", "HashApp", "HashFunction", "Average", "Count"])
        dur.to_csv(raw / f"function_durations_percentiles.anon.d{day:02d}.csv", index=False)
    return raw


AZURE = """
[workload]
source = "azure-functions-2019"
dir = "prepared"
days = [1, 2]
fraction = 1.0
seed = 0
bytes = [1000, 6220800]
allowance_ms = 40
"""


def azure_folder(folder, slot_s=60):
    raw = raw_trace(folder)
    azure.prepare(raw, [1, 2], folder / "prepared")
    times = pd.date_range("2021-04-05", periods=48, freq="h", tz="UTC")
    pd.DataFrame({"UTC time": times.strftime("%Y-%m-%d %H:%M:%S"), "A": 100.0, "B": 500.0}
                 ).to_csv(folder / "ci.csv", index=False)
    text = SCENARIO.replace("hours = 3", "hours = 48").replace("slot_s = 60", f"slot_s = {slot_s}")
    return text


def test_prepare_writes_compact_files_and_a_summary(folder):
    raw = raw_trace(folder)
    summary = azure.prepare(raw, [1, 2], folder / "prepared")
    fn = pd.read_parquet(folder / "prepared" / "functions-d01.parquet")
    arr = pd.read_parquet(folder / "prepared" / "arrivals-d01.parquet")
    assert len(fn) == 4 and set(fn["app_hash"]) == {"app1", "app2", "app3"}
    assert arr["minute"].between(0, 1439).all() and (arr["count"] > 0).all()
    inv = pd.read_csv(raw / "invocations_per_function_md.anon.d01.csv")
    total = int(inv[[str(m) for m in range(1, 1441)]].to_numpy().sum())
    dropped = int(inv.iloc[4][[str(m) for m in range(1, 1441)]].sum())
    row = summary[summary["day"] == 1].iloc[0]
    assert row["invocations_total"] == total and row["invocations_dropped_no_duration"] == dropped
    assert row["invocations_kept"] == total - dropped == int(arr["count"].sum())


def test_azure_workload_keeps_every_invocation_at_full_fraction(folder):
    text = azure_folder(folder)
    t = load_scenario(write(folder, text + AZURE)).tasks
    kept = sum(int(pd.read_parquet(folder / "prepared" / f"arrivals-d{d:02d}.parquet")["count"].sum())
               for d in (1, 2))
    assert len(t) == kept
    # durations are the day's average, in seconds; day 2 averages are twice day 1's
    assert set(np.round(t.work_s[t.slot < 1440], 6)) == {1.5, 0.25, 40.0, 0.075}
    assert set(np.round(t.work_s[t.slot >= 1440], 6)) == {3.0, 0.5, 80.0, 0.15}
    assert np.allclose(t.budget_ms, t.work_s * 1000.0 + 40.0)
    assert set(t.home) <= {0, 1}


def test_azure_functions_of_one_app_share_a_home(folder):
    text = azure_folder(folder)
    t = load_scenario(write(folder, text + AZURE)).tasks
    app_of = {1.5: "app1", 0.25: "app1", 3.0: "app1", 0.5: "app1",
              40.0: "app2", 80.0: "app2", 0.075: "app3", 0.15: "app3"}
    apps = np.array([app_of[round(w, 6)] for w in t.work_s])
    for app in set(apps):
        assert len(set(t.home[apps == app])) == 1


def test_azure_arrivals_stay_in_their_minute_at_shorter_slots(folder):
    text = azure_folder(folder, slot_s=10)
    t10 = load_scenario(write(folder, text + AZURE)).tasks
    t60 = load_scenario(write(folder, text.replace("slot_s = 10", "slot_s = 60") + AZURE)).tasks
    assert len(t10) == len(t60)
    assert np.array_equal(np.sort(t10.slot // 6), np.sort(t60.slot))
    assert len(np.unique(t10.slot % 6)) == 6  # spread across the minute
    # the same tasks at every slot length
    for name in ("arrival_s", "work_s", "home", "nbytes", "budget_ms"):
        assert np.array_equal(getattr(t10, name), getattr(t60, name))


def test_azure_thinning_is_seeded(folder):
    text = azure_folder(folder)
    half = AZURE.replace("fraction = 1.0", "fraction = 0.5")
    a = load_scenario(write(folder, text + half)).tasks
    b = load_scenario(write(folder, text + half)).tasks
    full = load_scenario(write(folder, text + AZURE)).tasks
    assert np.array_equal(a.slot, b.slot) and np.array_equal(a.work_s, b.work_s)
    assert 0.4 < len(a) / len(full) < 0.6


@pytest.mark.parametrize("old, new, message", [
    ("days = [1, 2]", "days = [2, 3]", "prepared file not found"),
    ("days = [1, 2]", "days = [2, 1]", "first <= last"),
    ("fraction = 1.0", "fraction = 1.5", "at most 1"),
    ("fraction = 1.0", "fraction = 0", "greater than 0"),
])
def test_azure_mistakes_stop(folder, old, new, message):
    text = azure_folder(folder)
    with pytest.raises(WorkloadError, match=message):
        load_scenario(write(folder, text + AZURE.replace(old, new)))


def test_azure_days_must_fit_the_window(folder):
    text = azure_folder(folder).replace("hours = 48", "hours = 30")
    with pytest.raises(WorkloadError, match="need 48 hours"):
        load_scenario(write(folder, text + AZURE))


def selected_counts(folder, lo, hi, days=(1, 2)):
    total = 0
    for d in days:
        arr = pd.read_parquet(folder / "prepared" / f"arrivals-d{d:02d}.parquet")
        t = (d - days[0]) * 1440 + arr["minute"]
        total += int(arr["count"][(t >= lo) & (t <= hi)].sum())
    return total


def test_azure_minutes_select_and_shift_arrivals(folder):
    text = azure_folder(folder)
    t = load_scenario(write(folder, text + AZURE + "minutes = [1500, 1679]\n")).tasks
    assert len(t) == selected_counts(folder, 1500, 1679)
    assert t.arrival_s.min() >= 0 and t.arrival_s.max() < 180 * 60
    assert set(np.round(t.work_s, 6)) <= {3.0, 0.5, 80.0, 0.15}  # all from day 2


def test_azure_selected_minutes_need_only_their_own_hours(folder):
    text = azure_folder(folder).replace("hours = 48", "hours = 3")
    one_day = AZURE.replace("days = [1, 2]", "days = [1, 1]")
    t = load_scenario(write(folder, text + one_day + "minutes = [0, 179]\n")).tasks
    assert len(t) == selected_counts(folder, 0, 179, days=(1,))
    with pytest.raises(WorkloadError, match="need 4 hours"):
        load_scenario(write(folder, text + one_day + "minutes = [0, 239]\n"))


def test_azure_long_functions_are_dropped_and_reported(folder):
    text = azure_folder(folder)
    table = tomllib.loads(AZURE + "max_avg_duration_s = 30\n")["workload"]
    kept, summary = selection(table, folder)
    every, _ = selection(tomllib.loads(AZURE)["workload"], folder)
    long_rows = every["avg_duration_ms"] > 30000
    assert summary["functions_dropped_long"] == 2          # f3 on day 1 and on day 2
    assert summary["invocations_dropped_long"] == int(every["count"][long_rows].sum())
    assert summary["invocations_kept"] == int(kept["count"].sum()) == summary["invocations_total"] - summary["invocations_dropped_long"]
    assert np.isclose(summary["dropped_share"], summary["invocations_dropped_long"] / summary["invocations_total"])
    assert np.isclose(summary["core_seconds_kept"], (kept["count"] * kept["avg_duration_ms"]).sum() / 1000)
    t = load_scenario(write(folder, text + AZURE + "max_avg_duration_s = 30\n")).tasks
    assert len(t) == summary["invocations_kept"] and t.work_s.max() < 30


def test_azure_fraction_from_the_selection_meets_a_target(folder):
    text = azure_folder(folder)
    _, summary = selection(tomllib.loads(AZURE)["workload"], folder)
    target = 0.25 * summary["core_seconds_kept"]
    fraction = target / summary["core_seconds_kept"]
    t = load_scenario(write(folder, text + AZURE.replace("fraction = 1.0", f"fraction = {fraction}"))).tasks
    assert abs(t.work_s.sum() / target - 1) < 0.3


@pytest.mark.parametrize("extra, message", [
    ("minutes = [10, 5]", "first <= last"),
    ("minutes = [0, 2880]", "lie in \\[0, 2879\\]"),
    ("minutes = 5", "\\[first, last\\]"),
    ("max_avg_duration_s = 0", "greater than 0"),
    ("max_avg = 10", "unknown key"),
])
def test_azure_selection_mistakes_stop(folder, extra, message):
    text = azure_folder(folder)
    with pytest.raises(WorkloadError, match=message):
        load_scenario(write(folder, text + AZURE + extra + "\n"))


# local-peak fleets

def test_local_peak_sizes_the_edge_fleet(folder):
    # 70 tasks of 60 s at edge-A in slot 0 need 4200 core-s; a 32-core host gives 1920 per slot.
    tasks_file(folder, [(1.0, "edge-A", 60.0, 0.0, 1e6)] * 70 + [(100.0, "edge-A", 30.0, 0.0, 1e6)])
    text = SCENARIO.replace("hosts = 2", 'hosts = "local-peak"').replace("hosts = 1", 'hosts = "local-peak"')
    sc = load_scenario(write(folder, text + TASK_CSV))
    assert sc.sites[0].host.cores == 32
    assert sc.sites[0].hosts == 3   # ceil(4200 / 1920)
    assert sc.sites[1].hosts == 1   # no tasks: at least one host
    w = sc.world()
    choice = place(w, sc.tasks, POLICIES["local-only"])
    assert np.all(choice == 0)


def test_local_peak_mistakes_stop(folder):
    with pytest.raises(ConfigError, match="needs a \\[workload\\]"):
        load_scenario(write(folder, SCENARIO.replace("hosts = 2", 'hosts = "local-peak"')))
    with pytest.raises(ConfigError, match="edge sites only"):
        load_scenario(write(folder, SCENARIO.replace('hosts = "on-demand"', 'hosts = "local-peak"')))


# command line

def test_cli_check_and_prepare(folder, capsys):
    raw = raw_trace(folder, days=(1,))
    assert cli.main(["prepare-azure", "--trace-dir", str(raw), "--days", "1",
                     "--out-dir", str(folder / "out")]) == 0
    assert (folder / "out" / "functions-d01.parquet").is_file()
    assert cli.main(["check", str(folder / "scenario.toml")]) == 0
    assert "3 sites (2 edge)" in capsys.readouterr().out
    assert cli.main(["prepare-azure", "--trace-dir", str(raw), "--days", "20"]) == 1
    assert "days 1 to 14" in capsys.readouterr().err
