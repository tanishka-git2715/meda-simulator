# Results summary

All numbers are from `experiments.py`; feasible = every droplet can still reach its goal when alone (no method can succeed otherwise). Paired columns use only trials where every listed method succeeded.

## Main comparison

190 fault scenarios (190 feasible); chips 30x30 and 60x60; 4-12 droplets; random and assay-like traffic; faults injected mid-route on a droplet's future path.

### Fault: one 2x2 cluster (paired columns over 78 trials)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 95 | 100.0 | 0 | 17.0 | 125.5 | 1.29 | 99.4 | 1.36 | 3.15 |
| Global reroute | 95 | 92.6 | 0 | 120.5 | 732.1 | 2.99 | 74.1 | 1.18 | 3.28 |
| Naive (A0 only) | 95 | 92.6 | 0 | 16.6 | 104.0 | 1.20 | 100.0 | 1.36 | 3.15 |
| Fixed window | 95 | 90.5 | 0 | 52.3 | 328.7 | 2.41 | 80.8 | 0.54 | 1.99 |
| LNS-style | 95 | 93.7 | 0 | 72.6 | 393.5 | 2.16 | 83.3 | 0.85 | 2.42 |

### Fault: three 3x3 clusters (paired columns over 63 trials)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 95 | 96.8 | 0 | 72.5 | 621.6 | 3.53 | 94.8 | 2.63 | 7.35 |
| Global reroute | 95 | 88.4 | 0 | 151.9 | 768.9 | 4.62 | 68.6 | 2.10 | 6.40 |
| Naive (A0 only) | 95 | 75.8 | 0 | 50.6 | 244.1 | 3.06 | 100.0 | 2.63 | 7.35 |
| Fixed window | 95 | 85.3 | 0 | 133.3 | 650.8 | 4.52 | 69.4 | 2.10 | 6.40 |
| LNS-style | 95 | 74.7 | 0 | 149.0 | 990.3 | 4.00 | 74.7 | 1.89 | 6.24 |

### By number of droplets

| Fault | Droplets | Success ladder % | Success global % | Success naive % | Median ms ladder | Median ms global |
| --- | --- | --- | --- | --- | --- | --- |
| multi3x3 | 4 | 100 | 95 | 90 | 24.2 | 39.1 |
| multi3x3 | 6 | 100 | 95 | 95 | 59.0 | 127.7 |
| multi3x3 | 8 | 100 | 85 | 75 | 68.2 | 225.2 |
| multi3x3 | 10 | 95 | 80 | 60 | 120.3 | 302.3 |
| multi3x3 | 12 | 87 | 87 | 53 | 206.0 | 402.4 |
| single2x2 | 4 | 100 | 95 | 100 | 11.7 | 31.5 |
| single2x2 | 6 | 100 | 95 | 100 | 17.0 | 74.4 |
| single2x2 | 8 | 100 | 90 | 85 | 16.2 | 116.9 |
| single2x2 | 10 | 100 | 95 | 95 | 25.7 | 280.3 |
| single2x2 | 12 | 100 | 87 | 80 | 84.2 | 359.9 |

### Ladder level that resolved the fault (% of feasible trials)

| fault | failed | L1 | L2 | L3 | L4 |
| --- | --- | --- | --- | --- | --- |
| multi3x3 | 3.2 | 83.2 | 10.5 | 2.1 | 1.1 |
| single2x2 | 5.3 | 90.5 | 3.2 | 1.1 | 0.0 |

## Scaling with chip size (8 droplets)

| N | Method | Success % | Median ms | Droplets replanned |
| --- | --- | --- | --- | --- |
| 30 | global | 90.0 | 80.5 | 4.11 |
| 30 | ladder | 100.0 | 23.7 | 3.0 |
| 30 | naive | 80.0 | 19.4 | 3.0 |
| 60 | global | 100.0 | 315.2 | 3.5 |
| 60 | ladder | 100.0 | 110.4 | 2.3 |
| 60 | naive | 90.0 | 76.5 | 2.11 |
| 90 | global | 100.0 | 1083.7 | 3.0 |
| 90 | ladder | 100.0 | 165.4 | 2.3 |
| 90 | naive | 100.0 | 157.7 | 2.3 |
| 120 | global | 100.0 | 1443.6 | 2.6 |
| 120 | ladder | 100.0 | 396.1 | 2.1 |
| 120 | naive | 100.0 | 427.4 | 2.1 |

## Ablation (three 3x3 clusters; 30x30/10 and 60x60/12 droplets; paired over 8)

| Method | Trials | Success % | Invalid plans | Median runtime ms | p90 runtime ms | Droplets replanned | Unaffected routes kept % | Makespan +steps (paired) | Extra moves (paired) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ladder (ours) | 10 | 90.0 | 0 | 187.0 | 992.2 | 4.33 | 87.6 | 2.25 | 9.75 |
| Ladder w/o closure | 10 | 80.0 | 0 | 164.6 | 1298.1 | 5.12 | 78.4 | -2.25 | 10.62 |
| Ladder w/o window | 10 | 80.0 | 0 | 195.8 | 843.2 | 4.00 | 92.3 | 2.25 | 9.75 |
| L1 then global | 10 | 90.0 | 0 | 136.9 | 853.0 | 6.00 | 65.3 | -2.25 | 11.62 |
| Centre-MC detection | 10 | 90.0 | 5 | 112.1 | 390.5 | 3.33 | 89.5 | 2.88 | 8.38 |
| Global reroute | 10 | 80.0 | 0 | 187.6 | 399.8 | 6.38 | 57.6 | -2.12 | 12.50 |

Centre-MC detection misses droplets that only clip the fault with their edge; those droplets keep a route over a dead MC, which the validator then rejects (Invalid plans).

## Detection latency (60x60, 10 droplets, one 2x2 cluster)

| Latency | Method | Success % | Stuck droplets | Spacing violations | Merge rate | Droplets replanned |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | global | 100.0 | 0.0 | 0.0 | 0.0 | 2.2 |
| 0 | ladder | 100.0 | 0.0 | 0.0 | 0.0 | 1.0 |
| 1 | global | 100.0 | 0.0 | 0.0 | 0.0 | 2.2 |
| 1 | ladder | 100.0 | 0.0 | 0.0 | 0.0 | 1.0 |
| 2 | global | 100.0 | 0.2 | 0.0 | 0.0 | 2.2 |
| 2 | ladder | 100.0 | 0.2 | 0.0 | 0.0 | 1.0 |
| 3 | global | 100.0 | 0.2 | 0.0 | 0.0 | 2.2 |
| 3 | ladder | 100.0 | 0.2 | 0.0 | 0.0 | 1.0 |

## Faults at random locations (three 3x3 clusters)

How often a random-location fault touches no planned route at all. Local repair then does nothing, whereas a reroute-on-every-fault policy would replan the whole chip.

| N | Trials | Faults needing no repair % | Mean affected droplets |
| --- | --- | --- | --- |
| 30.0 | 5.0 | 0.0 | 1.8 |
| 60.0 | 5.0 | 20.0 | 1.2 |
