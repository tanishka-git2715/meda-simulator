# Results summary

All numbers are from `experiments.py`; feasible = every droplet can still reach its goal when alone (no method can succeed otherwise). Paired columns use only trials where every listed method succeeded.

## Main comparison

1140 fault scenarios (1139 feasible); chips 30x30 and 60x60; 4-12 droplets; random and assay-like traffic; faults injected mid-route on a droplet's future path.

### Fault: one 2x2 cluster (paired columns over 487 trials)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 570 | 98.9 | 0 | 32.6 | 190.0 | 1.38 | 99.0 | 1.13 | 2.99 |
| Global reroute | 570 | 94.2 | 0 | 163.8 | 1096.5 | 3.18 | 71.7 | 1.04 | 3.85 |
| Naive (A0 only) | 570 | 94.0 | 0 | 30.8 | 161.3 | 1.28 | 100.0 | 1.13 | 2.99 |
| Fixed window | 570 | 91.9 | 0 | 82.9 | 459.1 | 2.48 | 80.6 | 0.98 | 3.33 |
| LNS-style | 570 | 94.2 | 0 | 116.5 | 614.5 | 2.27 | 82.7 | 0.81 | 3.09 |

### Fault: three 3x3 clusters (paired columns over 388 trials)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 569 | 94.7 | 0 | 127.0 | 1168.2 | 3.54 | 96.2 | 2.99 | 8.92 |
| Global reroute | 569 | 89.6 | 0 | 229.2 | 1332.5 | 4.78 | 65.8 | 2.36 | 8.20 |
| Naive (A0 only) | 569 | 77.3 | 0 | 86.8 | 366.2 | 3.18 | 100.0 | 2.99 | 8.92 |
| Fixed window | 569 | 84.7 | 0 | 188.9 | 975.8 | 4.63 | 67.5 | 2.37 | 8.32 |
| LNS-style | 569 | 78.6 | 0 | 204.2 | 1368.0 | 4.28 | 71.7 | 2.29 | 8.02 |

### By number of droplets

| Fault | Droplets | Success ladder % | Success global % | Success naive % | Median ms ladder | Median ms global |
| --- | --- | --- | --- | --- | --- | --- |
| multi3x3 | 4 | 99 | 98 | 94 | 62.3 | 87.3 |
| multi3x3 | 6 | 99 | 98 | 90 | 104.9 | 141.8 |
| multi3x3 | 8 | 99 | 93 | 71 | 137.1 | 264.9 |
| multi3x3 | 10 | 89 | 76 | 65 | 215.8 | 458.8 |
| multi3x3 | 12 | 84 | 80 | 63 | 372.3 | 869.4 |
| single2x2 | 4 | 100 | 99 | 99 | 23.9 | 64.0 |
| single2x2 | 6 | 100 | 98 | 99 | 25.9 | 107.2 |
| single2x2 | 8 | 99 | 97 | 92 | 29.9 | 210.5 |
| single2x2 | 10 | 98 | 89 | 91 | 41.1 | 368.0 |
| single2x2 | 12 | 97 | 86 | 87 | 60.4 | 772.2 |

### Ladder level that resolved the fault (% of feasible trials)

| fault | failed | L1 | L2 | L3 | L4 |
| --- | --- | --- | --- | --- | --- |
| multi3x3 | 5.3 | 85.1 | 5.6 | 1.4 | 2.6 |
| single2x2 | 5.6 | 90.5 | 2.8 | 1.1 | 0.0 |

## Scaling with chip size (8 droplets)

| N | Method | Success % | Median ms | Droplets replanned |
| --- | --- | --- | --- | --- |
| 30 | global | 90.0 | 19.0 | 4.17 |
| 30 | ladder | 95.0 | 4.9 | 2.63 |
| 30 | naive | 75.0 | 3.0 | 2.17 |
| 60 | global | 100.0 | 47.1 | 3.72 |
| 60 | ladder | 100.0 | 15.8 | 2.33 |
| 60 | naive | 95.0 | 15.7 | 2.26 |
| 90 | global | 95.0 | 135.2 | 3.39 |
| 90 | ladder | 100.0 | 32.5 | 2.33 |
| 90 | naive | 100.0 | 36.2 | 2.33 |
| 120 | global | 100.0 | 256.5 | 3.12 |
| 120 | ladder | 100.0 | 73.1 | 2.17 |
| 120 | naive | 100.0 | 61.0 | 2.17 |

## Ablation (three 3x3 clusters; 30x30/10 and 60x60/12 droplets; paired over 75)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 100 | 88.0 | 0 | 245.9 | 1847.1 | 4.42 | 90.3 | 3.33 | 14.52 |
| Ladder w/o closure | 100 | 87.0 | 0 | 276.2 | 1672.9 | 4.47 | 89.8 | 2.69 | 13.99 |
| Ladder w/o window | 100 | 86.0 | 0 | 281.2 | 1654.1 | 4.36 | 91.3 | 3.00 | 14.03 |
| L1 then global | 100 | 83.0 | 0 | 281.3 | 1456.0 | 4.49 | 90.0 | 3.07 | 14.44 |
| Centre-MC detection | 100 | 87.0 | 46 | 171.7 | 1414.6 | 3.51 | 93.5 | 3.15 | 12.27 |
| Global reroute | 100 | 80.0 | 0 | 536.4 | 1523.4 | 6.83 | 56.9 | 2.83 | 15.84 |

Centre-MC detection misses droplets that only clip the fault with their edge; those droplets keep a route over a dead MC, which the validator then rejects (Invalid plans).

## Detection latency (60x60, 10 droplets, one 2x2 cluster)

| Latency | Method | Success % | Stuck droplets | Spacing violations | Merge rate | Droplets replanned |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | global | 95.0 | 0.0 | 0.0 | 0.0 | 3.16 |
| 0 | ladder | 100.0 | 0.0 | 0.0 | 0.0 | 1.35 |
| 1 | global | 95.0 | 0.2 | 0.0 | 0.0 | 3.11 |
| 1 | ladder | 95.0 | 0.2 | 0.0 | 0.0 | 1.34 |
| 2 | global | 97.5 | 0.3 | 0.05 | 0.0 | 3.05 |
| 2 | ladder | 97.5 | 0.3 | 0.05 | 0.0 | 1.36 |
| 3 | global | 92.5 | 0.3 | 0.1 | 0.05 | 2.86 |
| 3 | ladder | 95.0 | 0.3 | 0.1 | 0.05 | 1.34 |

## Faults at random locations (three 3x3 clusters)

How often a random-location fault touches no planned route at all. Local repair then does nothing, whereas a reroute-on-every-fault policy would replan the whole chip.

| N | Trials | Faults needing no repair % | Mean affected droplets |
| --- | --- | --- | --- |
| 30.0 | 50.0 | 0.0 | 2.12 |
| 60.0 | 50.0 | 34.0 | 1.18 |
