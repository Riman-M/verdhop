"""The two published policies of example E3, checked on cases worked out by hand."""

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "e3-published-policies"))

import carbonedge as ce_mod  # noqa: E402
import greenwhisk as gw_mod  # noqa: E402
from verdhop.engine import Site, Tasks, World, place  # noqa: E402
from verdhop.policies import carbon_greedy  # noqa: E402
from verdhop.power import HostType  # noqa: E402

# Two cores, 100 W idle, 200 W at full load: one busy core adds 50 W.
LINEAR2 = HostType("linear2", cores=2, ssj_ops_100=2.0,
                   load=np.array([0.0, 1.0]), watts=np.array([100.0, 200.0]))


def two_sites(ci):
    sites = [Site(n, "edge", r, LINEAR2, pue=1.0, speed=1.0, hosts=2) for r, n in enumerate(("a", "b"))]
    return World(sites=sites, rtt_ms=np.zeros((2, 2)), ci=np.array(ci, dtype=float).reshape(2, -1),
                 net_j_per_byte=0.0, horizon_slots=60, slot_s=60.0)


def one_task(work=30.0, slot=0):
    return Tasks(np.array([slot]), np.array([0]), np.array([work]), np.array([0.0]), np.array([1e9]))


def test_carbonedge_objective_by_hand():
    # Site a has one core busy in slot 0, so a host is on; site b is empty.
    w = two_sites([[400.0], [360.0]])
    w.used[0, 0] = 60.0
    t = one_task()
    ce = ce_mod.CarbonEdge()
    # a: 30 s x 50 W = 1500 J, no host switched on: 1500 J x 400 g/kWh = 0.1667 g
    assert ce.objective(w, t, 0, 0) == pytest.approx(1500 * 400 / 3.6e6)
    # b: 1500 J plus one host for one slot, 100 W x 60 s = 6000 J, at 360 g/kWh = 0.75 g
    assert ce.objective(w, t, 0, 1) == pytest.approx(7500 * 360 / 3.6e6)
    assert ce(w, t, 0, np.array([True, True])) == 0
    # carbon-greedy sees only the 1500 J and picks the lower intensity
    assert carbon_greedy(w, t, 0, np.array([True, True])) == 1


def test_carbonedge_counts_switch_on_slot_by_slot():
    # A 90 s task covers slots 0 and 1. A host is on at site a in slot 0 only.
    w = two_sites([[300.0], [300.0]])
    w.used[0, 0] = 60.0
    t = one_task(work=90.0)
    ce = ce_mod.CarbonEdge()
    assert ce.objective(w, t, 0, 0) == pytest.approx((90 * 50 + 1 * 6000) * 300 / 3.6e6)
    assert ce.objective(w, t, 0, 1) == pytest.approx((90 * 50 + 2 * 6000) * 300 / 3.6e6)


def test_carbonedge_uses_the_time_weighted_mean_intensity():
    # 1800 s slots: a 2700 s task from slot 1 spends 1800 s in hour 0 and 900 s in hour 1.
    sites = [Site("a", "edge", 0, LINEAR2, pue=1.0, speed=1.0, hosts=2)]
    w = World(sites=sites, rtt_ms=np.zeros((1, 1)), ci=np.array([[100.0, 300.0]]),
              net_j_per_byte=0.0, horizon_slots=4, slot_s=1800.0)
    t = one_task(work=2700.0, slot=1)
    mean_ci = (1800 * 100 + 900 * 300) / 2700
    expected = (2700 * 50 + 2 * 100 * 1800) * mean_ci / 3.6e6
    assert ce_mod.CarbonEdge().objective(w, t, 0, 0) == pytest.approx(expected)


def test_ring_distance():
    assert gw_mod.ring_distance(0.10, 0.05) == pytest.approx(-math.log(0.95))
    assert gw_mod.ring_distance(0.05, 0.10) == pytest.approx(-math.log(0.05))
    assert 0.0 <= gw_mod.ring_point("edge-DE") < 1.0
    assert gw_mod.ring_point("edge-DE") == gw_mod.ring_point("edge-DE")


def three_sites(ci):
    sites = [Site(n, "edge", r, LINEAR2, pue=1.0, speed=1.0, hosts=1)
             for r, n in enumerate(("s0", "s1", "s2"))]
    return World(sites=sites, rtt_ms=np.zeros((3, 3)), ci=np.array(ci, dtype=float).reshape(3, 1),
                 net_j_per_byte=0.0, horizon_slots=60, slot_s=60.0)


@pytest.fixture
def fixed_points(monkeypatch):
    points = {"s0": 0.10, "s1": 0.50, "s2": 0.90, "task-0": 0.05}
    monkeypatch.setattr(gw_mod, "ring_point", lambda text: points[text])


def test_greenwhisk_text_and_pseudocode_by_hand(fixed_points):
    # distances: -ln 0.95 = 0.051, -ln 0.55 = 0.598, -ln 0.15 = 1.897; shares 0.6, 0.2, 0.2
    # text: 0.031, 0.120, 0.379 -> s0 first; pseudocode: -0.086, -2.99, -9.49 -> s2 first
    w = three_sites([600.0, 200.0, 200.0])
    t = one_task()
    all_ok = np.array([True, True, True])
    assert gw_mod.GreenWhisk("text")(w, t, 0, all_ok) == 0
    assert gw_mod.GreenWhisk("pseudocode")(w, t, 0, all_ok) == 2
    assert gw_mod.GreenWhisk("pseudocode")(w, t, 0, np.array([True, True, False])) == 1


def test_published_policies_place_only_feasible_sites():
    w = two_sites([[400.0], [360.0]])
    n = 6
    t = Tasks(np.zeros(n, dtype=int), np.zeros(n, dtype=int), np.full(n, 60.0), np.zeros(n), np.full(n, 1e9))
    for policy in (ce_mod.CarbonEdge(), gw_mod.GreenWhisk("text"), gw_mod.GreenWhisk("pseudocode")):
        world = two_sites([[400.0], [360.0]])
        choice = place(world, t, policy)
        assert np.all(world.used <= 2 * 2 * 60.0 + 1e-9)
        assert int(np.sum(choice < 0)) == 0  # 8 cores in all, 6 tasks


def test_greenwhisk_mistakes_stop():
    with pytest.raises(ValueError, match="weight"):
        gw_mod.GreenWhisk("other")
