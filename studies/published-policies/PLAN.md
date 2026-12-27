# Published policies against the exact solver: plan

I am writing this plan on 27 December 2026, before running anything for this study. If I change a setting after seeing a result, I will record the change here with its date and reason, and I will report what follows from it as exploratory.

## What the study asks

How far do two published carbon-aware placement policies, rebuilt in verdhop from their papers, lie from the exact solver's placement on the same instances? The study also shows that a policy written by a user against verdhop's policy interface can be checked against the solver's lower bounds in the same way as the built-in policies.

## The two policies

### CarbonEdge

Wu, Hanafy, Souza, Nguyen, Harkes, Irwin, Satyanarayanan and Shenoy, "CarbonEdge: Leveraging Mesoscale Spatial Carbon-Intensity Variations for Low Carbon Edge Computing", HPDC 2025, doi 10.1145/3731545.3731576 (Section 4.2, Equations 1 to 7, and Algorithm 1). The policy places each batch of arriving applications by an integer programme. Its objective is the operational carbon of the applications (energy times the mean forecast carbon intensity of the server) plus the carbon of switching servers on (base power times the same intensity). Its constraints are server capacity, the latency limit of each application, one server per application, no server switched off during placement, and placement only on servers that are on.

I checked the public repository that the paper names, github.com/umassos/CarbonEdge, on 27 December 2026. Branch main (commit 009407a) holds the Sinfonia code on which the prototype was built. Branch dev (commit 49ffcff) adds carbon data services and one placement function, match_carbon_aware, which sorts sites by carbon intensity. Neither branch holds the integer programme, the switch-on term or the simulator that the paper describes. My version therefore rests on the paper alone.

I make four changes, each stated in the paper that reports this study:

1. One task per batch. The paper solves batches, for example every 5 minutes. A task of seconds with a latency budget cannot wait for a batch, so each task is placed on arrival. With one task the programme reduces to choosing the site, among those that meet the latency budget and have capacity left, with the least objective; I find it by evaluating every such site, which gives the programme's exact optimum.
2. Mean carbon intensity. The paper uses the mean of forecast values over the application's run. I use the time-weighted mean of the actual hourly carbon intensity at the site over the slots that the task would occupy.
3. The switch-on term. The paper writes it as base power times carbon intensity, without a duration. I charge the idle power of the site's host type for each slot in which the task would raise the number of active hosts at that site, for the whole slot, times the site's PUE and the mean carbon intensity of change 2. The number of active hosts in a slot is the slot's core-seconds divided by the core-seconds of one host, rounded up, as in verdhop's accounting.
4. Energy. The operational energy of the task at a site is its execution time at that site times the dynamic power of one busy core of the host type, times the site's PUE, as in verdhop's carbon estimate. As in the paper's objective, transmission energy is not part of the choice.

Ties go to the site that comes first in the scenario's site list.

### GreenWhisk carbon-aware load balancer, grid-connected mode

Serenari, Sreekumar, Zhao, Sarkar and Lee, "GreenWhisk: Emission-Aware Computing for Serverless Platform", IC2E 2024, doi 10.1109/IC2E61754.2024.00012 (Section III-B and Algorithm 1). Sites and functions are hashed to points on a ring. The distance from a site to a function is minus the logarithm of the clockwise gap between them (Algorithm 1, line 2). Each distance is divided by a carbon weight, the sites are sorted in ascending order of the result, and the function goes to the first site with memory free; if none has, it waits in a retry queue.

The pseudocode and the text disagree on the weight. Line 8 of Algorithm 1 gives the weight as minus the site's carbon intensity divided by the sum over all sites, so every adjusted distance is zero or negative, and the ascending sort puts distant, low-carbon sites first. The text says that the weighting lengthens the distance to sites of higher carbon intensity and shortens it for sites of lower intensity. I run both versions:

- GreenWhisk (text): adjusted distance = distance times the site's carbon intensity divided by the sum over all sites.
- GreenWhisk (pseudocode): adjusted distance = distance divided by minus that share, as written in line 8.

Other changes, the same for both versions:

1. The memory check becomes verdhop's check of latency budget and capacity. GreenWhisk has no latency budget.
2. The retry queue becomes a rejection, since verdhop has no queue.
3. Hash points. A site's point is the first 8 bytes of the BLAKE2b hash of its name, read as an unsigned integer and divided by 2 to the power 64; a task's point is the same for the text "task-" followed by its position in the task list. The paper's simulator hashes each workload object in the same spirit. verdhop does not model cold starts, so the locality that the hashing gives brings no benefit here; only the carbon of the placements is measured.
4. Carbon intensity is the actual value at each site in the hour of the task's arrival.

Ties go to the site that comes first in the scenario's site list.

## Instances

The 300 instances of the bound check (studies/verification/PLAN.md, Part 2): the ten sites of the slot accuracy study, ten-second tasks over an arrival window of three mean task lengths, loads 0.3, 0.6 and 0.9, seeds 0 to 99, 10 s slots, a one-hour carbon window. Each instance is rebuilt with the same scenario writer. Before the policies run, the script checks that the instance is the one in results/verification/bound-check.csv: the number of tasks must match, and carbon-greedy placement on the rebuilt instance must give the same number of rejected tasks and the same carbon estimate (to a relative 1e-9) as the row in that file. If either check fails, the script stops.

## Runs and scoring

Each of the three versions (CarbonEdge, GreenWhisk text, GreenWhisk pseudocode) runs on verdhop's plain Python version of the slotted model, as any policy written by a user does. The exact solver is not run again: its placement carbon and lower bounds come from results/verification/bound-check.csv.

Each placement is scored as in the bound check: the number of rejected tasks, then the linear carbon estimate of the placed tasks. A version violates a bound under the same two tests as there. I expect zero violations; a violation would mean a fault in my implementation or in verdhop. For each version and load I report the instances where it rejects more tasks than the solver, and on the others the mean and largest excess of its carbon estimate over the solver's placement, beside carbon-greedy.

The solver minimises the linear estimate, which leaves out idle power, while CarbonEdge's switch-on term is aimed at idle power. So I also report, for every version and for carbon-greedy, the accounted carbon on verdhop's three bases (dynamic, attributed with hosts off when empty, attributed with the edge always on), as means per load. These are compared between the policies only, not with the solver.

## Machine

The runs are on the machine recorded in results/slot-accuracy/machine.csv, and each row records the platform, processor and library versions.

## Outputs

- results/published-policies/runs.csv: one row per instance and version, with carbon-greedy's check values and the solver's values from bound-check.csv beside it
- tables made by a script from this file, as in the other studies

## Changes

None yet.
