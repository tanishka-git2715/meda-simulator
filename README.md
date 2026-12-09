# MEDA Fault-Tolerant Route Repair Simulator

This project simulates online route repair for Microelectrode-dot Array (MEDA)
digital microfluidic biochips. When electrode clusters fail mid-route, the
simulator replans affected droplet routes while preserving fluidic spacing and
all existing fixed routes where possible.

The proposed **ladder repair** method escalates only as needed:

```text
L1 directly affected droplet set
  -> L2 conflict-closure expansion
  -> L3 growing fault neighbourhood
  -> L4 complete chip replan
```

The implementation and benchmark suite are under
[`meda-repair/`](./meda-repair).

## Key features

- 8-neighbour droplet movement, waiting, and in-place reshaping
- Exact-area-preserving rectangular droplet reshapes
- Geometry-based, duration-aware reshape routing with transition reservations
- Fixed module sites with compatible operation scheduling and dependency-aware routes
- Repeated permanent fault handling with explicit detection-window limits
- Static and dynamic fluidic-spacing constraints
- Mid-route 2x2 and 3x3 electrode-fault injection
- Detection latency and stuck-droplet simulation
- Independent plan validator
- Ladder repair, internal controls, and a MAPF-LNS2-adapted baseline
- Synthetic random and assay-like benchmark instances
- CSV result export, Markdown summaries, and PNG figures
- Multiprocess benchmark execution

## Quick start

Python 3.10 or newer is required.

```bash
cd meda-repair
pip install -r requirements.txt

python -m pytest -q tests
python benchmark.py --list
python benchmark.py --suite smoke --trials 3 --workers 2
python demo.py
```

## Benchmark suites

Run the dedicated benchmark entry point from `meda-repair/`:

```bash
python benchmark.py --suite main --trials 30 --workers 4
python benchmark.py --suite foundation --trials 30 --workers 4
python benchmark.py --suite scaling --trials 15 --workers 4
python benchmark.py --suite ablation --trials 40 --workers 4
python benchmark.py --suite latency --trials 30 --workers 4
python benchmark.py --suite random_faults --trials 40 --workers 4
python benchmark.py --suite all --trials 10 --workers 4
```

| Suite | What it measures |
| --- | --- |
| `smoke` | Fast CI/sanity check across one sparse and one dense fault case |
| `main` | Success, runtime, replanning, and route preservation across main configurations |
| `foundation` | Matched comparison of Ladder, global replanning, and a MAPF-LNS2 adaptation |
| `scaling` | 30x30, 60x60, 90x90, and 120x120 chip scaling |
| `ablation` | Closure, window, and footprint-detection contributions |
| `latency` | Stuck droplets and violations when fault detection is delayed |
| `random_faults` | Cases where random faults affect no planned route |
| `all` | Every benchmark suite |

Benchmark CSV output is written to `meda-repair/benchmarks/results/` by
default. The lower-level sweep runner remains available:

```bash
python experiments.py --suite all --trials 10 --workers 4
python analyze.py --res results
```

The benchmark CSVs, summary tables, and figures have been refreshed for the
current equal-area reshape catalog and geometric reshape-duration proxy.
The [complete results summary](./meda-repair/results/summary.md) covers the
main, foundation-paper baseline, scaling, ablation, latency, and random-fault suites; the
[run record](./meda-repair/results/run.log) documents the 30-trial run and the
separately refreshed smoke suite. All benchmark results are synthetic.

## Repair methods

| Method | Behavior |
| --- | --- |
| `ladder` | Proposed escalating local repair |
| `global` | Replan every droplet |
| `naive` | Replan only the affected set `A0`, once |
| `fixed_window` | Replan `A0` plus routes near the fault |
| `lns` | Project-specific proximity-weighted random-neighbourhood control |
| `mapf_lns2` | Fault-repair adaptation of MAPF-LNS2's conflict-focused neighborhood repair and sum-of-costs improvement |

The `foundation` suite runs Ladder Repair, global replanning, and the
MAPF-LNS2 adaptation on the same generated MEDA fault scenarios. This is a
domain adaptation, not a reproduction of the paper's original MAPF benchmark
or a transfer of its published result. The detailed
[prior-work and comparison notes](./meda-repair/README.md#relation-to-prior-work-and-comparison-scope)
explain why Elfar et al.'s trained DRL policy and CBS are not included as
head-to-head baselines.

## Planning and validation

- [Instance generation and initial planning](./meda-repair/meda_repair/instances.py)
  creates seeded random or assay-like instances and their baseline plans.
- [The model](./meda-repair/meda_repair/model.py) defines geometry, droplet
  shapes, modules, operations, paths, states, and movement.
- [Occupancy](./meda-repair/meda_repair/occupancy.py) maintains time-indexed
  route and module reservations and checks shape-specific feasibility.
- [The planner](./meda-repair/meda_repair/planner.py) uses space-time A* for
  individual droplets and prioritized planning for sets.
- [Fault handling](./meda-repair/meda_repair/faults.py) injects and executes
  fault events through detection, then builds the repair problem and affected set.
- [The operation scheduler](./meda-repair/meda_repair/operations.py) assigns
  compatible fixed module sites, reserves processing intervals, propagates
  dependencies, stages waiting droplets at safe chip locations, and reschedules
  unfinished operations after fault events. Operation instances must use the
  operation-aware repair API; route-only repair rejects them.
- [The repair module](./meda-repair/meda_repair/repair.py) compares the ladder
  with global, affected-only, fixed-window, project-specific LNS, and the
  MAPF-LNS2-adapted baseline.
- [The validator](./meda-repair/meda_repair/validate.py) independently checks
  bounds, movement, dead electrodes, and static/dynamic spacing.
- [The metrics module](./meda-repair/meda_repair/metrics.py) records success,
  validity, runtime, route changes, makespan, sum-of-costs, and extra moves.
- [The benchmark runner](./meda-repair/benchmark.py) exposes suites;
  [experiments.py](./meda-repair/experiments.py) creates seeded trials and
  writes per-trial CSVs, while [analyze.py](./meda-repair/analyze.py) produces
  tables, a Markdown summary, and figures.

## Project architecture

```mermaid
flowchart TD
    subgraph PLAN["Instance and baseline planning"]
        I["Instance: chip, droplets, modules, operations"] --> IP["initial_plan"]
        IP --> D{"Operations defined?"}
        D -->|No| RP["Route-only: plan_set"]
        D -->|Yes| OS["Operation scheduler: plan_operations"]
        OS --> SHARED["Shared planner: plan_single (space-time A*)"]
        RP --> SHARED
        OCC["Time-indexed occupancy and constraints"] --> SHARED
        SHARED --> P["Initial plan"]
    end

    subgraph REPAIR["Fault execution and recovery"]
        P --> FI["inject_fault"]
        FI --> DET["execute_until_detection (latency / stuck droplets)"]
        DET --> BUILD["build_problem: dead cells, relocated goals, affected set A0"]
        BUILD --> KIND{"Operations present?"}
        KIND -->|No| RR["repair / repair_fault_sequence"]
        RR --> LAD["Ladder escalation or selected baseline"]
        LAD --> RP2["Replan selected droplets with plan_set"]
        KIND -->|Yes| OR["repair_operation_faults"]
        OR --> OS2["Reschedule via plan_operations"]
        OS2 --> SHARED2["Shared planner and reservations"]
        RP2 --> SHARED2
        SHARED2 --> V["Independent check_plan validation"]
        OCC --> SHARED2
    end

    subgraph REPORT["Experiment and reporting pipeline"]
        CLI["benchmark.py suite CLI"] --> EXP["experiments.py: seeded configs and trials"]
        EXP --> METHODS["Repair methods and evaluate metrics"]
        METHODS --> CSV["Per-trial CSVs"]
        CSV --> ANA["analyze.py"]
        ANA --> OUT["Summary tables, Markdown report, figures"]
    end
    V --> METHODS
```

Operation-aware recovery preserves module compatibility and dependencies;
route-only recovery is for instances without operations. Both use the shared
space-time planner and validate the resulting routes.

## Updated synthetic benchmark outcomes

All benchmark suites were rerun with the current exact-area reshape model and
geometric reshape-duration proxy, using 30 trials per configuration. The main
suite covers 1,140 scenarios (942 feasible); success percentages below use
feasible trials only.

| Fault | Ladder success | Global success | Naive success |
| --- | ---: | ---: | ---: |
| One 2x2 cluster | 94.0% | 89.8% | 89.1% |
| Three 3x3 clusters | 82.0% | 80.0% | 73.2% |

The ladder kept 99.3% and 98.4% of unaffected routes for the one-cluster and
three-cluster cases, respectively; its median repair times were 30.4 ms and
141.1 ms. The full suite tables, CSVs, and figures are in
[`meda-repair/results/`](./meda-repair/results/).

## Matched foundation-paper baseline: MAPF-LNS2 adaptation

The separate 30-trial `foundation` suite repeats the main suite's seeds,
initial plans, fault locations, and feasibility filter. It compares Ladder
Repair and global replanning with a fault-repair adaptation of
[MAPF-LNS2](https://doi.org/10.1609/aaai.v36i9.21266); all three methods use
the same MEDA planner, constraints, and independent validator.

| Fault | Ladder success / median ms / unaffected kept | Global success / median ms / unaffected kept | MAPF-LNS2 adapted success / median ms / unaffected kept |
| --- | --- | --- | --- |
| One 2x2 cluster | 94.0% / 63.2 / 99.3% | 89.8% / 365.2 / 69.8% | 93.2% / 3073.3 / 71.9% |
| Three 3x3 clusters | 82.0% / 309.3 / 98.4% | 80.0% / 480.6 / 63.4% | 83.9% / 4028.3 / 70.7% |

No invalid plans were accepted in the matched comparison. The MAPF-LNS2
method had higher median runtime, with similar success to Ladder Repair on
one 2x2 fault and slightly higher success on three 3x3 faults. These are
results for this MEDA adaptation, not the paper's original Moving AI
benchmark implementation or its published 80% result.

The three invalid MAPF-LNS2 plans found during validation were rerun with the
corrected validator and recorded as failures. The remaining trials were not
rerun, so these results are not a complete post-fix rerun of all 1,140
scenarios.

### Published-paper results (context only)

These figures come from different tasks and benchmarks; they are not
head-to-head comparisons with this simulator.

| Paper | Reported result | Why it is not directly comparable |
| --- | --- | --- |
| Shiro et al. (2022) | 70.8% average reduction in required chip size, using droplet splitting | Chip-size minimization; splitting and online fault recovery are not modeled here |
| Elfar et al. (2023) | Fewer clock cycles and shorter execution time than their baseline; validated on prototype biochips | Health-aware MEDA routing, not multi-droplet repair after an unexpected fault |
| Li et al. (2022), MAPF-LNS2 | Solved 80% of the largest-agent-count class of random MAPF instances within five minutes; near-optimal on most instances | Standard MAPF benchmark, without MEDA droplet footprints or electrode failures |

The main-suite tables above are synthetic comparisons among implemented
methods, not hardware measurements or a direct comparison with [Elfar et
al.'s TCAD 2023 paper](https://doi.org/10.1109/TCAD.2022.3194808). The
published assay instances and trained DRL policy are not included, so these
results do not support claims of superiority over that paper. Sources:
[Shiro et al.](https://doi.org/10.3390/bios12050277),
[Elfar et al.](https://doi.org/10.1109/TCAD.2022.3194808), and
[Li et al.](https://doi.org/10.1609/aaai.v36i9.21266).

## Testing

The test suite currently contains 27 correctness and regression tests. It covers:

- Straight-line and blocked-cell routing
- Fluidic spacing
- Independent collision validation
- Valid repair plans for every method
- MAPF-LNS2-adapted repair on a seeded fault scenario
- Ladder-versus-naive behavior
- Unaffected-route preservation
- Benchmark suite coverage
- Absolute-time occupancy reservations
- Exact-area reshaping and geometry-based reshape durations
- Operation dependencies, safe staging, compatible module reassignment,
  resource reservations, repeated faults, and failed-cell evacuation

Run all tests:

```bash
cd meda-repair
python -m pytest -q tests
```

## Documentation

Detailed model assumptions, benchmark methodology, limitations, and results are
available in [`meda-repair/README.md`](./meda-repair/README.md).

## Current limitations

- Exact published assay routing jobs are not included.
- Elfar's DRL policy is not bundled because no trained model is present.
- Translation velocity is 1 MC per time step. Reshape duration is
  `ceil((|width change| + |height change|) / 2)`, with a minimum of one step;
  this geometric proxy is not calibrated hardware timing.
- Multi-droplet mixing/splitting/merging chemistry, incubation, and real fluid dynamics are not simulated.
- Faults are permanent and cumulative. Simultaneous events are combined; a
  later fault must occur strictly after the prior detection window ends.
- Module regions are fixed, single-capacity resources; multi-capacity modules and physical operation kinetics are not calibrated.
- Operation tasks use one droplet each and caller-supplied durations.
  Multi-input/output operations, fluid production/consumption, and physical
  chemistry are not modeled.
- Prioritized planning is not complete.
- Exact minimum-change ILP/SAT repair is not implemented.
- Results are from synthetic instances and should not be interpreted as hardware guarantees.
