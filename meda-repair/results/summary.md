# Results summary

All numbers are from `experiments.py`; feasible = every droplet can still reach its goal when alone (no method can succeed otherwise). Paired columns use only trials where every listed method succeeded.
The project-specific controls are internal heuristics. The separate foundation suite compares Ladder Repair and global replanning with a MAPF-LNS2-adapted method on matched synthetic MEDA fault scenarios. This is a domain adaptation, not a reproduction of the paper's Moving AI benchmark experiments; its published percentages are not transferred. Elfar et al.'s trained DRL policy and assay instances are not included, and CBS is not implemented.

## Main comparison

1140 fault scenarios (942 feasible); chips 30x30 and 60x60; 4-12 droplets; random and assay-like traffic; faults injected mid-route on a droplet's future path.

### Fault: one 2x2 cluster (paired columns over 429 trials)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 532 | 94.0 | 0 | 30.4 | 404.2 | 1.53 | 99.3 | 1.24 | 3.14 |
| Global reroute | 532 | 89.8 | 0 | 168.6 | 1368.5 | 3.42 | 69.8 | 1.09 | 4.07 |
| Naive (A0 only) | 532 | 89.1 | 0 | 24.7 | 182.0 | 1.45 | 100.0 | 1.24 | 3.14 |
| Fixed window | 532 | 88.2 | 0 | 81.9 | 607.5 | 2.73 | 78.8 | 1.40 | 3.97 |
| LNS-style | 532 | 88.9 | 0 | 100.1 | 852.2 | 2.59 | 80.2 | 1.12 | 3.54 |

### Fault: three 3x3 clusters (paired columns over 274 trials)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 410 | 82.0 | 0 | 141.1 | 1777.7 | 3.49 | 98.4 | 2.56 | 9.73 |
| Global reroute | 410 | 80.0 | 0 | 219.0 | 2087.1 | 4.89 | 63.4 | 2.34 | 9.51 |
| Naive (A0 only) | 410 | 73.2 | 0 | 81.1 | 507.6 | 3.34 | 100.0 | 2.56 | 9.73 |
| Fixed window | 410 | 76.1 | 0 | 154.9 | 1255.0 | 4.78 | 65.1 | 2.34 | 9.25 |
| LNS-style | 410 | 70.2 | 0 | 184.3 | 1982.0 | 4.44 | 69.0 | 2.07 | 9.44 |

### By number of droplets

| Fault | Droplets | Success ladder % | Success global % | Success naive % | Median ms ladder | Median ms global |
| --- | --- | --- | --- | --- | --- | --- |
| multi3x3 | 4 | 89 | 89 | 89 | 53.7 | 64.8 |
| multi3x3 | 6 | 90 | 89 | 83 | 93.6 | 138.2 |
| multi3x3 | 8 | 80 | 79 | 66 | 192.7 | 254.2 |
| multi3x3 | 10 | 76 | 71 | 62 | 308.1 | 521.0 |
| multi3x3 | 12 | 72 | 68 | 63 | 531.7 | 1101.2 |
| single2x2 | 4 | 95 | 95 | 94 | 22.4 | 54.2 |
| single2x2 | 6 | 96 | 95 | 92 | 22.6 | 91.9 |
| single2x2 | 8 | 93 | 89 | 88 | 25.3 | 168.1 |
| single2x2 | 10 | 92 | 85 | 85 | 47.7 | 346.7 |
| single2x2 | 12 | 95 | 83 | 87 | 58.7 | 731.5 |

### Ladder level that resolved the fault (% of feasible trials)

| fault | failed | L1 | L2 | L3 | L4 |
| --- | --- | --- | --- | --- | --- |
| multi3x3 | 18.0 | 77.6 | 2.7 | 1.0 | 0.7 |
| single2x2 | 6.0 | 91.0 | 2.3 | 0.6 | 0.2 |

## Foundation-paper baseline: MAPF-LNS2 adaptation

1140 matched fault scenarios (942 feasible), using the same seeds, initial plans, fault locations, and MEDA validator for all methods.
The adapter uses conflict-focused large-neighborhood replanning followed by sum-of-costs improvement with prioritized planning. It is not the paper's original MAPF benchmark implementation.
Three invalid MAPF-LNS2 plans found during validation were rerun with the corrected validator and recorded as failures; the remaining trials were not rerun after the fix.

### one 2x2 cluster (paired successful trials: 474)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 532 | 94.0 | 0 | 63.2 | 1015.8 | 1.53 | 99.3 | 1.58 | 3.67 |
| Global reroute | 532 | 89.8 | 0 | 365.2 | 2846.1 | 3.42 | 69.8 | 1.45 | 4.55 |
| MAPF-LNS2 adapted | 532 | 93.2 | 0 | 3073.3 | 12810.1 | 3.24 | 71.9 | 1.27 | -0.13 |

### three 3x3 clusters (paired successful trials: 324)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 410 | 82.0 | 0 | 309.3 | 4233.0 | 3.49 | 98.4 | 3.56 | 11.67 |
| Global reroute | 410 | 80.0 | 0 | 480.6 | 4059.1 | 4.89 | 63.4 | 3.30 | 11.28 |
| MAPF-LNS2 adapted | 410 | 83.9 | 0 | 4028.3 | 15321.7 | 4.66 | 70.7 | 3.46 | 5.76 |

## Scaling with chip size (8 droplets)

| N | Method | Success % | Median ms | Droplets replanned |
| --- | --- | --- | --- | --- |
| 30 | global | 78.3 | 107.2 | 5.14 |
| 30 | ladder | 82.6 | 38.4 | 2.24 |
| 30 | naive | 67.4 | 14.0 | 1.87 |
| 60 | global | 90.7 | 262.5 | 3.96 |
| 60 | ladder | 90.7 | 80.4 | 2.49 |
| 60 | naive | 85.2 | 64.9 | 2.39 |
| 90 | global | 94.4 | 631.9 | 3.25 |
| 90 | ladder | 94.4 | 125.6 | 2.04 |
| 90 | naive | 94.4 | 117.8 | 2.04 |
| 120 | global | 96.3 | 815.2 | 2.5 |
| 120 | ladder | 96.3 | 217.6 | 1.96 |
| 120 | naive | 96.3 | 217.2 | 1.96 |

## Ablation (three 3x3 clusters; 30x30/10 and 60x60/12 droplets; paired over 33)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 42 | 83.3 | 0 | 352.3 | 1114.8 | 4.26 | 97.4 | 6.15 | 17.03 |
| Ladder w/o closure | 42 | 83.3 | 0 | 349.1 | 1230.3 | 4.34 | 96.0 | 5.48 | 15.52 |
| Ladder w/o window | 42 | 83.3 | 0 | 310.3 | 1693.1 | 4.23 | 97.8 | 6.45 | 16.73 |
| L1 then global | 42 | 83.3 | 0 | 341.4 | 1239.4 | 4.37 | 95.3 | 5.48 | 15.27 |
| Centre-MC detection | 42 | 92.9 | 27 | 161.1 | 710.8 | 3.03 | 97.1 | 4.97 | 13.12 |
| Global reroute | 42 | 78.6 | 0 | 644.9 | 2865.6 | 6.76 | 60.8 | 7.70 | 22.58 |

Centre-MC detection misses droplets that only clip the fault with their edge; those droplets keep a route over a dead MC, which the validator then rejects (Invalid plans).

## Detection latency (60x60, 10 droplets, one 2x2 cluster)

| Latency | Method | Success % | Stuck droplets | Spacing violations | Merge rate | Droplets replanned |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | global | 96.3 | 0.0 | 0.0 | 0.0 | 3.04 |
| 0 | ladder | 96.3 | 0.0 | 0.0 | 0.0 | 1.46 |
| 1 | global | 93.1 | 0.1 | 0.0 | 0.0 | 3.0 |
| 1 | ladder | 96.6 | 0.1 | 0.0 | 0.0 | 1.39 |
| 2 | global | 96.7 | 0.23 | 0.03 | 0.0 | 2.79 |
| 2 | ladder | 96.7 | 0.23 | 0.03 | 0.0 | 1.45 |
| 3 | global | 96.7 | 0.3 | 0.1 | 0.03 | 2.69 |
| 3 | ladder | 96.7 | 0.3 | 0.1 | 0.03 | 1.38 |

## Faults at random locations (three 3x3 clusters)

How often a random-location fault touches no planned route at all. Local repair then does nothing, whereas a reroute-on-every-fault policy would replan the whole chip.

| N | Trials | Faults needing no repair % | Mean affected droplets |
| --- | --- | --- | --- |
| 30.0 | 30.0 | 0.0 | 2.47 |
| 60.0 | 30.0 | 16.7 | 1.4 |
