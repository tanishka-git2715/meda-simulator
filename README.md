## 1. Project purpose

This project is a **MEDA digital microfluidic biochip fault-tolerance simulator**.

MEDA stands for Microelectrode-dot Array. The system:

- Represents a rectangular electrode grid.
- Moves rectangular droplets over that grid.
- Prevents droplets from overlapping or becoming too close.
- Allows sudden electrode failures.
- Repairs routes while the simulation is already in progress.
- Compares several route-repair strategies.

The proposed contribution is the **ladder repair algorithm**. It starts by repairing only directly affected droplets, then gradually expands the repair scope only when necessary.

The implementation is in `meda-repair`.

---

## 2. Technologies used

### Core language

- Python 3.10 or newer
- Python 3.13 was used for the environment in which it was tested

### Scientific and visualization libraries

- **NumPy** — grid arrays, integral occupancy masks, and vectorized calculations
- **Pandas** — experiment CSV loading and result aggregation
- **Matplotlib** — plots and the demo visualization
- **Pytest** — correctness tests

### Python facilities

- `multiprocessing.Pool` — parallel experiment execution
- `argparse` — command-line options
- `dataclasses` — droplet, fault, repair, and path structures
- `heapq` — A* priority queue
- `random` — reproducible synthetic instance generation
- `csv` — benchmark result export
- `time` / `time.perf_counter` — runtime measurement

No database, web framework, GPU library, or external routing engine is used.

---

## 3. Simulated MEDA environment

The core chip model is implemented in `model.py`.

### Chip

- Rectangular `W × H` electrode grid
- Every grid point represents one microelectrode
- Supported chip sizes include 30×30, 60×60, 90×90, and 120×120
- The 30×30 and 60×60 sizes are used by the main benchmark suite

### Droplets

A droplet contains:

- An ID
- Nominal size: 3×3 or 4×4
- A start position
- A goal position
- One or more allowed shapes

A 3×3 or 4×4 droplet can have reshaped variants:

- Nominal square shape
- One elongated shape
- One vertically elongated shape

Reshaping happens in place and is counted as a single time step.

### Movement

Every motion is 8-neighbour movement:

- North
- South
- East
- West
- Four diagonals
- Waiting in place
- Reshaping

Diagonal and cardinal movement, reshaping, and waiting each consume one time step.

### Fluidic spacing

Droplets must maintain at least a one-MC gap.

Two types of collision constraints are checked:

1. **Static spacing**
   - Two droplets cannot occupy overly close footprints at the same time.

2. **Dynamic spacing**
   - Droplets cannot violate spacing during a transition from `t-1` to `t`.

These checks also include expanded footprint rectangles.

---

## 4. Project structure

| Component | File | Responsibility |
|---|---|---|
| Main data model | `model.py` | States, paths, geometry, movement, grid, and makespan |
| Synthetic instances | `instances.py` | Random and assay-like routing scenarios |
| Time occupancy | `occupancy.py` | Reservations for each droplet over time |
| Path planner | `planner.py` | Space-time A* and prioritized planning |
| Fault simulation | `faults.py` | Fault injection, detection latency, and affected droplets |
| Repair methods | `repair.py` | Ladder and all baseline repair algorithms |
| Independent validation | `validate.py` | Independent correctness and collision verification |
| Metrics | `metrics.py` | Success, validity, runtime, and quality metrics |
| Experiment runner | `experiments.py` | Benchmark sweep generation and parallel execution |
| Dedicated benchmark entry | `benchmark.py` | User-friendly benchmark and smoke-run interface |
| Report generator | `analyze.py` | CSV summaries, charts, and Markdown reports |
| Demonstration | `demo.py` | Visual before/after fault-repair image |
| Tests | `test_core.py` | Eight correctness tests |

---

## 5. Instance generation

The instance generator is in `instances.py`.

### Random instances

Random droplets receive:

- Random start positions
- Random sufficiently distant goal positions
- Random 3×3 or 4×4 nominal sizes
- Spatial spacing between droplet starting positions
- Spatial spacing between goal positions

### Assay-like instances

This generator approximates assay routing patterns:

- Droplets start from chip boundaries
- Boundary points represent reservoirs
- Interior grid points represent module sites
- Example module sites include mixing or detection locations
- Multiple droplets travel between boundary and interior positions

These are **synthetic approximations**, not the exact published COVID-PCR or COVID-RAT routing jobs.

The project can later use real benchmark jobs if their start, goal, and droplet shapes are represented using the existing `Droplet` and `Instance` structures.

---

## 6. Initial planning

The initial plan is generated using prioritized space-time planning.

A droplet is planned from its start state to its goal:

- Moves in an 8-neighbour grid
- Reshapes in place
- Respects earlier droplets’ reservations
- Uses a planning horizon
- Retries different priority orders if the initial order fails

The global initial route is therefore one valid but not necessarily optimal prioritized plan.

The planning algorithm is in `planner.py`.

---

## 7. Fault simulation

Fault behavior is implemented in `faults.py`.

### Fault types

- One 2×2 dead cluster
- Three 3×3 dead clusters
- Mid-route faults
- Random faults that may not intersect any planned route

### Fault injection modes

**On-path mode**

The dead electrode cluster is selected from a location on a droplet’s future route.

This makes the benchmark guaranteed to test fault recovery rather than incidental cases.

**Random mode**

The fault is placed anywhere on the chip.

It may affect:

- No droplet
- One droplet
- Several droplets
- A goal position
- A cluster of future routes

### Detection latency

Latency is the number of time steps before the controller recognizes the fault.

During that period:

- Droplets continue following the original route
- If the next footprint would enter a dead area, the droplet becomes stuck
- Spacing violations can occur
- Droplets may merge during the latency window

---

## 8. Affected droplet set

The affected set `A0` includes:

- Droplets that are stuck
- Droplets whose goal overlaps dead electrodes
- Droplets whose remaining planned footprint crosses a dead electrode
- Footprint intersections, not just droplet-centre intersections

For a delayed-detection fault, droplets already occupying dead electrodes are allowed to move away, as long as the rest of their shape remains actuated.

The project deliberately uses full-footprint detection. The ablation results show that centre-only detection can miss edge intersections and generate invalid plans.

---

## 9. Repair algorithms

Repair methods are implemented in `repair.py`.

### Ladder — proposed method

Escalation order:

1. `L1`: Replan `A0` only
2. `L2`: Add blocking droplets found through relaxed-path conflict closure
3. `L3`: Expand to droplets near the fault
4. `L4`: Replan the complete chip

Window radii at L3 are 4, 8, and 16 MCs.

The ladder tries several priority orders at local levels and a larger number of orders at the final global level.

### Global reroute

Replans every droplet from the detection state.

Properties:

- Broad search scope
- Usually high-quality route changes
- Expensive
- Can replan unaffected droplets unnecessarily

### Naive repair

Replans only `A0` using one priority order.

Properties:

- Fast
- Preserves all unaffected routes
- Likely to fail in dense or conflicting situations

### Fixed-window repair

Replans:

- `A0`
- Every droplet whose route passes within eight MCs of the fault

It is a static local approach with no escalation.

### LNS-style repair

- Starts with `A0`
- Randomly adds nearby droplets
- Uses proximity-weighted selection
- Re-samples the repair set ten times
- Does not have a guaranteed global fallback

It approximates a Large Neighbourhood Search strategy.

---

## 10. Path planning engine

The low-level planner is a **space-time A* search**.

The search state is:

```text
(x, y, shape, time)
```

The A* heuristic is based on Chebyshev distance to the goal.

The planner respects:

- Chip boundaries
- Electrodes
- Failed electrodes
- Static spacing
- Dynamic spacing
- Other reserved droplet routes
- Droplet shape transitions
- The horizon limit
- Maximum A* expansions

Single-droplet planning is complete within the configured horizon.

Prioritized planning for a set of droplets is not complete, so the repair system tries multiple priority orders.

The occupancy implementation uses NumPy integral-image masks to calculate whether each possible footprint is clear.

---

## 11. Independent validation

`validate.py` does not reuse the planner's feasibility logic.

It independently verifies:

- Final positions
- Boundaries
- Legal motion
- Wait actions
- Shape transitions
- Dead electrodes
- Droplet spacing
- Static collisions
- Dynamic collisions
- Time-indexed parking
- Goal relocation

A plan is invalid if it reaches the goal but violates any route constraint.

---

## 12. Metrics measured

`metrics.py` produces:

### Success metrics

- `success`
- `valid`
- `level`
- `repair_set`
- `replanned`
- `replanned_frac`

### Fault metrics

- `n_affected`
- `n_stuck`
- `goal_moved`
- `latency_violations`
- `merged_during_latency`

### Performance metrics

- `runtime_ms`
- `planner_calls`
- `expansions`
- `attempts`

### Route-quality metrics

- `preserved_unaffected`
- `makespan_delta`
- `soc_delta`
- `extra_moves`

**Makespan** is the final completion time of the entire plan.

**Sum-of-costs** is the sum of each droplet’s arrival time.

**Extra moves** counts additional movement actions relative to the original route.

---

## 13. Existing benchmark suites

The experiments are launched through `experiments.py`.

### Main benchmark

Compares:

- Ladder
- Global reroute
- Naive repair
- Fixed window
- LNS

It varies:

- Chip sizes: 30×30 and 60×60
- Traffic: random and assay-like
- Droplets: 4, 6, 8, 10, and 12
- Faults: one 2×2 cluster or three 3×3 clusters
- Detection latency: zero

Total size:

- 1,140 fault scenarios
- 1,139 feasible scenarios
- 570 trials per major fault category
- Five repair methods in the CSV

### Scaling benchmark

Compares ladder, global, and naive repair on:

- 30×30
- 60×60
- 90×90
- 120×120

All scaling cases contain eight droplets.

### Ablation benchmark

Tests:

- Ladder with normal behavior
- Ladder without conflict closure
- Ladder without growing window
- Ladder with L1 and global fallback
- Ladder with centre-only fault detection
- Normal global reroute

It uses dense 30×30 and 60×60 instances.

### Latency benchmark

Tests detection delays of:

- 0 cycles
- 1 cycle
- 2 cycles
- 3 cycles

It records stuck droplets and spacing violations.

### Random-fault benchmark

Places faults without requiring them to intersect a route.

This is used to measure:

- How often no repair is needed
- Mean affected-droplet count
- Wasteful rerouting by global strategies

---

## 14. Newly added benchmark entry point

`benchmark.py` provides a cleaner interface:

```bash
python benchmark.py --list
python benchmark.py --suite smoke --trials 3
python benchmark.py --suite main --trials 30 --workers 4
python benchmark.py --suite all --trials 10
```

### Smoke benchmark

The smoke suite provides a fast test with:

- 30×30, six droplets, one 2×2 fault
- 60×60, ten droplets, three 3×3 faults
- Ladder, global, and naive methods

The sample output was written to `smoke.csv`.

---

## 15. Main benchmark outcomes

The summarized outcomes are in `summary.md`.

### One 2×2 fault cluster

| Method | Success | Median runtime | Replanned droplets | Unaffected routes kept |
|---|---:|---:|---:|---:|
| Ladder | 98.9% | 32.6 ms | 1.38 | 99.0% |
| Global | 94.2% | 163.8 ms | 3.18 | 71.7% |
| Naive | 94.0% | 30.8 ms | 1.28 | 100.0% |
| Fixed window | 91.9% | 82.9 ms | 2.48 | 80.6% |
| LNS | 94.2% | 116.5 ms | 2.27 | 82.7% |

The ladder is considerably faster than global rerouting and more successful than all baselines in this category.

### Three 3×3 fault clusters

| Method | Success | Median runtime | Replanned droplets | Unaffected routes kept |
|---|---:|---:|---:|---:|
| Ladder | 94.7% | 127.0 ms | 3.54 | 96.2% |
| Global | 89.6% | 229.2 ms | 4.78 | 65.8% |
| Naive | 77.3% | 86.8 ms | 3.18 | 100.0% |
| Fixed window | 84.7% | 188.9 ms | 4.63 | 67.5% |
| LNS | 78.6% | 204.2 ms | 4.28 | 71.7% |

The ladder's advantage is largest in dense, multi-fault cases.

### Ladder resolution levels

For one 2×2 cluster:

- L1: 90.5%
- L2: 2.8%
- L3: 1.1%
- L4: 0.0%
- Failed: 5.6%

For three 3×3 clusters:

- L1: 85.1%
- L2: 5.6%
- L3: 1.4%
- L4: 2.6%
- Failed: 5.3%

This shows most faults are resolved at L1. Escalation still recovers a meaningful subset that naive repair misses.

---

## 16. Scaling outcomes

The generated scaling summary reports:

| Chip size | Ladder success | Ladder median runtime | Global success | Global median runtime |
|---|---:|---:|---:|---:|
| 30×30 | 95.0% | 4.9 ms | 90.0% | 19.0 ms |
| 60×60 | 100.0% | 15.8 ms | 100.0% | 47.1 ms |
| 90×90 | 100.0% | 32.5 ms | 95.0% | 135.2 ms |
| 120×120 | 100.0% | 73.1 ms | 100.0% | 256.5 ms |

Observed behavior:

- Ladder runtime grows with chip size.
- Ladder remains substantially faster than global rerouting.
- Replanned-droplet count does not necessarily grow with chip size.

---

## 17. Ablation outcomes

The results show:

- Ladder: 88% success
- No closure: 87%
- No window: 86%
- L1 then global: 83%
- Centre-MC detection: 87% success but 46 invalid plans
- Global: 80%

Important conclusions:

- Closure and window expansion provide smaller gains than L1 itself.
- They are still helpful in dense cases.
- L1→global remains effective but is less adaptive.
- Full-footprint detection is necessary.
- Centre-only detection looks successful in the success counter but is wrong because it misses edge intersections.

---

## 18. Latency outcomes

For 60×60 chips with ten droplets:

- At latency 0, ladder succeeds in 100% of trials.
- At latency 1–2, ladder remains at 95–97.5%.
- At latency 3, ladder succeeds in 95%.
- Stuck-droplet counts rise to approximately 0.3 per trial.
- Global rerouting has similar or slightly lower success under some latency settings.
- Spacing violations and merge observations appear at latency 2–3.

The controller is resilient to moderate latency, but it becomes more difficult to repair a stale original route as detection is delayed.

---

## 19. Random-fault outcomes

For 30×30 chips:

- 0% of random faults affected no route

For 60×60 chips:

- 34% of random faults affected no route
- The mean affected set was 1.18 droplets

This demonstrates that global rerouting is wasteful when faults occur outside planned droplet routes.

---

## 20. Visualization and reporting

Running `analyze.py` produces:

- Main success versus droplet-count chart
- Replanned-droplet chart
- Runtime chart
- Route-preservation chart
- Ladder-level distribution chart
- Chip-size scaling chart
- Detection-latency chart
- Markdown summary
- CSV summary tables

The demo in `demo.py` creates `demo_repair.png`.

The demo distinguishes:

- Dead electrodes
- Affected set `A0`
- Changed routes
- Preserved routes
- Ladder repair level
- Global reroute behavior

---

## 21. Testing status

The project has eight correctness tests in `test_core.py`.

They cover:

- Single-droplet straight routing
- Blocked-cell avoidance
- Static and dynamic spacing
- Collision detection
- Valid plans for every repair method
- Ladder never being worse than naive repair in tested cases
- Preservation of unaffected routes
- Presence and coverage of benchmark suites

The most recent test run reported:

```text
8 passed
```

The smoke benchmark produced six valid benchmark rows.

---

## 22. Key project conclusion

The implementation demonstrates that route repair should not always replanning the entire chip.

The ladder approach:

- Repairs only directly affected routes first
- Preserves over 96–99% of unaffected routes
- Is faster than global rerouting
- Has better success than global rerouting in dense/multi-fault cases
- Escalates gradually rather than immediately planning everything
- Performs especially well for sparse faults
- Suffers from makespan cost when preserving local routes

The main trade-off is:

> The ladder produces better route locality and lower runtime, while global rerouting can sometimes obtain a shorter overall schedule.

---

## 23. Limitations

The project does not currently include:

- Exact published assay routing jobs
- DRL or reinforcement-learning repair
- Velocity differences between droplets
- Mixing, splitting, merging, incubation, or splitting operations
- Real MEDA hardware timing
- Real fluid dynamics
- Exact minimum-change repair using ILP or SAT
- A complete algorithm for prioritized planning
- Real sensing or actuator health models

It is an **algorithmic and empirical simulator** intended to evaluate local versus global online route repair strategies.
