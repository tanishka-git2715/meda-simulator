# Online fault-tolerant route repair for MEDA biochips

BTP implementation of **event-triggered local route repair**. When a microelectrode fails
mid-route, only the droplets whose remaining footprint meets the dead MCs are replanned.
The repair set grows only if that fails:

```
L1 affected set A0  ->  L2 conflict closure  ->  L3 growing window  ->  L4 global replan
```

The same low-level planner is used for every method, so differences between methods come
only from **which droplets each method replans**.

## Quick start

Needs numpy, pandas, matplotlib, and pytest (Python 3.10+).

```bash
pip install -r requirements.txt
python -m pytest -q tests                         # 24 correctness and regression tests
python benchmark.py --list                        # list benchmark suites
python benchmark.py --suite smoke --trials 3      # fast CI/sanity benchmark
python demo.py                                    # before/after picture -> results/demo_repair.png
python experiments.py --suite all --trials 10     # run every experiment suite
python experiments.py --suite main --trials 30    # full main comparison
python analyze.py --res results                   # summary tables and figures
```

The benchmark entry point supports:

| Suite | Purpose |
| --- | --- |
| `smoke` | Fast validation for local development and CI |
| `main` | Compare methods across chips, traffic types, density, and fault size |
| `scaling` | Compare runtime and success on 30x30, 60x60, 90x90, and 120x120 chips |
| `ablation` | Measure ladder closure, window expansion, and detection-mode effects |
| `latency` | Study stuck droplets and violations from delayed fault detection |
| `random_faults` | Include faults that do not intersect a planned route |
| `all` | Run every suite |

The dedicated runner accepts `--trials`, `--workers`, and `--out`. By default, benchmark CSVs are
written to `benchmarks/results/`. The original experiment runner remains available at
`experiments.py` and writes to `results/` by default.

## Code map

| File | What it does |
| --- | --- |
| `meda_repair/model.py` | Grid, droplet states `(x, y, shape)`, reshaping, fluidic spacing, paths |
| `meda_repair/occupancy.py` | Time-indexed occupancy grid and vectorised per-shape feasibility masks |
| `meda_repair/planner.py` | Space-time A* for one droplet, prioritized planning for a set, relaxed (others ignored) planner |
| `meda_repair/validate.py` | Independent checker: legal moves, bounds, dead MCs, static and dynamic spacing, goals |
| `meda_repair/instances.py` | `random` and `assay`-like (boundary reservoirs to interior module sites) instance generators, initial plan |
| `meda_repair/operations.py` | Fixed module assignment, resource reservations, dependency-aware routes, and operation-aware fault recovery |
| `meda_repair/faults.py` | Mid-route fault injection, execution up to detection (stuck droplets), goal relocation, affected set A0 |
| `meda_repair/repair.py` | Ladder (ours) and baselines: `global`, `naive`, `fixed_window`, `lns` |
| `meda_repair/metrics.py` | Per-trial metrics (success, validity, runtime, replanned, preservation, makespan, moves) |
| `benchmark.py` | Public benchmark entry point with suite, trial, worker, and output controls |
| `experiments.py`, `analyze.py`, `demo.py` | Sweeps -> CSV, CSV -> tables/figures, single illustrated case |
| `tests/test_core.py` | Planner, collision, repair, benchmark-suite, and occupancy regression tests |

## Model and assumptions (state these in the report)

**Chip and droplets**
- W x H grid of MCs. A droplet is a rectangle; nominal sizes are 3x3 and 4x4.
- Each allowed reshape has exactly the nominal footprint area. Alternative rectangles are integer factor pairs, which can be highly elongated.
- Translation and wait actions take 1 time step. A reshape takes
  `ceil((|width change| + |height change|) / 2)` steps, with a minimum of 1.
  This geometric proxy distinguishes transformations such as 6x2 -> 2x6
  (4 steps) from 2x3 -> 3x2 (1 step); it is not calibrated hardware timing.
- During a reshape, the old and target footprints are both reserved, and both
  are checked against spacing and failed-electrode constraints.

**Fluidic constraints**
- Droplets keep at least a 1-MC gap at all times: at the same time step (static), and between t-1 and t (dynamic).
- Droplets park at their goal forever.

**Fault model**
- At time `t_f`, one or more clusters of MCs (k x k each) die permanently.
- From then on, no new route footprint may enter a dead MC. A droplet already
  covering a failed MC may evacuate its starting footprint, but cannot revisit
  those cells.
- A droplet already sitting on dead MCs may leave its starting footprint, but
  cannot revisit those cells after the first transition.
- Route-only instances can pass ordered, distinct-time faults to `repair_fault_sequence`; simultaneous events are combined, and all previous dead MCs remain unavailable.
- Operation instances can use `repair_operation_faults` to reschedule unfinished work after each event. A later fault must occur after the prior detection window ends; overlapping windows are rejected.

**Operations and modules**
- `ModuleSite` declares a fixed rectangular region and its compatible operation type.
- `Operation` declares a single droplet, one module type, a positive processing duration, and predecessor operation IDs.
- `plan_operations` assigns a compatible usable module, reserves it throughout processing, generates routes, and delays dependent operations until their prerequisites complete. `initial_plan` uses this scheduler when the instance contains operations.
- If a module region is damaged or unavailable, work may move to another fixed site of the same type if its route and time reservation are feasible. Module locations are not moved.
- `repair_operation_faults` replans all unfinished operations after each fault, so dependency delays propagate and independent operations are rescheduled rather than held on their old routes. A dependency- or resource-delayed droplet seeks a safe staging point anywhere on the chip while waiting.
- Use `repair_operation_faults` for instances with operations; route-only `repair` rejects them so it cannot silently ignore module and dependency constraints.
- The default lifecycle keeps the droplet in the chip after an operation; it may proceed to its next operation. A completed droplet physically parked in a module can still block that site.
- This is a one-droplet-per-operation abstraction. Multi-input/output chemistry, produced-fluid identity, multi-capacity module geometry, and calibrated physical kinetics are not modeled.

**Detection**
- Latency 0: the fault is known at `t_f` (health sensing, as in Elfar et al.).
- Latency L > 0: the original plan keeps running for L steps. A droplet whose next footprint covers a newly dead MC does not move ("stuck").
- Stuck droplets, and spacing violations during the latency window, are recorded.

**Affected set A0** is the union of:
- stuck droplets,
- droplets whose current footprint covers a failed MC and must evacuate,
- droplets whose goal was relocated,
- droplets whose reshape is in progress at detection (the reshape is aborted and replanned),
- droplets whose remaining route, including parking, would step onto a dead MC (footprint test, not centre test).

**Planner**
- Space-time A* with a Chebyshev heuristic. It is complete for one droplet within the horizon.
- Prioritized planning for a set of droplets is **not complete**. Every method therefore tries several priority orders: 4 per local attempt and 10 for a global replan.

**Feasibility.** A trial is *feasible* if every droplet can reach its goal when alone. Success rates are reported over feasible trials, because no method can succeed otherwise.

### Methods

| Method | Repair set | Escalation |
| --- | --- | --- |
| `ladder` (ours) | A0, then plus the droplets blocking a failed droplet's relaxed path (up to 3 times), then plus droplets within 4/8/16 MCs of the fault, then all | Yes, with a global fallback |
| `global` | All droplets | None |
| `naive` | A0 only, 1 priority order | None |
| `fixed_window` | A0 plus droplets within 8 MCs of the fault | None |
| `lns` | A0 plus 4 proximity-weighted random droplets, re-sampled 10 times (MAPF-LNS style) | No global fallback |

### Metrics

- `success`: a repaired plan was found.
- `valid`: the independent validator accepts that plan.
- `runtime_ms`: wall-clock repair time.
- `replanned`: droplets whose route changed.
- `preserved_unaffected`: share of droplets outside A0 that keep their exact route.
- `makespan_delta`, `soc_delta`, `extra_moves`: cost compared with the pre-fault plan.
- `level`: the ladder step that solved the fault.

## How this relates to the papers

- **Elfar et al. TCAD 2023** use 30x30 to 180x180 chips, COVID-PCR / COVID-RAT routing jobs, and faults pre-placed at the start of each episode. We use the same chip-size range, but inject faults **mid-route** and route **many droplets concurrently**.
- Our `assay` generator only mimics the traffic pattern of those assays (droplets from boundary reservoirs to module sites). It is *not* their exact routing jobs. To use their exact jobs, write them into `Instance`/`Droplet` (start, goal, size) and call `initial_plan`.
- **Elfar's DRL policy is not included as a baseline**, because it needs their trained model. To add it, wrap their policy as a `method` in `repair.py`: move each affected droplet step by step using the policy, with dead MCs given health 0.
- An **exact minimum-change repair (ILP/SAT)** for small chips is still TODO. It would give the quality ceiling.

## Known limitations

- Translation velocity is 1 MC per step for every shape. The geometric reshape-duration proxy is not based on physical calibration; shape-dependent velocity (Shiro / Hamachiyo) is not modelled.
- Multi-input/output operations, fluid production/consumption, and split/merge chemistry are not simulated.
- Module sites are fixed and have capacity one. Operation durations are caller-supplied abstractions, not calibrated device timings.
- If no safe staging point is reachable before a dependency or resource becomes available, the scheduler reports the operation plan as infeasible instead of silently leaving the waiting droplet blocking the chip.
- Multiple fault events are supported only when each new event occurs after the previous detection window; overlapping windows are rejected explicitly.
- The relaxed-path conflict closure is a heuristic: it looks at one fault-avoiding path, not all of them.
- A global replan can sometimes *shorten* the makespan below the original plan, because the original prioritized plan is suboptimal. The ladder keeps unaffected routes as they are, so it does not get that benefit.
- The exact Elfar routing jobs and a trained DRL policy are not included.
- Exact minimum-change repair using ILP or SAT is not implemented.

### Recent implementation fixes

- Mid-route occupancy reservations now use the path's absolute start time instead of reserving from time zero.
- Unreachable relocated goals are explicitly marked as affected rather than silently retained as blocked goals.
- A stuck droplet is not added as a fixed occupancy reservation during replanning.
- Every droplet shape is checked for nominal-area conservation; the geometric reshape-duration proxy is used consistently by routing, occupancy, fault handling, and validation.
- Operation repair uses compatible module reassignment, processing reservations, dependency propagation, and chip-wide safe staging. Route-only repair rejects operation instances.
- Repeated permanent faults are accumulated; overlapping detection windows are rejected.
- Benchmark dependency installation is documented in `requirements.txt`.
- The benchmark smoke suite and suite-list validation are covered by the test suite.

## Historical baseline results (from `results/summary.md`, 30 trials per configuration)

These were generated before reshapes were changed to preserve exact footprint
area and before the geometric reshape-duration proxy was added. They are
retained for provenance only and do not characterize the updated model; rerun
the suites before reporting benchmark results.

Setup: 1,140 mid-route fault scenarios on 30x30 and 60x60 chips, with 4-12 concurrent droplets and random or assay-like traffic.

| | Ladder (ours) | Global reroute | Naive (A0 only) |
| --- | --- | --- | --- |
| Success, one 2x2 dead cluster | 98.9% | 94.2% | 94.0% |
| Success, three 3x3 dead clusters | 94.7% | 89.6% | 77.3% |
| Median repair time (1x 2x2 / 3x 3x3) | 32.6 / 127.0 ms | 163.8 / 229.2 ms | 30.8 / 86.8 ms |
| Droplets replanned (1x 2x2 / 3x 3x3) | 1.4 / 3.5 | 3.2 / 4.8 | 1.3 / 3.2 |
| Unaffected droplets keeping their route | 99.0 / 96.2% | 71.7 / 65.8% | 100% |

- The ladder solves 85-90% of faults at L1. Escalation (L2-L4) is what lifts success above naive, mostly in dense cases: 10-12 droplets, or several clusters on 30x30.
- **Trade-off:** keeping unaffected routes fixed costs a little schedule length. With three 3x3 clusters, the makespan grows by 3.0 steps for the ladder versus 2.4 for global, measured on trials where every method succeeded.
- **Ablation:** with centre-MC detection instead of footprint detection, 46 of 87 "successful" repairs were invalid (a droplet's edge crossed a dead MC). Closure and window each add only 1-2 points of success over "L1 then global".
- Part of the success gap over `global` comes from prioritized planning being incomplete. Re-planning droplets that are already moving is harder than repairing a few of them against fixed routes. The ladder also gets more priority orders in total, because it tries every level.
