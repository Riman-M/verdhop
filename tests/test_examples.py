"""Example E1 against its hand calculation (examples/e1-hand-checked/README.md)."""

from pathlib import Path

import numpy as np
import pytest

from verdhop.config import load_scenario
from verdhop.engine import account
from verdhop.policies import run

E1 = Path(__file__).resolve().parents[1] / "examples" / "e1-hand-checked" / "scenario.toml"

J = 3.6e6                      # joules per kWh
MW = (420 - 230) / 32          # watts added by one busy core of the linear edge host
JPB = 0.03 / 1e6 * 8           # joules per byte, 0.03 W per Mbps
DE0, DE1, SE0, SE1 = 389.93, 408.68, 35.47, 35.63
PE, PC = 1.56, 1.172


def test_e1_placements_and_carbon_match_the_hand_calculation():
    sc = load_scenario(E1)
    world = sc.world()
    choice = run(world, sc.tasks, "carbon-greedy")
    # tasks in arrival order: A, B, D, E, C; sites: edge-DE 0, edge-SE 1, cloud-SE 2
    assert choice.tolist() == [0, 2, 1, 1, 2]
    r = account(world, sc.tasks, choice)
    dynamic = (120 * MW * PE * DE0 + 65 * MW * PE * SE0 + (120 * MW * SE0 + 30 * MW * SE1) * PC) / J
    idle = (2 * 230 * 60 * PE * DE0 + 2 * 230 * 60 * PE * SE0
            + (2 * 230 * 60 * SE0 + 230 * 60 * SE1) * PC) / J
    transmission = (150528 * JPB * DE0 + 1000 * JPB * SE0 + 6220800 * JPB * DE0) / J
    edge_always_on = (60 * 230 * 60 * (DE0 + DE1) + 60 * 230 * 60 * (SE0 + SE1)) * PE / J
    cloud_idle = (2 * 230 * 60 * SE0 + 230 * 60 * SE1) * PC / J
    assert r["carbon_transmission_g"] == pytest.approx(transmission, rel=1e-12)
    assert r["carbon_dynamic_g"] == pytest.approx(dynamic + transmission, rel=1e-12)
    assert r["carbon_attributed_g"] == pytest.approx(dynamic + idle + transmission, rel=1e-12)
    assert r["carbon_attributed_edge_always_on_g"] == pytest.approx(
        dynamic + edge_always_on + cloud_idle + transmission, rel=1e-12)
    np.testing.assert_allclose(world.used[2, [0, 59, 60]], [60.0, 60.0, 30.0])
