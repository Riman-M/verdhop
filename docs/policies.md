# Policies and the exact solver

A placement policy chooses, for one task at a time, the site that runs it or rejects it. Verdhop has five built-in policies, runs policies written in Python, and has an exact solver that gives lower bounds against which any policy can be checked.

## The policy interface

A policy is a callable

```
policy(world, tasks, k, ok) -> site index, or -1 to reject
```

It is called once for each task k, in arrival order. `ok` is a Boolean array over the sites: True where the task meets its latency budget and the site has capacity left. The policy must return a site with `ok` True, or -1. A task with no `ok` site is rejected before the policy is called. A policy that returns a site with `ok` False stops the run with an error.

## Built-in policies

| Name | Chooses |
|---|---|
| `local-only` | the home site if it is `ok`; otherwise rejects |
| `cloud-only` | among `ok` cloud sites, the one with the shortest round trip from the home site; rejects if there is none |
| `latency-greedy` | the `ok` site with the shortest round trip from the home site |
| `carbon-greedy` | the `ok` site with the least carbon estimate (see [model.md](model.md)) |
| `drift-plus-penalty` | the `ok` site with the least `V x estimate + Z x load`, explained below |

Ties go to the site listed first in the scenario file.

`drift-plus-penalty` follows the drift-plus-penalty method of Neely (2010), applied task by task. Each bounded site keeps a virtual queue Z that grows when the site's utilisation in a finished slot is above a target and shrinks otherwise:

```
Z(t + 1) = max(Z(t) + u(t) - target, 0)
```

A task goes to the `ok` site with the least `V x estimate + Z x (execution time / capacity per slot)`; the second term is 0 at a site sized on demand. A larger V weights carbon more; a smaller V keeps utilisation nearer the target. It takes two parameters, `v` (positive) and `target` (above 0 and at most 1), and runs on the slotted model only.

## Running a policy

From the command line, see [command-line.md](command-line.md). In Python, `verdhop.policies.run` places the tasks of a slotted world and returns the site of each task, -1 where rejected:

```python
from verdhop.config import load_scenario
from verdhop.engine import account
from verdhop.policies import run

sc = load_scenario("examples/e1-hand-checked/scenario.toml")
world = sc.world()
choice = run(world, sc.tasks, "carbon-greedy")
result = account(world, sc.tasks, choice)
print(result["placed"], result["carbon_attributed_g"])
```

`sc.world()` returns a new world with an empty ledger each time it is called; use one world per run. Drift-plus-penalty takes its parameters as keywords: `run(world, sc.tasks, "drift-plus-penalty", v=50.0, target=0.6)`.

`run` has two engines for the slotted model:

- `engine="compiled"` (the default) runs the built-in policies in a kernel compiled with Numba (`verdhop.fast`).
- `engine="reference"` runs any policy in plain Python (`verdhop.engine.place`).

Both engines give the same placements for the built-in policies. `tests/test_fast.py` checks this on small cases, and `studies/verification/` checks it on 900 pairs of runs.

For the event-level model, build an event world and pass a policy object:

```python
from verdhop.config import load_scenario
from verdhop.events import account_events, place_events
from verdhop.policies import make_policy

sc = load_scenario("examples/e1-hand-checked/scenario.toml")
world = sc.event_world()
choice = place_events(world, sc.tasks, make_policy("carbon-greedy"))
result = account_events(world, sc.tasks, choice)
print(result["placed"], result["carbon_attributed_g"])
```

## Writing a policy

Any function with the interface above is a policy. It runs on the reference engine:

```python
import numpy as np

from verdhop.config import load_scenario
from verdhop.engine import account
from verdhop.policies import run


def greenest_region(world, tasks, k, ok):
    """The ok site whose region has the lowest carbon intensity in the task's slot."""
    t = tasks.slot[k]
    sites = np.nonzero(ok)[0]
    return int(min(sites, key=lambda s: world.ci_at(s, t)))


sc = load_scenario("examples/e1-hand-checked/scenario.toml")
world = sc.world()
choice = run(world, sc.tasks, greenest_region, engine="reference")
result = account(world, sc.tasks, choice)
print(result["placed"], result["carbon_attributed_g"])
```

A policy can read the following.

From `tasks`: the arrays `slot`, `home`, `work_s`, `nbytes`, `budget_ms` and `arrival_s`, indexed by task.

From a slotted `world` (`verdhop.engine.World`):

| Name | Gives |
|---|---|
| `sites` | the sites; each has `name`, `role`, `region`, `pue`, `speed`, `hosts`, `installed_cores` and `host` |
| `sites[s].host` | the host type: `name`, `cores`, `idle_watts`, `power(u)` and `marginal_watts_per_core()` |
| `rtt_ms[h, s]` | round-trip time from site h to site s, ms |
| `slot_s`, `horizon_slots` | slot length in seconds and number of slots |
| `used[s, t]` | core-seconds already placed at site s in slot t |
| `capacity(s)` | core-seconds per slot at site s (infinite if sized on demand) |
| `ci_at(s, t)` | carbon intensity at site s in slot t, g per kWh |
| `hour_of(t)` | carbon-intensity hour of slot t |
| `exec_s(work_s, s)` | execution time at site s |
| `parts(t, seconds)` | core-seconds a task of that length uses in each slot from slot t on |
| `carbon_estimate(tasks, k)` | the carbon estimate of task k at every site, g |

A policy that reads only `sites`, `rtt_ms`, `exec_s` and `carbon_estimate` also runs on the event-level model, whose world (`verdhop.events.EventWorld`) has these too, with `ci_at_time(s, t)` and `busy(s, t)` in place of the slot ledger.

A policy that keeps state between tasks is best written as a class with a `__call__` method. Use a new instance for each run. Example E3 has two such policies, CarbonEdge and GreenWhisk, rebuilt from their publications (`examples/e3-published-policies/`).

A user policy cannot run on the compiled engine. To compile a policy, add it to the kernel in `verdhop/fast.py` and to `verdhop/policies.py`, and check it against the reference engine as `tests/test_fast.py` does for the built-in policies.

## The exact solver

`verdhop.exact` places all tasks of a slotted world at once by mixed-integer programming, with SciPy's `milp` and the HiGHS solver. The variables are one binary per task and latency-feasible site, and one per task for rejection. Every task is placed once or rejected, and every bounded site keeps within its capacity in every slot. The solver works in two stages:

1. Minimise the number of rejected tasks.
2. With at most that many rejections, minimise the total carbon estimate.

Each stage has its own time limit. A stage that stops at its limit still returns a feasible placement and a valid lower bound. Both stages stop within a relative gap of 1e-4.

```python
from verdhop.config import load_scenario
from verdhop.exact import place_full

sc = load_scenario("examples/e1-hand-checked/scenario.toml")
world = sc.world()
choice, status, objective, info = place_full(world, sc.tasks, time_limit_s=60.0)
print(status, info["rejected"], info["carbon_g"], info["carbon_lower_bound_g"])
```

`status` is `"optimal"` if both stages finished, else `"time-limit"`. `info` holds the rejections and their lower bound (`rejected`, `rejection_lower_bound`), the carbon estimate and its lower bound in grams (`carbon_g`, `carbon_lower_bound_g`), the stage 2 gap (`mip_gap`), build and solve times and the number of variables. `place_full` adds the placement to the world's ledger, so `verdhop.engine.account` can then account for it.

`place_myopic` solves each slot's tasks exactly in turn, with no view of later slots, and returns the same four values.

The solver suits instances of hundreds of tasks; `studies/performance/` records its run times.

### Checking a policy against the solver

The solver's lower bounds hold for every policy on the same instance. A policy's placement violates them if

- it rejects fewer tasks than `rejection_lower_bound`, or
- it rejects no more tasks than the solver and its total carbon estimate is below `carbon_lower_bound_g`.

The total carbon estimate of a placement is the sum, over placed tasks, of `verdhop.exact.estimate_matrix(world, tasks)[k, choice[k]]`. `examples/e3-published-policies/run_example.py` shows the whole check, and `studies/verification/` applies it to the built-in policies on 300 instances.
