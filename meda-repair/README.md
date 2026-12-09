# Online fault-tolerant route repair for MEDA biochips

BTP implementation of **event-triggered local route repair**. When a microelectrode fails
mid-route, only the droplets whose remaining footprint meets the dead MCs are replanned.
The repair set grows only if that fails:

```
L1 affected set A0  ->  L2 conflict closure  ->  L3 growing window  ->  L4 global replan
```

All methods use the same MEDA movement, spacing, fault, and validation model.
They differ in how they choose repair neighborhoods, plan them, and accept a
candidate solution.

## Quick start

Needs numpy, pandas, matplotlib, and pytest (Python 3.10+).

```bash
pip install -r requirements.txt
python -m pytest -q tests                         # correctness and regression tests
python benchmark.py --list                        # list benchmark suites
python benchmark.py --suite smoke --trials 3      # fast CI/sanity benchmark
python benchmark.py --suite foundation --trials 30 --workers 4
python demo.py                                    # before/after picture -> results/demo_repair.png
python experiments.py --suite all --trials 10     # run analysis suites; smoke is separate
python experiments.py --suite main --trials 30    # full main comparison
python experiments.py --suite foundation --trials 30 --workers 4
python analyze.py --res results                   # summary tables and figures
```

The benchmark entry point supports:

| Suite | Purpose |
| --- | --- |
| `smoke` | Fast validation for local development and CI |
| `main` | Compare methods across chips, traffic types, density, and fault size |
| `foundation` | Matched comparison with a MAPF-LNS2-adapted baseline on the main fault scenarios |
| `scaling` | Compare runtime and success on 30x30, 60x60, 90x90, and 120x120 chips |
| `ablation` | Measure ladder closure, window expansion, and detection-mode effects |
| `latency` | Study stuck droplets and violations from delayed fault detection |
| `random_faults` | Include faults that do not intersect a planned route |
| `all` | Run every suite |

The dedicated runner accepts `--trials`, `--workers`, and `--out`. By default, benchmark CSVs are
written to `benchmarks/results/`. The original experiment runner remains available at
`experiments.py` and writes to `results/` by default.
`benchmark.py --suite all` includes the smoke suite; `experiments.py --suite all`
runs the analysis suites, so smoke is run separately for that workflow.
The [root README's architecture diagram](../README.md#project-architecture)
shows the end-to-end data and control flow.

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
| `meda_repair/repair.py` | Ladder, internal controls, and the MAPF-LNS2-adapted baseline |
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
- Prioritized planning for a set of droplets is **not complete**. Local and global repair controls try multiple priority orders; MAPF-LNS2 adaptation uses seeded random priority orders within each neighborhood attempt.

**Feasibility.** A trial is *feasible* if every droplet can reach its goal when alone. Success rates are reported over feasible trials, because no method can succeed otherwise.

### Methods

| Method | Repair set | Escalation |
| --- | --- | --- |
| `ladder` (ours) | A0, then plus the droplets blocking a failed droplet's relaxed path (up to 3 times), then plus droplets within 4/8/16 MCs of the fault, then all | Yes, with a global fallback |
| `global` | All droplets | None |
| `naive` | A0 only, 1 priority order | None |
| `fixed_window` | A0 plus droplets within 8 MCs of the fault | None |
| `lns` | A0 plus 4 proximity-weighted random droplets, re-sampled 10 times; project-specific heuristic | No global fallback |
| `mapf_lns2` | Start with fault-safe routes for A0 and unchanged routes for others; resolve conflicts in large neighborhoods, then improve sum-of-costs by replanning random neighborhoods | No global fallback |

`mapf_lns2` adapts Li et al.'s conflict-focused large-neighborhood repair and
sum-of-costs improvement to the simulator's online MEDA fault-repair problem.
It first independently reroutes affected droplets while leaving other routes
fixed, selects neighborhoods from the resulting conflict graph, and uses
prioritized planning to reduce conflicts. Once it has a conflict-free repair,
it samples random neighborhoods and accepts only valid replans that lower
sum-of-costs. The adapter runs up to 20 conflict-repair and 20 cost-improvement
iterations per scenario, with neighborhoods of up to four droplets. The
low-level planner and independent MEDA validator are shared with the other
methods. See Li et al.'s [paper](https://doi.org/10.1609/aaai.v36i9.21266) and
[reference implementation](https://github.com/Jiaoyang-Li/MAPF-LNS2). This is
a same-scenario comparison in this project, **not** a reproduction of the
paper's Moving AI benchmark or its reported 80% result.

The `foundation` suite uses the same scenario-generation seeds, initial plans,
fault locations, and feasibility filter as the main suite. It compares Ladder
Repair, global replanning, and the MAPF-LNS2 adaptation. Run
`python analyze.py --res results` after the suite to produce matched comparison
tables.

### Metrics

- `success`: a repaired plan was found.
- `valid`: the independent validator accepts that plan.
- `runtime_ms`: wall-clock repair time.
- `replanned`: droplets whose route changed.
- `preserved_unaffected`: share of droplets outside A0 that keep their exact route.
- `makespan_delta`, `soc_delta`, `extra_moves`: cost compared with the pre-fault plan.
- `level`: the ladder step that solved the fault.

## Relation to prior work and comparison scope

The MEDA-specific foundation is [Elfar et al., “Deep Reinforcement Learning-Based
Approach for Efficient and Reliable Droplet Routing on MEDA Biochips,” IEEE
Transactions on Computer-Aided Design of Integrated Circuits and Systems,
42(4), 1212–1222 (2023)](https://doi.org/10.1109/TCAD.2022.3194808). It studies
DRL routing under electrode degradation for a droplet with faults specified
before execution. This simulator instead studies sudden, permanent electrode
failures during execution and repairs routes for multiple concurrent droplets.
The objectives are complementary: DRL can adapt to gradual degradation, while
the repair ladder targets localized recovery, route preservation, and a global
fallback when local repair fails.

Two relevant multi-agent pathfinding foundations are [Sharon et al.,
“Conflict-Based Search for Optimal Multi-Agent Pathfinding,” Artificial
Intelligence 219, 40–66 (2015)](https://doi.org/10.1016/j.artint.2014.11.006)
and [Li et al., “MAPF-LNS2: Fast Repairing for Multi-Agent Path Finding via
Large Neighborhood Search,” AAAI 36(9), 10256–10265
(2022)](https://doi.org/10.1609/aaai.v36i9.21266). CBS is a canonical optimal
MAPF method. The `mapf_lns2` method implements a fault-repair adaptation of
MAPF-LNS2's large-neighborhood conflict repair and sum-of-costs improvement
loop. It is evaluated on the same generated MEDA fault scenarios as Ladder
Repair and global replanning; it is not the paper's original MAPF benchmark
implementation. CBS is not implemented. The `lns` method is a separate,
project-specific proximity-sampling control.

Across Elfar et al.'s TCAD'22, DATE'22, and TCAD'23 work, the reported bioassays
include Master-Mix, CEP, Serial Dilution, NuIP, COVID-RAT, and COVID-PCR, with
chip sizes from 30x30 to 180x180. Reported metrics include success rate, cycle
count, and completion probability. Our current `assay` generator only mimics
boundary-reservoir-to-module traffic; it does not reproduce those published
jobs. The DRL policy and its trained model are also not included. The matched
foundation suite compares against the MAPF-LNS2 adaptation under the same MEDA
model, seeds, and fault cases. It does not establish a result on the paper's
standard MAPF benchmarks or against Elfar et al. A direct Elfar comparison
still requires the published assay instances and a runnable DRL policy; a CBS
comparison would require implementing and evaluating CBS under the same MEDA
constraints.

For background, Elfar et al. also published [“Formal Synthesis of Adaptive
Droplet Routing for MEDA Biochips” (IEEE TCAD, 2022)](https://doi.org/10.1109/TCAD.2021.3110190)
and [“Adaptive Droplet Routing for MEDA Biochips via Deep Reinforcement
Learning” (DATE, 2022)](https://doi.org/10.23919/DATE54114.2022.9774737).
These related works should not be conflated with the selected TCAD 2023 paper.

### Published results (context only)

The cited papers study different tasks and benchmarks. Their reported results
provide literature context, not head-to-head measurements against this
simulator.

| Paper | Result reported by the authors | Setting |
| --- | --- | --- |
| [Shiro et al. (2022)](https://doi.org/10.3390/bios12050277) | 70.8% average reduction in required chip size | Chip-size minimization with droplet splitting; no online fault recovery |
| [Elfar et al. (2023)](https://doi.org/10.1109/TCAD.2022.3194808) | Fewer clock cycles and shorter execution time than their baseline; validated on fabricated prototype biochips | Health-aware MEDA routing, not multi-droplet online repair after an unexpected fault |
| [Li et al. (2022), MAPF-LNS2](https://doi.org/10.1609/aaai.v36i9.21266) | Solved 80% of instances in the largest-agent-count class of its random-scenario benchmark within five minutes; near-optimal on most instances | General MAPF benchmark, without MEDA droplet geometry or electrode failures |

An **exact minimum-change repair (ILP/SAT)** for small chips is still TODO. It
would give the quality ceiling for route-repair methods.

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

## Current synthetic benchmark results

The CSVs, tables, and figures in [`results/`](./results/) were regenerated from
the current implementation with 30 trials per configuration. The main suite
contains 1,140 fault scenarios (942 feasible) on 30x30 and 60x60 chips, with
4-12 droplets and random or assay-like traffic. Success percentages below use
feasible scenarios only.

| Fault | Ladder success / median ms / unaffected routes kept | Global success / median ms / unaffected routes kept | Naive success |
| --- | --- | --- | --- |
| One 2x2 dead cluster | 94.0% / 30.4 ms / 99.3% | 89.8% / 168.6 ms / 69.8% | 89.1% |
| Three 3x3 dead clusters | 82.0% / 141.1 ms / 98.4% | 80.0% / 219.0 ms / 63.4% | 73.2% |

These are synthetic benchmark comparisons among the included methods, not
hardware results or a head-to-head comparison with Elfar et al. The published
assay jobs and trained DRL policy are not included; see
[`results/summary.md`](./results/summary.md) for all suites and metrics.

### Matched foundation-paper baseline: MAPF-LNS2 adaptation

The 30-trial `foundation` suite reruns the same seeds, initial plans, fault
locations, and feasibility filter as the main suite. It compares Ladder
Repair and global replanning with a fault-repair adaptation of
[MAPF-LNS2](https://doi.org/10.1609/aaai.v36i9.21266), using the same MEDA
planner, constraints, and independent validator.

| Fault | Ladder success / median ms / unaffected kept | Global success / median ms / unaffected kept | MAPF-LNS2 adapted success / median ms / unaffected kept |
| --- | --- | --- | --- |
| One 2x2 cluster | 94.0% / 63.2 / 99.3% | 89.8% / 365.2 / 69.8% | 93.2% / 3073.3 / 71.9% |
| Three 3x3 clusters | 82.0% / 309.3 / 98.4% | 80.0% / 480.6 / 63.4% | 83.9% / 4028.3 / 70.7% |

No invalid plans were accepted in this comparison. The adaptation had higher
median runtime, similar success to Ladder Repair for one 2x2 fault, and
slightly higher success for three 3x3 faults. It is not the paper's original
Moving AI benchmark implementation, and the paper's published 80% result is
not transferred to these MEDA scenarios. The per-method tables and paired
metrics are in [`results/summary.md`](./results/summary.md). Three invalid
MAPF-LNS2 plans found during validation were rerun with the corrected
validator and recorded as failures; the remaining trials were not rerun after
the fix.
