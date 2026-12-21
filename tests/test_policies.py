"""One entry point for every policy, on either engine."""

import numpy as np
import pytest

from test_slot_length import instance
from verdhop import fast
from verdhop.policies import BUILT_IN, PARAMETERS, make_policy, run

PARAMS = {"drift-plus-penalty": {"v": 50.0, "target": 0.6}}


def test_every_built_in_policy_has_a_compiled_version():
    assert set(fast.CODES) == set(BUILT_IN)
    assert set(PARAMETERS) == set(BUILT_IN)


@pytest.mark.parametrize("name", BUILT_IN)
def test_both_engines_agree_through_run(name):
    world, t = instance(3, 10.0)
    w_ref, w_fast = world(), world()
    ref = run(w_ref, t, name, engine="reference", **PARAMS.get(name, {}))
    comp = run(w_fast, t, name, **PARAMS.get(name, {}))
    assert (ref >= 0).any()
    assert np.array_equal(ref, comp)
    assert np.allclose(w_ref.used, w_fast.used)


def test_the_instance_binds_capacity():
    world, t = instance(3, 10.0)
    assert (run(world(), t, "local-only") < 0).any()


def test_drift_plus_penalty_starts_fresh_on_every_run():
    world, t = instance(4, 10.0)
    first = run(world(), t, "drift-plus-penalty", engine="reference", v=50.0, target=0.6)
    second = run(world(), t, "drift-plus-penalty", engine="reference", v=50.0, target=0.6)
    assert np.array_equal(first, second)
    assert make_policy("drift-plus-penalty", v=1.0, target=0.5) is not \
        make_policy("drift-plus-penalty", v=1.0, target=0.5)


def test_a_user_policy_runs_on_the_reference_engine():
    def farthest_feasible(world, tasks, k, ok):
        idx = np.nonzero(ok)[0]
        return int(idx[np.argmax(world.rtt_ms[tasks.home[k], idx])])

    world, t = instance(5, 10.0)
    w = world()
    choice = run(w, t, farthest_feasible, engine="reference")
    placed = choice >= 0
    assert placed.any()
    budget_ok = w.rtt_ms[t.home[placed], choice[placed]] <= t.budget_ms[placed]
    assert budget_ok.all()


def test_a_user_policy_that_breaks_the_rules_stops():
    def always_site_zero(world, tasks, k, ok):
        return 0

    world, t = instance(6, 10.0)
    with pytest.raises(RuntimeError, match="infeasible site"):
        run(world(), t, always_site_zero, engine="reference")


@pytest.mark.parametrize("call, message", [
    (lambda w, t: run(w, t, "random"), "unknown policy"),
    (lambda w, t: run(w, t, "random", engine="reference"), "unknown policy"),
    (lambda w, t: run(w, t, "carbon-greedy", engine="gpu"), "engine must be"),
    (lambda w, t: run(w, t, "drift-plus-penalty"), "missing parameter"),
    (lambda w, t: run(w, t, "drift-plus-penalty", v=1.0), "missing parameter"),
    (lambda w, t: run(w, t, "carbon-greedy", v=1.0), "unknown parameter"),
    (lambda w, t: run(w, t, "drift-plus-penalty", engine="reference", v=0.0, target=0.5), "positive"),
    (lambda w, t: run(w, t, lambda *a: -1), "reference engine"),
    (lambda w, t: run(w, t, lambda *a: -1, engine="reference", v=1.0), "user policy itself"),
])
def test_mistakes_stop(call, message):
    world, t = instance(7, 10.0, n=50)
    with pytest.raises(ValueError, match=message):
        call(world(), t)
