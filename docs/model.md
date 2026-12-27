# The model

This page describes what verdhop computes. Each part names the module that holds it.

## Sites, regions and tasks

A scenario has a list of sites (`verdhop.engine.Site`). Each site has a role (edge or cloud), a carbon-intensity region, a host type, a PUE and a fleet: a fixed number of hosts, or none for a site sized on demand. Only edge sites can be a task's home.

A task (`verdhop.engine.Tasks`) has an arrival time, a home site, an execution time on the reference core (`work_s`), an input size in bytes and a latency budget in milliseconds. At site s the task runs for `work_s / speed_s` seconds, where `speed_s` is the core speed of the site's host type relative to the reference host type (see [scenario-file.md](scenario-file.md)).

A task runs on one core and is never split, paused, queued or moved once placed. Tasks are placed one at a time in arrival order. A task that no site can take is rejected.

## The latency rule

A task from home site h meets its budget at site s if

```
rtt_ms[h, s] + 1000 x work_s / speed_s <= budget_ms
```

where `rtt_ms[h, s]` is the round-trip time from the latency file. Running at the home site costs `rtt_ms[h, h]`, which is usually 0. Network delay beyond the round trip, such as the time to send the input, is not modelled.

## Two models of capacity and time

Verdhop has two models. Both use the same sites, tasks, latency rule, power curves and carbon intensity; they differ in how time and capacity are counted.

### Slotted model

`verdhop.engine` and its compiled copy `verdhop.fast`. Time is cut into slots of `slot_s` seconds, and an hour holds a whole number of slots.

- A site with `n` installed hosts of `c` cores has a capacity of `n x c x slot_s` core-seconds in every slot. A site sized on demand has no limit.
- A task that arrives in slot t starts at the beginning of slot t. It uses `slot_s` core-seconds in each slot it fills and the remainder in its last slot. A task of 150 s in 60 s slots uses 60, 60 and 30 core-seconds in slots t, t+1 and t+2.
- A site can take a task if every slot the task would use has room for it. The ledger `World.used[site, slot]` holds the core-seconds placed so far.

The slotted model needs no event queue and runs fast. Its counting of capacity and energy by slot is an approximation of the event-level model; `studies/slot-accuracy/` measures how far the two differ.

### Event-level model

`verdhop.events`. Each task runs from its exact arrival time until it ends.

- A bounded site can take a task only if fewer tasks are running there at the arrival instant than it has cores. A task that ends exactly at that instant has freed its core.
- Power is constant between events: a task starting, a task ending, or the carbon-intensity hour changing. Energy is power times the length of each interval, with no averaging over a slot.

This module shares only the input classes with the slotted engine. Its placement loop, capacity rule and accounting are written separately, so that it can serve as a reference for the slotted model. The drift-plus-penalty policy has no event-level form, because it keeps queues per slot.

## Host power

`verdhop.power`. A host type has a power curve: average power at load points from 0 to 100 %, as SPECpower_ssj2008 reports them. Power between two points is linear.

Hosts are consolidated. At a site with load L (busy core-seconds in a slot, or busy cores at an instant) on hosts of capacity C, `ceil(L / C)` hosts are on and share the load evenly, so each runs at utilisation `u = L / (hosts on x C)`. The energy over a slot or an interval of length dt is

```
dynamic IT energy = hosts on x (P(u) - P(0)) x dt
idle IT energy    = hosts on x P(0) x dt
```

where P(0) is the idle power of the host type.

## Facility and carbon

`verdhop.engine.account` for the slotted model, `verdhop.events.account_events` for the event-level model.

The energy at a site is its IT energy multiplied by its PUE. Carbon in grams is that energy in kWh times the carbon intensity of the site's region, in grams of CO2 per kWh, for the hour in which the energy is used.

## Network energy

`verdhop.network`. A task that runs away from its home site moves its input once. This uses `bytes x J per byte` of energy, charged to the home site, at the carbon intensity of the home region in the hour of the task's arrival. A task that runs at its home site moves nothing. The three models of joules per byte are listed under `[network]` in [scenario-file.md](scenario-file.md).

## Three accounting bases

Each run reports carbon on three bases. All three include the network energy.

| Output | Counts |
|---|---|
| `carbon_dynamic_g` | dynamic energy of the hosts, with PUE |
| `carbon_attributed_g` | dynamic energy plus the idle energy of the hosts that are on; a host with no load is off |
| `carbon_attributed_edge_always_on_g` | dynamic energy plus the idle energy of every installed edge host for the whole carbon window; sites sized on demand count as in `carbon_attributed_g` |

The bases bracket the cost of idle power. The first leaves it out. The second charges it only while hosts carry load, as if hosts were switched off the moment they empty. The third treats the edge fleet as always on, so that the idle energy of the edge sites depends on their fleet size and not on the policy.

`carbon_transmission_g` reports the network part alone. Both accounting functions also return one row per site, with its dynamic and idle IT energy, their carbon and the energy of the inputs sent from it; the slotted rows add core-seconds and mean utilisation. `verdhop run` adds the shares of tasks run at their home site, at another edge site and in a cloud region.

`verdhop.engine.by_home` splits the dynamic carbon of a slotted run by home site. A site's dynamic carbon in a slot is shared among the tasks running there in proportion to their core-seconds in that slot, so the rows add up to the run's dynamic carbon.

## The carbon estimate

Policies and the exact solver do not see the accounting above, which depends on all tasks together. They see a linear estimate for one task at one site (`World.carbon_estimate`):

```
estimate(s) = (work_s / speed_s) x m_s x PUE_s x CI(region of s, arrival hour) / 3.6e6
            + [s is not the home site] x bytes x J per byte x CI(home region, arrival hour) / 3.6e6
```

where `m_s = (P(100 %) - P(0)) / cores` is the average dynamic power of one busy core of the site's host type. The estimate leaves out idle power and the curvature of the power curve.

## What is not modelled

- Queueing: a task that finds no free capacity within its budget is rejected, not delayed.
- Data transfer time, bandwidth limits and network congestion.
- Cold starts, memory and storage.
- Embodied carbon of hosts and network equipment.
- Failures of sites or links.
