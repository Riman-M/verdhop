# Changelog

## 0.1.1 (27 December 2026)

No change to the simulator. This release adds two figure scripts to the studies, so that the archive holds everything behind the figures of the paper on verdhop.

### Added

- `studies/published-policies/make_figure.py`, which draws the carbon of each published policy above the exact solver and the carbon of CarbonEdge relative to carbon greedy on the three accounting bases, with paired bootstrap intervals (`results/published-policies/figures/policies.pdf`, `results/published-policies/tables/figure-numbers.tex`).
- `studies/slot-accuracy/make_inputs_figure.py`, which draws the hourly carbon intensity of the five regions used by the slot accuracy study (`results/slot-accuracy/figures/carbon-intensity.pdf`, `results/slot-accuracy/tables/inputs-numbers.tex`).

## 0.1.0 (27 December 2026)

The first version of verdhop. It is built from the simulator code of an edge-cloud offloading study, archived as release offloading-v1 (doi 10.5281/zenodo.25175220), and carries that code's history.

### Changed from the offloading code

- The package is `verdhop`, installed with `pip` from `pyproject.toml`, and needs Python 3.11 or later.
- The slot length is a parameter of the world and may be any length that divides an hour; it was fixed at 60 s.
- A scenario file in TOML describes the carbon window, host types, sites, latency, carbon intensity, network energy and workload. It replaces the fixed study windows, file paths, host roles and site order of the study code.
- Workloads come from a task CSV file, a seeded synthetic generator or the Azure Functions 2019 trace.
- A site's fleet is an input, a fleet sized on demand, or the fewest hosts that carry the site's own peak load.
- All five built-in policies, drift-plus-penalty included, sit behind one policy interface, and policies written in Python run on the reference engine.

### Added

- An event-level model (`verdhop.events`), written apart from the slotted engine, that follows each task's exact start and end.
- The `verdhop` command with `check`, `run` and `prepare-azure`.
- Examples E1 to E3 in `examples/`.
- Four studies in `studies/`, with their results in `results/`: slot accuracy, performance, verification and published policies.
- Documentation in `docs/`.
