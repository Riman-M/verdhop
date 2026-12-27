# Verdhop

[![tests](https://github.com/Riman-M/verdhop/actions/workflows/tests.yml/badge.svg)](https://github.com/Riman-M/verdhop/actions/workflows/tests.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25677574.svg)](https://doi.org/10.5281/zenodo.25677574)

Verdhop is a trace-driven simulator for placing short tasks across edge sites and cloud regions under a latency budget. It accounts for the energy and carbon of every placement.

Each task arrives at its home edge site. It can run there, at another edge site or in a cloud region, provided the round trip plus its execution time meets its latency budget. A hop is one such move of a task from its home site to the site that runs it. Verdhop places the tasks of a workload with a placement policy and reports how many tasks were rejected, where the rest ran and the carbon they caused.

## What it models

- Sites in regions, each with a host type, a power usage effectiveness (PUE) and a fleet of hosts, or a cloud fleet sized on demand.
- Host power from a SPECpower_ssj2008 load curve, with hosts consolidated as load changes.
- Hourly carbon intensity per region, from CarbonCast files or any hourly CSV.
- Network energy for moving a task's input away from its home site.
- Carbon on three accounting bases: dynamic energy only; dynamic and idle energy with hosts off when empty; and dynamic energy with the whole edge fleet on.
- Two models of time: a slotted model, compiled with Numba, and an event-level model that follows each task's exact start and end.
- Five built-in placement policies, placement policies written in Python, and an exact solver (a mixed-integer programme) that gives lower bounds for any policy.

A whole scenario (sites, latency, carbon, network and workload) is one TOML file, and a study can be run from the command line alone.

## Install

Verdhop needs Python 3.11 or later. From a clone of this repository:

```
python -m venv .venv
.venv\Scripts\activate          (Windows)
source .venv/bin/activate       (Linux and macOS)
pip install -e ".[test]"
pytest
```

See [docs/installation.md](docs/installation.md) for the optional cross-check with LEAF and for the data files that are not kept in Git.

## A first run

Example E1 is five tasks on three sites, small enough to check by hand:

```
verdhop check examples/e1-hand-checked/scenario.toml
verdhop run examples/e1-hand-checked/scenario.toml --policy carbon-greedy --out data/examples/e1-results.csv
```

The first command prints the sites that the scenario file describes. The second places the tasks and writes one row of results. [examples/e1-hand-checked/README.md](examples/e1-hand-checked/README.md) works out every number in that row.

## Documentation

| File | Covers |
|---|---|
| [docs/installation.md](docs/installation.md) | requirements, installation, tests and the input data |
| [docs/scenario-file.md](docs/scenario-file.md) | every section and key of a scenario file |
| [docs/model.md](docs/model.md) | the model: latency, capacity, power, network energy and carbon |
| [docs/policies.md](docs/policies.md) | the built-in policies, writing a policy and the exact solver |
| [docs/command-line.md](docs/command-line.md) | the `verdhop` command and its output columns |
| [examples/README.md](examples/README.md) | three worked examples |
| [CONTRIBUTING.md](CONTRIBUTING.md) | reporting errors and changing the code |

## Studies

Each folder under `studies/` holds a `PLAN.md`, written before the study's runs, that states its rules and records every later change with its date. Results are in the matching folder under `results/`.

| Study | Asks |
|---|---|
| `studies/slot-accuracy/` | how far the slotted model departs from the event-level model, by slot length, task duration and load |
| `studies/performance/` | run time and memory of each model as the number of tasks grows |
| `studies/verification/` | whether the compiled and plain Python engines agree, whether every policy respects the exact solver's lower bounds, and whether energy agrees with the LEAF simulator |
| `studies/published-policies/` | how far two published carbon-aware policies, rebuilt in verdhop, lie from the exact solver |

The studies read data that is not in Git; [docs/installation.md](docs/installation.md) says where to get it.

## Origin

The core of verdhop was first written for an edge-cloud offloading study. That code is archived on Zenodo as release offloading-v1, doi [10.5281/zenodo.25175220](https://doi.org/10.5281/zenodo.25175220). This repository carries the history of that code from 9 December 2026.

## Citing

Each release is archived on Zenodo. To cite verdhop in general, use the DOI for all versions, [10.5281/zenodo.25677574](https://doi.org/10.5281/zenodo.25677574). To cite the exact code you ran, use the DOI of that release; version 0.1.1 is [10.5281/zenodo.25684960](https://doi.org/10.5281/zenodo.25684960) and version 0.1.0 is [10.5281/zenodo.25677575](https://doi.org/10.5281/zenodo.25677575). [CITATION.cff](CITATION.cff) holds the details.

## Licence

MIT; see [LICENSE](LICENSE).
