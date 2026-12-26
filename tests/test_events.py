"""The event-level reference model: hand-checked cases and agreement with the slotted engine."""

import numpy as np
import pytest

from conftest import SCENARIO, write
from verdhop.config import load_scenario
from verdhop.engine import Site, Tasks, World, account, place
from verdhop.events import EventWorld, account_events, place_events
from verdhop.policies import POLICIES, DriftPlusPenalty
from verdhop.power import HostType

LINEAR2 = HostType("linear2", cores=2, ssj_ops_100=2.0,
                   load=np.array([0.0, 1.0]), watts=np.array([100.0, 200.0]))


def one_site(hosts=1, ci=None, window_s=3600.0, host=LINEAR2):
    site = Site("a", "edge", 0, host, pue=1.0, speed=1.0, hosts=hosts)
    ci = np.array([[360.0]]) if ci is None else np.asarray(ci, dtype=float)
    return EventWorld(sites=[site], rtt_ms=np.zeros((1, 1)), ci=ci,
                      net_j_per_byte=0.0, window_s=window_s)


def tasks_at(arrivals, work, slot_s=60.0):
    arrivals = np.asarray(arrivals, dtype=float)
    n = len(arrivals)
    return Tasks(np.floor(arrivals / slot_s).astype(int), np.zeros(n, dtype=int),
                 np.asarray(work, dtype=float), np.zeros(n), np.full(n, 1e9), arrival_s=arrivals)


def test_overlapping_tasks_by_hand():
    # A runs [0, 10), B runs [5, 15) on one host with two cores, 100 W idle, 200 W full.
    # Busy cores 1, 2, 1 for 5 s each: dynamic 50*5 + 100*5 + 50*5 = 1000 J; idle 100*15 = 1500 J.
    w = one_site()
    t = tasks_at([0.0, 5.0], [10.0, 10.0])
    choice = place_events(w, t, POLICIES["local-only"])
    r = account_events(w, t, choice)
    assert list(choice) == [0, 0]
    assert r["sites"][0]["dynamic_it_j"] == pytest.approx(1000.0)
    assert r["sites"][0]["idle_it_j"] == pytest.approx(1500.0)
    assert r["carbon_dynamic_g"] == pytest.approx(1000.0 * 360 / 3.6e6)


def test_a_third_task_finds_no_free_core():
    # Two cores; tasks at 0, 1 and 2 s of 10 s each: the third has no core at 2 s.
    w = one_site()
    t = tasks_at([0.0, 1.0, 2.0], [10.0, 10.0, 10.0])
    assert list(place_events(w, t, POLICIES["local-only"])) == [0, 0, -1]
    # The slotted engine with 60 s slots has 120 core-seconds per slot and takes all three.
    site = w.sites[0]
    ws = World(sites=[site], rtt_ms=np.zeros((1, 1)), ci=np.array([[360.0]]),
               net_j_per_byte=0.0, horizon_slots=60, slot_s=60.0)
    assert list(place(ws, t, POLICIES["local-only"])) == [0, 0, 0]


def test_a_core_is_free_at_the_instant_its_task_ends():
    w = one_site()
    t = tasks_at([0.0, 0.0, 10.0], [10.0, 10.0, 5.0])
    assert list(place_events(w, t, POLICIES["local-only"])) == [0, 0, 0]


def test_hosts_switch_on_as_cores_fill():
    # Two hosts of two cores; three busy cores for 10 s: two hosts on at 75 % load.
    w = one_site(hosts=2)
    t = tasks_at([0.0, 0.0, 0.0], [10.0, 10.0, 10.0])
    r = account_events(w, t, place_events(w, t, POLICIES["local-only"]))
    assert r["sites"][0]["dynamic_it_j"] == pytest.approx(2 * 75.0 * 10)
    assert r["sites"][0]["idle_it_j"] == pytest.approx(2 * 100.0 * 10)


def test_energy_follows_the_carbon_hour():
    # A task of 20 s from 3590 s: 10 s at 100 g/kWh, 10 s at 500 g/kWh, 50 W above idle.
    w = one_site(ci=[[100.0, 500.0]], window_s=7200.0)
    t = tasks_at([3590.0], [20.0])
    r = account_events(w, t, place_events(w, t, POLICIES["local-only"]))
    assert r["carbon_dynamic_g"] == pytest.approx((500 * 100 + 500 * 500) / 3.6e6)


def test_always_on_basis_counts_the_whole_fleet_for_the_window():
    w = one_site(hosts=3)
    t = tasks_at([0.0], [10.0])
    r = account_events(w, t, place_events(w, t, POLICIES["local-only"]))
    always_on = r["carbon_attributed_edge_always_on_g"] - r["carbon_dynamic_g"]
    assert always_on == pytest.approx(3 * 100.0 * 3600 * 360 / 3.6e6)


@pytest.mark.parametrize("make, message", [
    (lambda: Tasks(np.array([0]), np.array([0]), np.array([1.0]), np.zeros(1), np.array([1e9])),
     "exact arrival times"),
    (lambda: tasks_at([10.0, 5.0], [1.0, 1.0], slot_s=60.0), "order of arrival"),
    (lambda: tasks_at([3599.0], [5.0]), "past the window"),
])
def test_mistakes_stop(make, message):
    with pytest.raises(ValueError, match=message):
        place_events(one_site(), make(), POLICIES["local-only"])


def test_drift_plus_penalty_is_refused():
    with pytest.raises(ValueError, match="no event-level form"):
        place_events(one_site(), tasks_at([0.0], [1.0]), DriftPlusPenalty(v=1.0, target_utilisation=0.5))


# Agreement with the slotted engine (design note, Section 10.2). When each task ends
# before the next one arrives at any site, no task crosses an hour, and load stays on
# the first segment of the power curve, both models must give the same placements and
# the same dynamic energy at every slot length. Idle energy is not compared: the slotted
# model charges an active host's idle power for the whole slot by construction.

SYNTHETIC = """
[workload]
source = "synthetic"
seed = {seed}
rate_per_s = {{ "edge-A" = 0.004, "edge-B" = 0.004 }}
work_s = {{ lognormal_mean = 1.0, lognormal_sigma = 0.8 }}
bytes = [1000, 150528, 6220800]
allowance_ms = 1000
"""


def sparse(tasks):
    """Keep tasks that end before the next arrival anywhere and stay within their hour."""
    keep, free_at = [], -1.0
    for k in range(len(tasks)):
        a, w = tasks.arrival_s[k], tasks.work_s[k]
        end = a + w / 0.5   # slowest possible core speed in the fixture's host types is above 0.5
        if a >= free_at and a // 3600 == end // 3600:
            keep.append(k)
            free_at = end
    keep = np.array(keep)
    return Tasks(tasks.slot[keep], tasks.home[keep], tasks.work_s[keep], tasks.nbytes[keep],
                 tasks.budget_ms[keep], arrival_s=tasks.arrival_s[keep])


@pytest.mark.parametrize("slot_s", [1, 10, 60])
@pytest.mark.parametrize("policy", list(POLICIES))
def test_agreement_with_the_slotted_engine(folder, slot_s, policy):
    text = SCENARIO.replace("slot_s = 60", f"slot_s = {slot_s}") + SYNTHETIC.format(seed=slot_s)
    sc = load_scenario(write(folder, text))
    t = sparse(sc.tasks)
    t.slot = np.floor(t.arrival_s / slot_s).astype(int)
    assert len(t) > 20
    slow = min(s.speed for s in sc.sites)
    assert slow > 0.5
    ws, we = sc.world(), sc.event_world()
    c_slot = place(ws, t, POLICIES[policy])
    c_event = place_events(we, t, POLICIES[policy])
    assert np.array_equal(c_slot, c_event)
    rs, re = account(ws, t, c_slot), account_events(we, t, c_event)
    assert rs["placed"] == re["placed"] > 0
    assert re["carbon_dynamic_g"] == pytest.approx(rs["carbon_dynamic_g"], rel=1e-9)
    assert re["carbon_transmission_g"] == pytest.approx(rs["carbon_transmission_g"], rel=1e-9)
    for a, b in zip(rs["sites"], re["sites"]):
        assert b["dynamic_it_j"] == pytest.approx(a["dynamic_it_j"], rel=1e-9, abs=1e-9)
        assert b["transmission_from_j"] == pytest.approx(a["transmission_from_j"], rel=1e-9, abs=1e-12)


def test_transmission_energy_is_charged_to_the_home_site():
    # One task moves from site a to site b with 1e6 bytes at 2e-7 J per byte: 0.2 J from a, none from b.
    sites = [Site(n, "edge", 0, LINEAR2, pue=1.0, speed=1.0, hosts=1) for n in ("a", "b")]
    w = EventWorld(sites=sites, rtt_ms=np.zeros((2, 2)), ci=np.array([[360.0]]),
                   net_j_per_byte=2e-7, window_s=3600.0)
    t = Tasks(np.zeros(1, dtype=int), np.zeros(1, dtype=int), np.array([5.0]), np.array([1e6]),
              np.array([1e9]), arrival_s=np.array([0.0]))
    choice = place_events(w, t, lambda world, tasks, k, ok: 1)
    r = account_events(w, t, choice)
    assert [row["transmission_from_j"] for row in r["sites"]] == pytest.approx([0.2, 0.0])
