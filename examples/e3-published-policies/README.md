# Example E3: published policies as user policies

Two carbon-aware placement policies from the literature, rebuilt in verdhop from their papers and written only against verdhop's policy interface, as any user would write a policy:

- `carbonedge.py`: CarbonEdge (Wu et al., HPDC 2025, doi 10.1145/3731545.3731576), the integer programme of its Section 4.2 for a batch of one task
- `greenwhisk.py`: the carbon-aware load balancer of GreenWhisk in grid-connected mode (Serenari et al., IC2E 2024, doi 10.1109/IC2E61754.2024.00012), in two versions of its carbon weight, one following the text and one following the pseudocode

The changes made to fit verdhop's model, and the reasons for them, are in `studies/published-policies/PLAN.md`.

## Run it

```
python examples/e3-published-policies/run_example.py
```

The script places the 136 tasks of `scenario.toml` (ten-second tasks at load 0.3 on the ten European sites, seed 2027) with carbon-greedy, CarbonEdge and both versions of GreenWhisk, solves the same instance exactly, and prints for each policy its rejected tasks, its carbon estimate, the excess over the solver's placement and whether it respects the solver's lower bounds. It needs the CarbonCast files in `data/carboncast/` and runs in a few seconds.

## Writing a policy

A policy is any callable

```
def my_policy(world, tasks, k, ok):
    ...
    return site_index        # or -1 to reject task k
```

called once per task in arrival order. `ok` marks the sites that meet task k's latency budget and have capacity left, and the policy must return one of them. Through `world` it can read the sites, round-trip times, carbon intensity (`world.ci_at(site, slot)`), the core-seconds already placed in every slot (`world.used`) and verdhop's carbon estimate (`world.carbon_estimate(tasks, k)`). A policy that keeps state, such as GreenWhisk's hash points, is written as a class; use a new instance for each run. Run it with

```
from verdhop.policies import run
choice = run(world, tasks, my_policy, engine="reference")
```

and score it against the exact solver with `verdhop.exact.place_full`, as `run_example.py` does.

## The full study

`studies/published-policies/run_published.py` runs the three versions on the 300 instances of the bound check and scores them against the solver results in `results/verification/bound-check.csv`.
