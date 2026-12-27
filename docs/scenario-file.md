# Scenario file reference

A scenario file is a TOML file that describes one simulation: the slot length and carbon window, the host types, the sites, the round-trip times, the carbon intensity, the network energy model and, optionally, the workload. `verdhop check FILE` reads a scenario file and prints what it describes.

## Reading rules

- Every key is checked. An unknown key, a missing key or a value of the wrong type stops with an error that names the section and the key.
- Paths are relative to the folder that holds the scenario file.
- Times are in UTC.
- The sections `[simulation]`, `[hosts]`, `[[site]]`, `[latency]`, `[carbon]` and `[network]` are required. `[workload]` is optional; without it there are no tasks, and `verdhop run` refuses the file.

## A complete example

```toml
[simulation]
slot_s = 60
start = "2021-07-05T00:00:00Z"
hours = 2

[hosts]
types = "hosts/host-types.csv"
curves = "hosts/curves.csv"
reference = "edge-linear"

[[site]]
name = "edge-DE"
role = "edge"
region = "DE"
host = "edge-linear"
pue = 1.56
hosts = 1

[[site]]
name = "edge-SE"
role = "edge"
region = "SE"
host = "edge-linear"
pue = 1.56
hosts = 1

[[site]]
name = "cloud-SE"
role = "cloud"
region = "SE"
host = "edge-linear"
pue = 1.172
hosts = "on-demand"

[latency]
file = "rtt.csv"

[carbon]
source = "hourly-csv"
file = "carbon.csv"

[network]
model = "power"

[workload]
source = "task-csv"
file = "tasks.csv"
```

This is `examples/e1-hand-checked/scenario.toml`. The scenario files of examples E2 and E3 use the CarbonCast files and the two other workload sources.

## `[simulation]`

| Key | Type | Required | Meaning |
|---|---|---|---|
| `slot_s` | number | yes | slot length in seconds; must be positive and divide 3,600 exactly, so that every slot falls in one carbon-intensity hour |
| `start` | string | yes | start of the carbon window, with a time zone and on the hour, for example `"2021-07-05T00:00:00Z"` |
| `hours` | integer | yes | length of the carbon window in hours, at least 1 |

The carbon window runs for `hours` hours from `start`. Every task must arrive in the window and finish before it ends; the slotted model has `hours x 3600 / slot_s` slots. Make the window longer than the arrivals by at least the longest execution time.

## `[hosts]`

| Key | Type | Required | Meaning |
|---|---|---|---|
| `types` | path | yes | CSV file of host types |
| `curves` | path | yes | CSV file of power curves |
| `reference` | string | yes | the host type whose core speed is 1; the execution times in the workload are times on this core |

The host types file has one row per host type:

| Column | Meaning |
|---|---|
| `host_type` | name, used by `[[site]] host` |
| `cores` | cores per host |
| `ssj_ops_100` | SPECpower_ssj2008 operations per second at 100 % load |

Other columns, such as the SPECpower result and server model in `inputs/host-types.csv`, are kept as a record and not read.

The power curves file has one row per host type and load point:

| Column | Meaning |
|---|---|
| `host_type` | name, as in the host types file |
| `load_pct` | load in percent; the points must rise from 0 to 100 |
| `watts` | average power at that load |

A SPECpower result gives eleven points, from active idle (0 %) to 100 % in steps of 10. Two points, 0 and 100, give a linear curve, as in example E1.

A site's core speed is its host type's `ssj_ops_100 / cores` divided by the same ratio for the reference host type. A task of `work_s` seconds on the reference core runs for `work_s / speed` seconds at the site.

## `[[site]]`

One `[[site]]` table per site, at least one.

| Key | Type | Required | Meaning |
|---|---|---|---|
| `name` | string | yes | unique site name, used in the latency file and the workload |
| `role` | string | yes | `"edge"` or `"cloud"` |
| `region` | string | yes | carbon-intensity region; sites in the same region share one carbon series |
| `host` | string | yes | host type, from the host types file |
| `pue` | number | yes | power usage effectiveness, at least 1 |
| `hosts` | integer or string | yes | number of installed hosts (at least 1), `"on-demand"`, or `"local-peak"` |

The value of `hosts`:

- An integer fixes the fleet. The site's capacity is that many hosts.
- `"on-demand"` gives a site with no fixed fleet: it never runs out of capacity, and only the hosts that carry load are switched on. This is the usual choice for a cloud region.
- `"local-peak"` is for edge sites only and needs a `[workload]` section. The fleet is the fewest hosts (at least one) that carry the peak per-slot load of the site's own tasks if every task ran at its home site.

Sites may be listed in any order. Only edge sites can be the home of a task.

## `[latency]`

| Key | Type | Required | Meaning |
|---|---|---|---|
| `file` | path | yes | CSV file of round-trip times |
| `column` | string | no | column that holds the round-trip time; default `rtt_ms` |

The file has the columns `from_site`, `to_site` and the round-trip time in milliseconds. It must hold a row for every ordered pair of sites, a site to itself included (usually 0), and no pair twice. Values must not be negative. A task from home site h can run at site s only if the round trip from h to s plus the execution time at s is within the task's latency budget.

## `[carbon]`

Hourly carbon intensity in grams of CO2 per kWh, for every region and every hour of the carbon window. `source` selects one of two layouts.

In both layouts the timestamp column is the first column whose name contains `time` (in any case). Timestamps are read as UTC. After duplicate timestamps are dropped, every hour of the window must be present; a missing hour stops with an error.

### `source = "carboncast"`

One file per region, as CarbonCast publishes them.

| Key | Type | Required | Meaning |
|---|---|---|---|
| `source` | string | yes | `"carboncast"` |
| `dir` | path | yes | folder that holds the files |
| `files` | string | yes | file name pattern with `{region}`, for example `"{region}_lifecycle_emissions.csv"` |
| `column` | string | yes | column to read, for example `"carbon_intensity"` |

### `source = "hourly-csv"`

One file for all regions.

| Key | Type | Required | Meaning |
|---|---|---|---|
| `source` | string | yes | `"hourly-csv"` |
| `file` | path | yes | CSV file with a timestamp column and one column per region, named as the regions are named in `[[site]]` |

## `[network]`

Energy of moving a task's input from its home site to another site, in joules per byte. `model` selects one of three models.

### `model = "power"`

| Key | Type | Required | Meaning |
|---|---|---|---|
| `model` | string | yes | `"power"`: the marginal term of the fixed-line transmission power model, 0.03 W per Mbps (Mytton, Lunden and Malmodin, 2024), which is 2.4e-7 J per byte |

### `model = "intensity"`

| Key | Type | Required | Meaning |
|---|---|---|---|
| `model` | string | yes | `"intensity"`: 0.06 kWh per GB in 2015, halving every two years (Aslan et al., 2018), projected to `year` |
| `year` | integer | yes | year of the projection, 2015 or later |

### `model = "fixed"`

| Key | Type | Required | Meaning |
|---|---|---|---|
| `model` | string | yes | `"fixed"` |
| `j_per_byte` | number | yes | joules per byte, 0 or more |

## `[workload]`

The tasks to place. `source` selects one of three sources. Each task has an arrival time, a home edge site, an execution time on the reference core, an input size in bytes and a latency budget in milliseconds. Tasks are sorted by arrival time. A task arriving `t` seconds after `start` falls in slot `floor(t / slot_s)`.

### `source = "task-csv"`

A file with one row per task.

| Key | Type | Required | Meaning |
|---|---|---|---|
| `source` | string | yes | `"task-csv"` |
| `file` | path | yes | CSV file of tasks |

The file has these columns, with no empty cells:

| Column | Meaning |
|---|---|
| `arrival_s` | arrival time, seconds after `start` |
| `home_site` | name of an edge site |
| `work_s` | execution time on the reference core, seconds, positive |
| `bytes` | input size, bytes, 0 or more |
| `budget_ms` | latency budget, milliseconds, positive |

### `source = "synthetic"`

Poisson arrivals at each home site, drawn from a seed.

| Key | Type | Required | Meaning |
|---|---|---|---|
| `source` | string | yes | `"synthetic"` |
| `seed` | integer | yes | seed of the random draws, 0 or more |
| `rate_per_s` | table | yes | arrivals per second at each home site, as `{ edge-DE = 2.5, edge-SE = 1.0 }`; only edge sites |
| `work_s` | table | yes | execution time on the reference core: `{ fixed = 10 }`, or `{ lognormal_mean = 2.3, lognormal_sigma = 1.0 }` |
| `bytes` | number or list | yes | input size in bytes: one value, or a list from which each task draws one value at random |
| `allowance_ms` | number | yes | milliseconds added to the execution time to give the latency budget, 0 or more |
| `arrival_window_s` | number | no | arrivals fall in the first this many seconds of the window; default the whole window |

For each home site, the number of arrivals is drawn from a Poisson distribution with mean `rate x span`, and the arrival times are spread uniformly over the span. With `lognormal_mean` and `lognormal_sigma` the execution time is lognormal: these are the mean and standard deviation of its logarithm, so the median is `exp(lognormal_mean)` seconds. The latency budget is `work_s x 1000 + allowance_ms`.

### `source = "azure-functions-2019"`

Invocations of the Azure Functions 2019 trace, after `verdhop prepare-azure` (see [command-line.md](command-line.md)).

| Key | Type | Required | Meaning |
|---|---|---|---|
| `source` | string | yes | `"azure-functions-2019"` |
| `dir` | path | yes | folder written by `verdhop prepare-azure` |
| `days` | list of two integers | yes | first and last trace day, as `[1, 1]` |
| `fraction` | number | yes | share of invocations kept, above 0 and at most 1 |
| `seed` | integer | yes | seed of the random draws, 0 or more |
| `bytes` | number or list | yes | input size in bytes: one value, or a list from which each function draws one value at random |
| `allowance_ms` | number | yes | milliseconds added to the execution time to give the latency budget, 0 or more |
| `minutes` | list of two integers | no | first and last minute to keep, counted from minute 0 of the first day; default every minute of the days |
| `max_avg_duration_s` | number | no | drop functions whose average duration is above this many seconds |

Each invocation becomes one task whose execution time is the function's average duration on that day. Invocations are kept at random, each with probability `fraction`. Every function of an app has the same home edge site, drawn at random, and every invocation of a function has the same input size. Arrival times are spread uniformly within each trace minute, and the first selected minute starts at time 0. The selected minutes must fit in the carbon window. The latency budget is `work_s x 1000 + allowance_ms`.

All random draws of the synthetic and trace sources come from NumPy generators seeded by `seed`, so the same file gives the same tasks at every slot length and in both models.
