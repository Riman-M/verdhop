# Example E1: a case you can check by hand

Five tasks, two edge sites and one cloud region over two hours. Every number that verdhop reports for this case can be worked out with a calculator, and `tests/test_examples.py` checks verdhop against the calculation below.

## Run it

```
verdhop check examples/e1-hand-checked/scenario.toml
verdhop run examples/e1-hand-checked/scenario.toml --policy carbon-greedy --out data/examples/e1-results.csv
```

The results file goes to `data/examples/`, which Git ignores, so a run leaves nothing to commit.

## Inputs

| File | Holds | Source |
|---|---|---|
| `hosts/host-types.csv`, `hosts/curves.csv` | one host type, 32 cores, 230 W idle and 420 W at full load, linear between | the edge host of `inputs/` (SPECpower result power_ssj2008-20240716-01419), reduced to its 0 % and 100 % points |
| `rtt.csv` | round-trip times between the three sites | `results/slot-accuracy/site-rtt.csv`: Berlin, Stockholm and Azure Sweden Central |
| `carbon.csv` | carbon intensity of Germany and Sweden for 00:00 and 01:00 UTC on 5 July 2021 | CarbonCast lifecycle files (commit 12d6989), column `carbon_intensity` |
| `tasks.csv` | the five tasks | written for this example |

The three sites are edge-DE (Germany, PUE 1.56, one host), edge-SE (Sweden, PUE 1.56, one host) and cloud-SE (Sweden, PUE 1.172, hosts switched on as needed). To keep the arithmetic short, the cloud region uses the same linear host as the edge sites, so every core has the same speed. Slots are 60 s long. Network energy follows the power model, 0.03 W per Mbps, which is 2.4e-7 J per byte.

Constants used below:

- one busy core adds (420 - 230) / 32 = 5.9375 W
- 1 kWh = 3.6e6 J
- carbon intensity, g per kWh: Germany 389.93 (hour 0) and 408.68 (hour 1); Sweden 35.47 (hour 0) and 35.63 (hour 1)

## The tasks and where carbon-greedy places them

Carbon-greedy sends a task to the feasible site with the least carbon estimate: execution time x 5.9375 W x PUE x carbon intensity of the site, plus, for a task sent away from home, bytes x 2.4e-7 J x carbon intensity of the home site. A site is feasible if round-trip time plus execution time fits the task's budget and the site has room.

| Task | Arrives (s) | Home | Work (s) | Bytes | Budget (ms) | Feasible sites | Chosen |
|---|---|---|---|---|---|---|---|
| A | 0 | edge-DE | 120 | 1,000 | 120,010 | edge-DE only | edge-DE |
| B | 30 | edge-DE | 60 | 150,528 | 61,000 | all three | cloud-SE |
| D | 60 | edge-SE | 45 | 1,000 | 45,005 | edge-SE only | edge-SE |
| E | 600 | edge-DE | 20 | 6,220,800 | 20,021 | edge-DE, edge-SE | edge-SE |
| C | 3,590 | edge-SE | 90 | 1,000 | 91,000 | edge-SE, cloud-SE | cloud-SE |

The estimates behind the three choices, in grams:

- B: edge-DE 60 x 5.9375 x 1.56 x 389.93 / 3.6e6 = 0.06020; edge-SE 60 x 5.9375 x 1.56 x 35.47 / 3.6e6 + 150528 x 2.4e-7 x 389.93 / 3.6e6 = 0.005480; cloud-SE 60 x 5.9375 x 1.172 x 35.47 / 3.6e6 + the same network term = 0.004118
- E: edge-DE 20 x 5.9375 x 1.56 x 389.93 / 3.6e6 = 0.02007; edge-SE 20 x 5.9375 x 1.56 x 35.47 / 3.6e6 + 6220800 x 2.4e-7 x 389.93 / 3.6e6 = 0.001987
- C: edge-SE 90 x 5.9375 x 1.56 x 35.47 / 3.6e6 = 0.008214; cloud-SE 90 x 5.9375 x 1.172 x 35.47 / 3.6e6 + 1000 x 2.4e-7 x 35.47 / 3.6e6 = 0.006171

## Where the work lands in slots

The slotted model counts a task from the start of its arrival slot, a full 60 s in each slot until its work is used up.

- edge-DE: A in slots 0 and 1, 60 core-seconds each (hour 0)
- edge-SE: D in slot 1, 45 core-seconds; E in slot 10, 20 core-seconds (both hour 0)
- cloud-SE: B in slot 0, 60 core-seconds; C in slot 59, 60 core-seconds (hour 0), and slot 60, 30 core-seconds (hour 1)

No slot holds more than one host's worth of work, so each busy slot has one active host.

## Carbon on the three bases

With a linear power curve, the dynamic energy of a slot is 5.9375 W times its core-seconds.

Dynamic carbon of the sites:

- edge-DE: 120 x 5.9375 x 1.56 x 389.93 / 3.6e6 = 0.120391 g
- edge-SE: 65 x 5.9375 x 1.56 x 35.47 / 3.6e6 = 0.005932 g
- cloud-SE: (120 x 5.9375 x 35.47 + 30 x 5.9375 x 35.63) x 1.172 / 3.6e6 = 0.010294 g

Network carbon, charged at the home site in the hour of arrival: (150528 x 389.93 + 1000 x 35.47 + 6220800 x 389.93) x 2.4e-7 / 3.6e6 = 0.000166 g

Idle carbon of the active hosts, 230 W for each busy slot of 60 s:

- edge-DE: 2 x 230 x 60 x 1.56 x 389.93 / 3.6e6 = 4.663563 g
- edge-SE: 2 x 230 x 60 x 1.56 x 35.47 / 3.6e6 = 0.424221 g
- cloud-SE: (2 x 230 x 60 x 35.47 + 230 x 60 x 35.63) x 1.172 / 3.6e6 = 0.478783 g

Idle carbon with the edge hosts always on, one host at each edge site for all 120 slots: (60 x 230 x 60 x (389.93 + 408.68) + 60 x 230 x 60 x (35.47 + 35.63)) x 1.56 / 3.6e6 = 312.051948 g

The totals that verdhop reports:

| Basis | Sum | Grams |
|---|---|---|
| Dynamic | dynamic + network | 0.136782 |
| Attributed, hosts off when empty | dynamic + idle of active hosts + network | 5.703350 |
| Attributed, edge always on | dynamic + edge always-on idle + cloud idle + network | 312.667514 |

The edge always-on basis is dominated by the idle power of two edge hosts kept on for two hours, against five tasks that keep them busy for a few minutes. This is why verdhop reports all three bases side by side.
