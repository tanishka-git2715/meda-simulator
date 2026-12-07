"""Benchmark instance generators.

Two families (both synthetic; see README for how they relate to the
published MEDA benchmarks):

* ``random``: droplets with random start and goal positions anywhere on the chip.
* ``assay``:  bioassay-like traffic. Droplets are dispensed from reservoirs on
  the chip boundary and travel to module sites (mixers / detectors) laid out on
  an interior grid, as in the routing jobs of COVID-PCR / COVID-RAT /
  serial-dilution style assays.
"""
from __future__ import annotations

import random
from typing import List, Optional, Tuple

from .model import GAP, Droplet, Instance, Plan, State, expand, overlap, rect_of, shapes_for
from .occupancy import Occupancy
from .planner import plan_set


def _place(rng, W, H, shapes, taken, candidates=None, tries=400, min_gap_extra=1):
    """Pick an anchor whose (gap-expanded) footprint is clear of `taken` rects."""
    w, h = shapes[0]
    for _ in range(tries):
        if candidates:
            x, y = rng.choice(candidates)
        else:
            x, y = rng.randrange(0, W - w + 1), rng.randrange(0, H - h + 1)
        if x < 0 or y < 0 or x + w > W or y + h > H:
            continue
        r = rect_of(shapes, (x, y, 0))
        if all(not overlap(expand(r, GAP + min_gap_extra), t) for t in taken):
            return (x, y, 0), r
    return None, None


def make_instance(kind: str, N: int, n_droplets: int, seed: int, allow_reshape: bool = True,
                  sizes=(3, 4), T_cap: Optional[int] = None) -> Instance:
    rng = random.Random(seed)
    W = H = N
    T_cap = T_cap or (3 * N + 120)
    for attempt in range(200):
        droplets: List[Droplet] = []
        starts_taken, goals_taken = [], []
        ok = True
        if kind == "assay":
            # interior module sites on a coarse grid
            step = max(6, N // 6)
            sites = [(x, y) for x in range(step // 2, N - 6, step) for y in range(step // 2, N - 6, step)]
            border = ([(x, 0) for x in range(0, N - 4)] + [(x, N - 5) for x in range(0, N - 4)] +
                      [(0, y) for y in range(0, N - 4)] + [(N - 5, y) for y in range(0, N - 4)])
        for i in range(n_droplets):
            size = rng.choice(sizes)
            shapes = shapes_for(size, allow_reshape)
            w, h = shapes[0]
            if kind == "assay":
                bcand = []
                for (x, y) in border:
                    xx = min(x, W - w)
                    yy = min(y, H - h)
                    bcand.append((xx, yy))
                st, rs = _place(rng, W, H, shapes, starts_taken, bcand)
                sc = [(min(x + rng.randint(-1, 1), W - w), min(y + rng.randint(-1, 1), H - h)) for (x, y) in sites]
                gl, rg = _place(rng, W, H, shapes, goals_taken, sc, min_gap_extra=0)
            else:
                st, rs = _place(rng, W, H, shapes, starts_taken)
                gl, rg = None, None
                for _ in range(200):
                    g, r = _place(rng, W, H, shapes, goals_taken, tries=5)
                    if st and g and max(abs(g[0] - st[0]), abs(g[1] - st[1])) >= N // 3:
                        gl, rg = g, r
                        break
            if st is None or gl is None:
                ok = False
                break
            starts_taken.append(rs)
            goals_taken.append(rg)
            droplets.append(Droplet(i, size, shapes, st, gl))
        if not ok:
            continue
        inst = Instance(W, H, droplets, T_cap, name=f"{kind}-N{N}-n{n_droplets}-s{seed}")
        plan = initial_plan(inst, rng)
        if plan is not None:
            inst._plan = plan  # cached initial plan
            return inst
    raise RuntimeError(f"could not generate a solvable instance ({kind}, N={N}, n={n_droplets}, seed={seed})")


def initial_plan(inst: Instance, rng: random.Random, restarts: int = 8) -> Optional[Plan]:
    if inst.operations:
        from .operations import plan_operations

        schedule = plan_operations(inst)
        return schedule.plan if schedule.success else None

    shapes = {d.id: d.shapes for d in inst.droplets}
    starts = {d.id: d.start for d in inst.droplets}
    goals = {d.id: d.goal for d in inst.droplets}
    ids = [d.id for d in inst.droplets]
    dist = {d.id: max(abs(d.start[0] - d.goal[0]), abs(d.start[1] - d.goal[1])) for d in inst.droplets}
    for r in range(restarts):
        order = sorted(ids, key=lambda i: -dist[i]) if r == 0 else rng.sample(ids, len(ids))
        occ = Occupancy(inst.W, inst.H, inst.T_cap)
        paths, _ = plan_set(shapes, order, starts, goals, 0, occ)
        if paths is not None:
            return paths
    return None
