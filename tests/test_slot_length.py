"""The slot length is a parameter: checks at 1, 10 and 60 second slots."""

import numpy as np
import pytest

from verdhop.engine import Site, Tasks, World, account, place
from verdhop.exact import estimate_matrix, place_full
from verdhop.fast import place_fast
from verdhop.policies import POLICIES, DriftPlusPenalty
from verdhop.power import HostType

LINEAR = HostType("linear", cores=2, ssj_ops_100=2.0,
                  load=np.array([0.0, 1.0]), watts=np.array([100.0, 200.0]))
EDGE = HostType("edge", cores=4, ssj_ops_100=4.0,
                load=np.array([0.0, 0.5, 1.0]), watts=np.array([100.0, 160.0, 200.0]))
CLOUD = HostType("cloud", cores=8, ssj_ops_100=9.6,
                 load=np.array([0.0, 0.5, 1.0]), watts=np.array([120.0, 230.0, 300.0]))


def one_site_world(slot_s, horizon, hours=1, pue=1.0, ci=360.0):
    site = Site("a", "edge", 0, LINEAR, pue=pue, speed=1.0, hosts=1)
    return World(sites=[site], rtt_ms=np.zeros((1, 1)), ci=np.full((1, hours), ci),
                 net_j_per_byte=0.0, horizon_slots=horizon, slot_s=slot_s)


def one_task(work_s, slot=0):
    return Tasks(np.array([slot]), np.array([0]), np.array([work_s]),
                 np.zeros(1), np.array([1e9]))


@pytest.mark.parametrize("bad", [0.0, -1.0, 7.0, 7200.0, float("nan")])
def test_slot_length_must_be_positive_and_divide_an_hour(bad):
    with pytest.raises(ValueError):
        one_site_world(bad, horizon=10)


@pytest.mark.parametrize("slot_s, per_hour", [(1.0, 3600), (10.0, 360), (60.0, 60), (3600.0, 1)])
def test_slots_per_hour(slot_s, per_hour):
    assert one_site_world(slot_s, horizon=10).slots_per_hour == per_hour


def test_hour_of_a_slot_follows_the_slot_length():
    site = Site("a", "edge", 0, LINEAR, pue=1.0, speed=1.0, hosts=1)
    w = World(sites=[site], rtt_ms=np.zeros((1, 1)), ci=np.array([[100.0, 300.0]]),
              net_j_per_byte=0.0, horizon_slots=720, slot_s=10.0)
    assert w.hour_of(359) == 0
    assert w.hour_of(360) == 1
    assert w.ci_at(0, 359) == 100.0
    assert w.ci_at(0, 360) == 300.0


def test_parts_and_capacity_scale_with_the_slot_length():
    w = one_site_world(10.0, horizon=10)
    assert list(w.parts(0, 25.0)) == [10.0, 10.0, 5.0]
    assert w.capacity(0) == 20.0  # one host, two cores, 10 s


@pytest.mark.parametrize("slot_s", [1.0, 10.0, 60.0])
def test_dynamic_energy_of_one_task_does_not_depend_on_the_slot_length(slot_s):
    # Linear curve: 100 W idle, 200 W at full load, two cores, so 50 W per busy core.
    # A 150 s task therefore uses 150 x 50 = 7500 J above idle at any slot length.
    w = one_site_world(slot_s, horizon=int(3600 / slot_s), pue=1.5)
    t = one_task(150.0)
    r = account(w, t, place(w, t, POLICIES["local-only"]))
    assert r["carbon_dynamic_g"] == pytest.approx(7500 * 1.5 * 360 / 3.6e6)


@pytest.mark.parametrize("slot_s, idle_j", [(1.0, 500.0), (10.0, 1000.0), (60.0, 6000.0)])
def test_idle_energy_is_charged_for_whole_slots(slot_s, idle_j):
    # A 5 s task keeps one 100 W host on for every slot it touches.
    w = one_site_world(slot_s, horizon=int(3600 / slot_s))
    t = one_task(5.0)
    r = account(w, t, place(w, t, POLICIES["local-only"]))
    assert r["sites"][0]["idle_it_j"] == pytest.approx(idle_j)


def instance(seed, slot_s, n=1500):
    rng = np.random.default_rng(seed)
    sites = [Site(f"e{i}", "edge", i, EDGE, pue=1.56, speed=1.0, hosts=int(rng.integers(1, 3)))
             for i in range(3)]
    sites += [Site("c0", "cloud", 3, CLOUD, pue=1.15, speed=1.2, hosts=None)]
    m = len(sites)
    d = rng.uniform(8, 70, size=(m, m))
    rtt = (d + d.T) / 2
    np.fill_diagonal(rtt, 0.0)
    horizon = 400
    hours = int(np.ceil(horizon * slot_s / 3600)) + 1
    ci = rng.uniform(40, 800, size=(4, hours))
    slot = np.sort(rng.integers(0, max(int(300 / slot_s), 20), n))  # denser at longer slots
    work = rng.lognormal(mean=0.5, sigma=1.2, size=n).clip(0.001, 50 * slot_s)
    tasks = Tasks(slot, rng.integers(0, 3, n), work,
                  rng.choice([1e3, 150528.0, 6220800.0], n),
                  work * 1000 + rng.choice([0.0, 20.0, 40.0, 80.0], n))
    world = lambda: World(sites=sites, rtt_ms=rtt, ci=ci, net_j_per_byte=2.4e-7,
                          horizon_slots=horizon, slot_s=slot_s)
    return world, tasks


@pytest.mark.parametrize("slot_s", [1.0, 10.0])
@pytest.mark.parametrize("policy", list(POLICIES))
def test_kernel_matches_reference_at_other_slot_lengths(slot_s, policy):
    world, t = instance(0, slot_s)
    w_ref, w_fast = world(), world()
    ref = place(w_ref, t, POLICIES[policy])
    fast = place_fast(w_fast, t, policy)
    assert np.array_equal(ref, fast)
    assert np.allclose(w_ref.used, w_fast.used)


@pytest.mark.parametrize("slot_s", [1.0, 10.0])
def test_kernel_matches_reference_drift_plus_penalty_at_other_slot_lengths(slot_s):
    world, t = instance(1, slot_s)
    w_ref, w_fast = world(), world()
    ref = place(w_ref, t, DriftPlusPenalty(v=50.0, target_utilisation=0.6))
    fast = place_fast(w_fast, t, "drift-plus-penalty", v=50.0, target=0.6)
    assert np.array_equal(ref, fast)


def test_exact_solver_respects_capacity_and_bounds_every_policy_at_10_s_slots():
    world, t = instance(2, 10.0, n=60)
    w = world()
    _, status, _, info = place_full(w, t)
    assert status == "optimal"
    for s in range(len(w.sites)):
        assert np.all(w.used[s] <= w.capacity(s) + 1e-6)
    est = estimate_matrix(world(), t)
    for name, policy in POLICIES.items():
        choice = place(world(), t, policy)
        rej = int((choice < 0).sum())
        assert rej >= info["rejection_lower_bound"], name
        if rej == info["rejected"]:
            carbon = est[np.nonzero(choice >= 0)[0], choice[choice >= 0]].sum()
            assert carbon >= info["carbon_lower_bound_g"] * (1 - 1e-6), name
