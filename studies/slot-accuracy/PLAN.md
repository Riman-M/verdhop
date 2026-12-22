# Slot accuracy study: plan

I am writing this plan on 21 December 2026, before preparing any input for the study and before running anything. If I change a setting after seeing a result, I will record the change here with its date and reason, and I will report what follows from it as exploratory.

## What the study asks

The slotted model in verdhop.engine checks capacity as core-seconds per slot and takes power from the average utilisation of each slot. The event-level model in verdhop.events checks capacity at every instant (running tasks against cores) and computes power between events. I want to know how far the slotted results move away from the event-level ones, and how this depends on the slot length, the task durations and the load. Both models read the same scenario and the same tasks.

## Sites

I use the five European regions in CarbonCast (DE, ES, NL, PL, SE). Each region gets an edge site in its largest city and a cloud site at its Azure region:

| Region | Edge site | Cloud site |
|---|---|---|
| DE | Berlin | Germany West Central |
| ES | Madrid | Spain Central |
| NL | Amsterdam | West Europe |
| PL | Warsaw | Poland Central |
| SE | Stockholm | Sweden Central |

The inputs follow these rules.

Edge site coordinates come from the GeoNames gazetteer. Cloud site coordinates are the latitude and longitude that the Azure Resource Manager list-locations operation gives for each region, read the same way as in the offloading study.

Latency is rtt_ms = a + b x great-circle distance. I fit a and b by least squares on the P50 round-trip times between all pairs of European Azure regions in Microsoft's page "Azure network round-trip latency statistics" (Europe tables), using the mean of the two directions for each pair. A site has zero round trip to itself. I enter the table by hand and check it against the page with a script.

Edge PUE is 1.56, the global average annual PUE in the Uptime Institute Global Data Center Survey 2024. For a cloud site I take the PUE from Microsoft's datacenter fact sheet for that country where one exists, and otherwise Microsoft's reported actual PUE for EMEA.

Host types are the edge and cloud hosts in inputs/host-types.csv and inputs/specpower-curves.csv. Each edge site has one edge host (32 cores); the clouds are on demand. Network energy uses the power model, and carbon intensity comes from the CarbonCast lifecycle emissions files of the five regions.

## Time window

Tasks arrive during the six hours starting 2021-07-05 00:00 UTC. The carbon window is twelve hours from the same start, so that long tasks can finish. If a task would still be running at the end of the carbon window, the run stops with a message.

## Workloads

Tasks arrive at edge sites. The latency budget of a task is its execution time on the reference core plus 40 ms, and its data volume is drawn from 1,000, 150,528 and 6,220,800 bytes.

There are four duration families (execution time on the reference core):

- sub-second: lognormal, median 0.2 s, sigma 1
- ten-second: lognormal, median 10 s, sigma 1
- minutes: lognormal, median 120 s, sigma 1
- azure: the Azure Functions 2019 trace, day 1, minutes 0 to 359

The load is the offered core-seconds on the reference core divided by the installed edge core-seconds over the six arrival hours (5 sites x 32 cores x 21,600 s). I use loads of 0.3, 0.6 and 0.9.

For the three synthetic families, tasks arrive at each edge site as a Poisson process with rate load x 32 / E[work], where E[work] = median x exp(sigma^2 / 2). The rate is the same at every edge site.

For the azure family I keep the trace's per-minute arrivals and thin the invocations so that the offered core-seconds match the load. The thinning fraction is computed from the prepared trace only, before any run. I drop invocations of functions whose average duration is above 3,600 s and report the share dropped. Arrivals are spread uniformly within each trace minute, and all functions of an app share one home edge site, drawn at random.

## Factors and replicates

The slotted model runs with 1, 10 and 60 s slots, and the event-level model runs once per cell. The policies are local-only, latency-greedy and carbon-greedy. Seeds 0 to 4 give five replicates; the seed fixes the tasks of a cell, so every model and policy in that cell sees the same tasks.

That makes 4 families x 3 loads x 5 seeds x 3 policies x 4 models = 720 runs.

## Measures

Each slotted run is compared with the event-level run of the same family, load, seed and policy. I report:

- the difference in rejection rate (slotted minus event-level);
- the share of tasks with the same outcome, that is, the same site or rejected in both;
- the relative difference ((slotted - event-level) / event-level) in dynamic energy, dynamic carbon, attributed carbon with hosts off when empty, and attributed carbon with the edge fleet always on;
- the runtime of each model.

For each cell I give the mean and the range over the five seeds.

## Timing pilot

Before the main runs, I run the heaviest cell (sub-second, load 0.9, seed 0, local-only) once on the event-level model. If it takes more than ten minutes, I write a compiled version of the event-level model and check it against the Python version with an exact-equality test on placements and energy, as for the slotted kernel. The pilot is judged on runtime alone; I do not look at its placements or energy.

## Outputs

- results/slot-accuracy/runs.csv: one row per run, with its factors, its measures and its runtime
- results/slot-accuracy/comparison.csv: the measures above, one row per slotted run
- results/slot-accuracy/summary.csv: mean and range per cell

All tables and figures for this study are produced from these files by scripts in studies/slot-accuracy/.

## Stopping rules

A missing input, a missing carbon hour, a capacity overrun in either model, or a mismatch in the exact-equality test stops the run with a message. I do not repeat a run with different settings unless the change is written into this plan with its date and reason.

## Changes

21 December 2026, while preparing the inputs and before any run:

- Latency table. The table is taken from the Markdown source of Microsoft's page in the MicrosoftDocs/azure-docs repository instead of being typed in, and check_latency_table.py compares every value with the page. The page, the window (30 days ending 30 July 2026) and the fit are as planned. Reason: the 19 European regions give 342 directed values, and reading them from the page source removes typing errors.
- Cloud coordinates. Six of the 19 regions (Austria East, Belgium Central, Denmark East, Italy North, Poland Central, Spain Central) are missing from the public list-locations copy used in the offloading study. All 19 are read from the list-locations cache in Microsoft's Terraform module Azure/terraform-azurerm-avm-utl-regions; the 13 regions in both copies agree.
- Spain Central longitude. The published point (40.4259, 3.4209) lies in the Mediterranean Sea, while the published physical location is Madrid. I use longitude -3.4209 and record the published value in inputs/coordinate-corrections.csv. The reason is geographic and does not depend on any latency value. fit_latency.py also writes the fit with the published value, for the record.
- Cloud PUE. The Spain and Poland fact sheets give only a design PUE (1.12) for regions not yet in operation, and I found no Germany fact sheet with a PUE. I read the rule above as meaning a measured fact sheet value, as in the offloading study, so these three sites use Microsoft's reported actual PUE for EMEA (1.185).
