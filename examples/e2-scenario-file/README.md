# Example E2: a study from a scenario file, with no Python

One hour of the Azure Functions 2019 trace (day 1, minutes 0 to 59) placed on the five European edge sites and five Azure regions of the slot accuracy study, by four policies, from the command line alone.

## What you need

- The CarbonCast lifecycle files for DE, ES, NL, PL and SE in `data/carboncast/` (see `studies/slot-accuracy/inputs/SOURCES.md`).
- Day 1 of the Azure Functions 2019 trace, prepared once:

```
verdhop prepare-azure --trace-dir PATH-TO-EXTRACTED-TRACE --days 1 --out-dir data/azure-functions-2019
```

The site list, PUE values and round-trip times come from the slot accuracy study (`results/slot-accuracy/site-rtt.csv`); the host types from `inputs/`.

## Run it

```
verdhop check examples/e2-scenario-file/scenario.toml
verdhop run examples/e2-scenario-file/scenario.toml --policy local-only --policy latency-greedy --policy carbon-greedy --policy cloud-only --out data/examples/e2-results.csv
```

`verdhop run` places the tasks with each policy in turn and writes one row per policy, here to `data/examples/`, which Git ignores. Add `--model event-level` to use the event-level model instead of the slotted one, `--engine reference` to use the plain Python version of the slotted model, and `--policy drift-plus-penalty --v 50 --target 0.6` for the drift-plus-penalty policy.

## The scenario

`scenario.toml` holds the whole study: one-minute slots and a three-hour carbon window from 2021-07-05 00:00 UTC; ten sites with their region, host type, PUE and fleet; the latency and carbon files; the network energy model; and the workload. The workload keeps every function of the selected minutes whose average duration is at most 3,600 s, thins the invocations at random with `fraction = 0.009533` (the fraction that gives load 0.6 at the edge sites in the slot accuracy study), places all functions of an app at one home edge site, and gives each task a latency budget of its execution time plus 40 ms.

## The output

| Column | Meaning |
|---|---|
| `tasks`, `placed`, `rejected` | tasks in the workload, placed and rejected |
| `share_local`, `share_peer_edge`, `share_cloud` | share of all tasks run at their home site, at another edge site and in a cloud region |
| `carbon_dynamic_g` | carbon of the dynamic energy of the hosts (PUE included) plus network energy, grams |
| `carbon_attributed_g` | the same plus the idle energy of the hosts that are on, with hosts off when empty |
| `carbon_attributed_edge_always_on_g` | the same, with the installed edge hosts on for the whole window |
| `carbon_transmission_g` | network energy alone |
| `place_s`, `account_s` | run time of placement and accounting, seconds |
| `verdhop`, `python` | versions |
