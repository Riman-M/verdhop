# The `verdhop` command

Installing verdhop adds the `verdhop` command. It has three subcommands:

| Command | Does |
|---|---|
| `verdhop check` | reads a scenario file and prints what it describes |
| `verdhop run` | places a scenario's tasks with one or more policies and writes the results |
| `verdhop prepare-azure` | prepares days of the Azure Functions 2019 trace for the `azure-functions-2019` workload |

`verdhop COMMAND --help` lists the options of each. When an input is wrong, the command prints a line that begins with `ERROR:` and names the file, section or key at fault, and exits with status 1.

## `verdhop check`

```
verdhop check SCENARIO
```

Reads and checks the scenario file, then prints its sites, regions, carbon window and slot length, each site's role, region, host type, PUE, core speed and fleet, and the number of tasks in the workload. For example E1:

```
verdhop check examples/e1-hand-checked/scenario.toml
```

```
examples/e1-hand-checked/scenario.toml: 3 sites (2 edge), 2 regions, 2 hours from 2021-07-05T00:00:00+00:00, slot 60 s
  edge-DE: edge, region DE, edge-linear, PUE 1.56, speed 1.000, 1 hosts
  edge-SE: edge, region SE, edge-linear, PUE 1.56, speed 1.000, 1 hosts
  cloud-SE: cloud, region SE, edge-linear, PUE 1.172, speed 1.000, on demand
  workload: 5 tasks
```

Run it on a new scenario file first: it reads every input file that a run would read.

## `verdhop run`

```
verdhop run SCENARIO --policy NAME [--policy NAME ...] --out CSV
            [--model slotted|event-level] [--engine compiled|reference]
            [--v V --target TARGET]
```

| Option | Meaning |
|---|---|
| `--policy NAME` | a built-in policy: `local-only`, `cloud-only`, `latency-greedy`, `carbon-greedy` or `drift-plus-penalty`; give it once for each policy to run |
| `--out CSV` | file to write, one row per policy; its folder is made if needed |
| `--model` | `slotted` (default) or `event-level` |
| `--engine` | `compiled` (default) or `reference`, the plain Python version; slotted model only |
| `--v`, `--target` | the two parameters of `drift-plus-penalty`, required with it and refused without it |

The scenario file must have a `[workload]` section. Each policy runs on a new world, so the policies do not share capacity. The command prints one line per policy and then the path of the file it wrote. Drift-plus-penalty has no event-level form, so `--model event-level` refuses it.

The output has these columns:

| Column | Meaning |
|---|---|
| `scenario` | the scenario file |
| `model` | `slotted` or `event-level` |
| `slot_s` | slot length in seconds; empty for the event-level model |
| `policy` | the policy |
| `tasks` | tasks in the workload |
| `placed` | tasks placed |
| `rejected` | tasks rejected |
| `share_local` | share of all tasks run at their home site |
| `share_peer_edge` | share of all tasks run at another edge site |
| `share_cloud` | share of all tasks run in a cloud region |
| `carbon_dynamic_g` | dynamic energy of the hosts, with PUE, plus network energy, in grams of CO2 |
| `carbon_attributed_g` | the same plus the idle energy of the hosts that are on, with hosts off when empty |
| `carbon_attributed_edge_always_on_g` | dynamic and network energy plus the idle energy of every installed edge host for the whole window |
| `carbon_transmission_g` | network energy alone |
| `place_s` | run time of the placement, seconds |
| `account_s` | run time of the accounting, seconds |
| `verdhop` | version of verdhop |
| `python` | version of Python |

[model.md](model.md) defines the three carbon bases. Run times depend on the machine, and the first compiled run in a new environment also includes the time to compile the kernel.

For example:

```
verdhop run examples/e1-hand-checked/scenario.toml --policy carbon-greedy --out data/examples/e1-results.csv
verdhop run SCENARIO --policy carbon-greedy --policy drift-plus-penalty --v 50 --target 0.6 --out results.csv
verdhop run SCENARIO --policy local-only --policy carbon-greedy --model event-level --out results-events.csv
```

## `verdhop prepare-azure`

```
verdhop prepare-azure --trace-dir DIR --days DAYS [--out-dir DIR]
```

| Option | Meaning |
|---|---|
| `--trace-dir` | folder with the extracted trace files |
| `--days` | trace days to prepare, between 1 and 14: `1`, `1-7` or `1,3,5` |
| `--out-dir` | where to write; default `data/functions` |

For each day NN it reads `invocations_per_function_md.anon.dNN.csv` and `function_durations_percentiles.anon.dNN.csv` and writes:

| File | Holds |
|---|---|
| `functions-dNN.parquet` | one row per function: day, function id, function key, app, trigger, average duration in ms and invocations that day |
| `arrivals-dNN.parquet` | invocation counts per function and minute, for minutes with at least one invocation |
| `prepare-summary.csv` | per day, the functions and invocations kept and those dropped |

A function with invocations but no usable duration record is dropped, and the summary reports the share of invocations this removes. Preparing more days later adds them to the summary. The workload reads these files; see `[workload]` with `source = "azure-functions-2019"` in [scenario-file.md](scenario-file.md).
