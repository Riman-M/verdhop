# Performance study: plan

I am writing this plan on 25 December 2026, before running anything for this study. If I change a setting after seeing a result, I will record the change here with its date and reason, and I will report what follows from it as exploratory.

## What the study asks

How fast are verdhop's models, and how much memory do they use, as the instance grows? I measure placement and accounting time, tasks placed per second and peak memory for each model, on one machine.

## Models

- slotted model, compiled version (`verdhop.policies.run`, engine `compiled`)
- slotted model, plain Python version (engine `reference`)
- event-level model (`verdhop.events`)
- exact solver (`verdhop.exact.place_full`, SciPy milp with HiGHS)

## Scenario

I use the ten sites of the slot accuracy study (studies/slot-accuracy/inputs) with their latency, PUE, hosts and CarbonCast carbon intensity. Tasks come from the ten-second family (lognormal, median 10 s, sigma 1) at load 0.6, with 60 s slots and seed 0. The start is 2021-07-05 00:00 UTC.

The instance grows with the length of the arrival window, so the load stays the same. For a target of N tasks the window is N divided by the total arrival rate of the five edge sites. The carbon window is the arrival window rounded up to whole hours, plus two hours so that the last tasks can finish. The CarbonCast files cover 2020 and 2021, so the longest window fits.

Target sizes are 1,000, 10,000, 100,000, 1,000,000 and 10,000,000 tasks for the three online models. The exact solver runs on 50, 100, 200, 400 and 800 tasks. The actual number of tasks varies around the target because arrivals are random; I report the actual number.

## Policies

Local-only, which makes the cheapest decision, and carbon-greedy, which makes the most expensive one. The exact solver has no policy.

## How each run is measured

Every run starts in a fresh Python process that builds the instance, runs one model once and exits, so that its peak memory belongs to that run alone. A separate run of each size only builds the instance, without any model; the difference between the two peaks is the memory the model needs.

For the compiled model, each process first runs the model on the first 50 tasks, untimed, so that the timed run excludes loading the compiled code. I measure the compile time separately: three runs that compile into an empty cache and time the first call.

I record build time, placement time, accounting time, the number of tasks, tasks placed per second and the peak memory of the process. For the exact solver I record build and solve time, the status and the remaining gap to the solver's lower bound; each of its two stages has a time limit of 600 s.

Each size runs three times, and I report the median.

## Stopping rule

A run whose model takes more than 600 s is recorded as over the limit. A run still going after 600 s plus 300 s for building the instance is stopped and recorded as stopped. After either, that model and policy skip the larger sizes, and the record says so. For the exact solver, the larger sizes are skipped after the first size that ends at its time limit.

## Machine

All runs are on the machine recorded in results/slot-accuracy/machine.csv. Each run records its platform, processor and library versions, and the summary stops if they differ between runs.

## Outputs

- results/performance/runs.csv: one row per run
- results/performance/summary.csv: medians per model, policy and size
- tables made by a script from these files, as in the slot accuracy study
