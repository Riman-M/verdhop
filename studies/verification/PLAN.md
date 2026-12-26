# Verification study: plan

I am writing this plan on 25 December 2026, before running anything for this study. If I change a setting after seeing a result, I will record the change here with its date and reason, and I will report what follows from it as exploratory.

## What the study asks

Do verdhop's models compute what they are meant to compute? I test this in three ways. First, the compiled and plain Python versions of the slotted model must give the same result on the same instance. Second, no online policy may do better than the lower bound of the exact solver on the same instance. Third, the energy that the event-level model reports must agree with an independent simulator, LEAF, when both are given the same tasks, placements and power models.

Every instance in this study is generated from a seed. No instance comes from data that was held back, so no data stays unopened. Each check runs once with the settings below. If a check fails, I keep the failing result in the report, look for the cause in the code, fix it if it is a fault, run the whole check again, and record the change and the first result under "Changes".

## Part 1: compiled and plain Python versions of the slotted model

### Instances

I use the cells of the slot accuracy study (studies/slot-accuracy/PLAN.md): the four duration families (sub-second, ten-second, minutes and the Azure Functions trace), the three loads (0.3, 0.6 and 0.9), the five seeds (0 to 4) and the three slot lengths (1 s, 10 s and 60 s). Each cell is built from the same scenario file as in that study, and then I keep only the tasks that arrive in its first 30 minutes, so that the plain Python version runs in reasonable time.

### Policies

All five built-in policies: local-only, cloud-only, latency-greedy, carbon-greedy and drift-plus-penalty. Drift-plus-penalty runs with V = 50 and a target utilisation of 0.6, the setting of the unit tests. The setting does not matter for this check, since both versions must agree at any setting.

This gives 4 x 3 x 5 x 3 x 5 = 900 pairs of runs.

### What I compare

For each pair I compare the placement of every task, the capacity ledger (core-seconds used at each site in each slot) and every number that the accounting returns, both the totals and the values for each site.

### Criterion

The two versions agree on a pair if every placement is the same and every ledger entry and accounting output differs by no more than 1e-9 in relative terms (or 1e-9 in absolute terms where the value is zero). The two versions add numbers in different orders, so I do not expect the last digit to match in every case, but I expect agreement within this bound in all 900 pairs. I report the share of pairs that agree and the largest difference found in each output.

## Part 2: bound check against the exact solver

### Instances

The ten sites of the slot accuracy study with their latency, PUE, hosts and CarbonCast carbon intensity, from 2021-07-05 00:00 UTC. Tasks come from the ten-second family (lognormal, median 10 s, sigma 1) at loads 0.3, 0.6 and 0.9, with seeds 0 to 99 at each load, which gives 300 instances. The slot length is 10 s and the carbon window is one hour.

The arrival window is three times the mean task work, 3 x 10 x exp(0.5) = 49.5 s. In that window each edge site expects 96 x load tasks, so the instances hold about 144, 288 and 432 tasks at the three loads. I choose a window measured in task lengths, not a fixed number of tasks, because a check on instances where the edge capacity never binds would only show that carbon-greedy is optimal when nothing competes for capacity. Over three task lengths the number of busy cores at an edge site builds up toward the level that the load sets, and the instances stay within the reach of the exact solver (838 tasks were solved in 2.14 s in the performance study).

### Exact solver

`verdhop.exact.place_full` with a time limit of 60 s for each of its two stages. A stage that stops at the limit still returns a feasible placement and a valid lower bound, so the check stays valid. I report how many instances end at the limit.

### Policies

The five built-in policies, as in Part 1, on the compiled version.

### Scoring

Each policy's placement is scored as the solver scores its own: first the number of rejected tasks, then the linear carbon estimate of the placed tasks (`verdhop.exact.estimate_matrix`), in grams.

### Criterion

A policy violates the bound on an instance if either holds:

- it rejects fewer tasks than the solver's lower bound on rejections, or
- it rejects no more tasks than the solver's placement and its carbon estimate is below the solver's lower bound on carbon by more than 1e-6 in relative terms.

The second test applies only when the policy rejects no more tasks than the solver, because the carbon bound holds only for placements with at most that many rejections. I expect zero violations in 1,500 policy runs. A violation would mean that the online engine and the solver do not model capacity or carbon in the same way.

### What else I report

For each policy and load: the number of instances where it rejects more tasks than the solver, and the mean and largest number of extra rejections; on the instances where it rejects the same number, the mean and largest excess of its carbon estimate over the solver's placement and over the solver's lower bound, in percent.

## Part 3: cross-check with LEAF

### The other simulator

LEAF (Wiesner and Thamsen, ICFEC 2021), release 0.4.2 from PyPI (`leafsim`), the latest release. It builds on SimPy and networkx and was written separately from verdhop. It models energy, not carbon, so the comparison is in joules. Carbon in verdhop is this energy times PUE and carbon intensity, which the unit tests check against values computed by hand (tests/test_core.py). LEAF is installed through a new optional group, `pip install -e .[verify]`, so verdhop itself does not depend on it.

### Scenario

The five edge sites of the slot accuracy study, each with one host of 32 cores, and no cloud regions. LEAF's node power model is linear, so both simulators use a linear power curve between the idle and full-load power of the edge host in inputs/specpower-curves.csv (230 W and 420 W). A script writes this two-point curve from that file. Transmission uses verdhop's power model of network energy, 0.03 W per Mbps.

Tasks: for each edge site, a Poisson process at a rate set by the load as in the slot accuracy study, over one hour, with arrival times rounded down to whole seconds. Work is lognormal (median 10 s, sigma 1) rounded up to whole seconds. Each task carries one of the three data sizes of the slot accuracy study, drawn with equal chance. The latency budget is the execution time plus the largest round trip between two edge sites, plus 1 ms, so every edge site can take every task; latency is not what this part tests. Loads 0.3, 0.6 and 0.9 with seeds 0 to 9 give 30 cases. A script writes each case as a task file (source `task-csv`).

### Runs

verdhop's event-level model places the tasks with carbon-greedy, which sends work to peer edge sites and so also uses the network. LEAF then replays the same placement: each placed task takes one compute unit of its node from its start until its end, and each task placed away from home opens a data flow on a direct link from its home node to its node for the length of the task, at a bit rate equal to its data size divided by that length. The link energy per bit equals verdhop's. A power meter on each node and each link measures every second with a delay of 0.5 s. Since every start and end falls on a whole second, the power is constant within each second, and the sum of the measurements times one second equals the integral of power over time.

LEAF counts the idle power of a node at all times, while verdhop's event-level model counts it only while a host is busy. I therefore compare the parts that both define in the same way:

- dynamic energy at each site: verdhop's `dynamic_it_j` against the sum of LEAF's dynamic power measurements
- network energy for each home site: verdhop's transmission energy against LEAF's link energy

I also run verdhop's slotted model with 1 s slots on the same tasks with carbon-greedy. With whole-second times, its placements and its dynamic energy should equal those of the event-level model, and I report whether they do.

### Criterion

The two simulators agree on a case if the dynamic energy of every site and the network energy of every home site differ by no more than 0.1% in relative terms. I report the largest difference found.

## Machine

All runs are on the machine recorded in results/slot-accuracy/machine.csv. Each output file records the platform, processor and library versions (LEAF, SimPy and networkx included for Part 3).

## Outputs

- results/verification/engine-agreement.csv: one row per pair of runs in Part 1
- results/verification/bound-check.csv: one row per instance and policy in Part 2, with the solver's results
- results/verification/leaf-check.csv: one row per case and site in Part 3
- tables made by a script from these files, as in the other two studies

## Changes

26 December 2026, before any run of this study. In Part 3, each data flow in LEAF now lasts one second from the start of its task, at a bit rate equal to the task's data size in bits, instead of lasting the whole task at its data size divided by the task length. The energy of a flow is the same either way: its data size in bits times the energy per bit. The reason is a fault I met when testing the script on a seed outside the study (seed 99): LEAF stopped with an error when it released a flow's bandwidth, because adding and removing bit rates that are not whole numbers left a rounding remainder of a few billionths of a bit per second on a link. Whole-number bit rates add and subtract exactly.
