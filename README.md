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
- Ladder repair plus global, naive, fixed-window, and LNS-style baselines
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

The historical generated experiment summary is in
[`meda-repair/results/summary.md`](./meda-repair/results/summary.md). It predates the
equal-area reshape catalog and geometric reshape-duration proxy; rerun the
benchmarks before using those figures to characterize the updated model.

## Repair methods

| Method | Behavior |
| --- | --- |
| `ladder` | Proposed escalating local repair |
| `global` | Replan every droplet |
| `naive` | Replan only the affected set `A0`, once |
| `fixed_window` | Replan `A0` plus routes near the fault |
| `lns` | Replan `A0` plus proximity-weighted random neighbourhoods |

## Planning and validation

- [The model](./meda-repair/meda_repair/model.py) defines geometry, droplet
  shapes, paths, states, and movement.
- [The planner](./meda-repair/meda_repair/planner.py) uses space-time A* for
  individual droplets and prioritized planning for sets.
- [The operation scheduler](./meda-repair/meda_repair/operations.py) assigns
  compatible fixed module sites, reserves processing intervals, propagates
  dependencies, stages waiting droplets at safe chip locations, and reschedules
  unfinished operations after fault events. Operation instances must use the
  operation-aware repair API; route-only repair rejects them.
- [The validator](./meda-repair/meda_repair/validate.py) independently checks
  bounds, movement, dead electrodes, and static/dynamic spacing.
- [The repair module](./meda-repair/meda_repair/repair.py) compares the ladder
  against every baseline.
- [The metrics module](./meda-repair/meda_repair/metrics.py) records success,
  validity, runtime, route changes, makespan, sum-of-costs, and extra moves.

## Project architecture

```mermaid
flowchart TD
    I[Instance: droplets, modules, operations] --> IP[initial_plan]
    IP --> D{Operations defined?}
    D -->|No| RP[Route-only planning: plan_set]
    D -->|Yes| OS[Operation scheduling: plan_operations]
    OS --> DG[Dependency ordering and module reservations]
    DG --> PS
    RP --> PS[Shared space-time planner: plan_single]
    OC[Occupancy and failed-MC constraints] --> PS
    PS --> P[Initial plan]

    P --> FE[Fault events]
    FE --> FD[Fault execution and detection]
    FD --> PB[Build repair problem and affected set]
    PB --> RR[Route-only recovery: repair / repair_fault_sequence]
    PB --> OR[Operation-aware recovery: repair_operation_faults]
    RR --> LAD["Escalate on failure: L1 affected set -> L2 conflict closure -> L3 growing window -> L4 global fallback"]
    LAD --> PS2[plan_set]
    OR --> OS2[Reschedule unfinished operations and dependencies]
    OS2 --> PO2[plan_operations]
    PS2 --> SP[Shared space-time planner: plan_single]
    PO2 --> SP
    OC --> SP
    SP --> V[Independent validation: check_plan]
    V --> M[Metrics and benchmark output]
    M --> A[CSV analysis and figures]
```

Operation-aware recovery preserves module compatibility and dependencies;
route-only recovery is for instances without operations. Both use the shared
space-time planner and validate the resulting routes.

## Historical baseline outcomes

These figures are from the existing 1,140-scenario main benchmark, generated
before the exact-area reshape correction and geometric reshape-duration proxy.
They are retained for provenance and must be refreshed before characterizing
the updated model.

| Fault | Ladder success | Global success | Naive success |
| --- | ---: | ---: | ---: |
| One 2x2 cluster | 98.9% | 94.2% | 94.0% |
| Three 3x3 clusters | 94.7% | 89.6% | 77.3% |

Additional findings:

- Ladder median runtime was 32.6 ms for 2x2 faults and 127.0 ms for 3x3 faults.
- Ladder replanned 1.38 droplets for 2x2 faults and 3.54 for 3x3 faults.
- The ladder preserved 99.0% of unaffected routes for 2x2 faults and 96.2% for 3x3 faults.
- Most faults resolved at L1; closure, window, and global fallback handled the harder remainder.
- Footprint-based fault detection was necessary: centre-only detection produced invalid plans.

These are synthetic-benchmark results, not hardware measurements.

## Testing

The test suite currently contains 24 correctness and regression tests. It covers:

- Straight-line and blocked-cell routing
- Fluidic spacing
- Independent collision validation
- Valid repair plans for every method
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
