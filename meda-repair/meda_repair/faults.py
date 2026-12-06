"""Fault injection, execution up to detection, and the repair problem setup."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from .model import (GAP, Instance, Path, Plan, State, cheb_rect_dist, expand, in_bounds,
                    overlap, rect_hits_cells, rect_of, makespan)


@dataclass
class Fault:
    t_f: int                      # time step at which the MC(s) fail
    cells: List[Tuple[int, int]]  # failed MCs (dead from t_f on)
    mode: str = "on_path"

    def bbox(self):
        xs = [c[0] for c in self.cells]
        ys = [c[1] for c in self.cells]
        return (min(xs), min(ys), max(xs) + 1, max(ys) + 1)


def inject_fault(inst: Instance, plan: Plan, rng: random.Random, mode: str = "on_path",
                 size: int = 1, t_range=(0.15, 0.6), n_faults: int = 1) -> Fault:
    """Sudden hard fault: n_faults clusters of size x size MCs fail at time t_f.

    on_path: each cluster sits on an MC that some still-moving droplet is
             scheduled to cover after t_f (the case that forces a repair).
    random:  uniformly random locations (may affect nobody).
    """
    shapes = {d.id: d.shapes for d in inst.droplets}
    ms = makespan(plan)
    lo = max(1, int(t_range[0] * ms))
    hi = max(lo + 1, int(t_range[1] * ms))
    for _ in range(500):
        t_f = rng.randint(lo, hi)
        moving = [d for d, p in plan.items() if p.end > t_f + 1]
        if mode == "on_path" and not moving:
            continue
        cells = set()
        for _k in range(n_faults):
            if mode == "on_path":
                d = rng.choice(moving)
                p = plan[d]
                t = rng.randint(t_f + 1, p.end)
                x0, y0, x1, y1 = rect_of(shapes[d], p.at(t))
                cx, cy = rng.randrange(x0, x1), rng.randrange(y0, y1)
            else:
                cx, cy = rng.randrange(0, inst.W), rng.randrange(0, inst.H)
            cx = min(cx, inst.W - size)
            cy = min(cy, inst.H - size)
            cells |= {(cx + i, cy + j) for i in range(size) for j in range(size)}
        return Fault(t_f, sorted(cells), mode)
    raise RuntimeError("could not inject fault")


def blocked_mask_of(inst: Instance, cells) -> np.ndarray:
    m = np.zeros((inst.W, inst.H), dtype=bool)
    for (x, y) in cells:
        m[x, y] = True
    return m


def execute_until_detection(inst: Instance, plan: Plan, fault: Fault, latency: int):
    """Run the original plan from t_f to t_d = t_f + latency on the faulty chip.

    A droplet whose next planned footprint covers a dead MC does not move
    (it is "stuck") and stays put until the controller detects the fault.
    Returns (t_d, states at t_d, stuck ids, number of spacing violations, merged?).
    """
    shapes = {d.id: d.shapes for d in inst.droplets}
    t_d = fault.t_f + latency
    state = {d: p.at(fault.t_f) for d, p in plan.items()}
    stuck: Set[int] = set()
    violations = 0
    merged = False
    for t in range(fault.t_f + 1, t_d + 1):
        new = {}
        for d, p in plan.items():
            if d in stuck:
                new[d] = state[d]
                continue
            nxt = p.at(t)
            cur_cells = _cells_of(rect_of(shapes[d], state[d]))
            new_dead = [c for c in fault.cells if c not in cur_cells]
            if nxt != state[d] and rect_hits_cells(rect_of(shapes[d], nxt), new_dead):
                stuck.add(d)
                new[d] = state[d]
            else:
                new[d] = nxt
        ids = list(new)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = ids[i], ids[j]
                ra, rb = rect_of(shapes[a], new[a]), rect_of(shapes[b], new[b])
                if overlap(ra, rb):
                    merged = True
                if overlap(expand(ra), rb) or overlap(expand(ra), rect_of(shapes[b], state[b])) \
                        or overlap(expand(rect_of(shapes[a], state[a])), rb):
                    violations += 1
        state = new
    return t_d, state, stuck, violations, merged


def _cells_of(r):
    return {(x, y) for x in range(r[0], r[2]) for y in range(r[1], r[3])}


def relocate_goal(inst: Instance, d_id: int, goal: State, cells, other_goals: Dict[int, State],
                  max_r: int = 12) -> Optional[State]:
    """Nearest goal anchor (same shape) clear of dead MCs and of other parked droplets."""
    shapes = {d.id: d.shapes for d in inst.droplets}
    sh = shapes[d_id]
    gx, gy, gs = goal
    for r in range(1, max_r + 1):
        cands = []
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if max(abs(dx), abs(dy)) != r:
                    continue
                st = (gx + dx, gy + dy, gs)
                if not in_bounds(sh, st, inst.W, inst.H):
                    continue
                rc = rect_of(sh, st)
                if rect_hits_cells(rc, cells):
                    continue
                if any(overlap(expand(rc), rect_of(shapes[o], g)) for o, g in other_goals.items() if o != d_id):
                    continue
                cands.append((abs(dx) + abs(dy), st))
        if cands:
            cands.sort()
            return cands[0][1]
    return None


@dataclass
class RepairProblem:
    inst: Instance
    plan: Plan                       # original (pre-fault) plan
    fault: Fault
    t_d: int                         # detection time = repair start time
    starts: Dict[int, State]         # actual droplet states at t_d
    goals: Dict[int, State]          # goals after relocation
    remaining: Dict[int, Optional[Path]]  # original plan from t_d (None if invalidated)
    stuck: Set[int]
    goal_moved: Set[int]
    A0: Set[int]                     # affected droplets
    blocked: np.ndarray
    exempt_cells: Dict[int, frozenset] = field(default_factory=dict)  # dead MCs under start footprint
    blocked_per: Dict[int, np.ndarray] = field(default_factory=dict)  # per-droplet blocked masks
    relaxed_feasible: bool = True    # every droplet can reach its goal when alone
    exempt_ids: Set[int] = field(default_factory=set)
    exempt_pairs: Set[frozenset] = field(default_factory=set)
    latency_violations: int = 0
    merged: bool = False

    @property
    def shapes(self):
        return {d.id: d.shapes for d in self.inst.droplets}

    @property
    def ids(self) -> List[int]:
        return [d.id for d in self.inst.droplets]


def build_problem(inst: Instance, plan: Plan, fault: Fault, latency: int = 0) -> RepairProblem:
    shapes = {d.id: d.shapes for d in inst.droplets}
    t_d, starts, stuck, viol, merged = execute_until_detection(inst, plan, fault, latency)
    goals = {d.id: plan[d.id].states[-1] for d in inst.droplets}
    goal_moved: Set[int] = set()
    for d in inst.droplets:
        if rect_hits_cells(rect_of(shapes[d.id], goals[d.id]), fault.cells):
            ng = relocate_goal(inst, d.id, goals[d.id], fault.cells, goals)
            if ng is not None:
                goals[d.id] = ng
                goal_moved.add(d.id)
            else:
                # The original goal is unusable and no clear anchor could be
                # found. Mark it affected instead of silently leaving it blocked.
                goal_moved.add(d.id)
    remaining: Dict[int, Optional[Path]] = {}
    A0: Set[int] = set(stuck) | set(goal_moved)
    for d, p in plan.items():
        if d in stuck:
            remaining[d] = None
            continue
        suf = p.suffix(t_d)
        remaining[d] = suf
        if d in goal_moved:
            continue
        # does the rest of its route (incl. parking) step onto a dead MC?
        own = _cells_of(rect_of(shapes[d], starts[d]))
        dead = [c for c in fault.cells if c not in own]
        for t in range(t_d + 1, suf.end + 2):
            if rect_hits_cells(rect_of(shapes[d], suf.at(t)), dead):
                A0.add(d)
                break
    # droplets that already violate spacing at t_d (only possible with latency > 0)
    exempt_pairs: Set[frozenset] = set()
    ids = list(starts)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            if overlap(expand(rect_of(shapes[a], starts[a])), rect_of(shapes[b], starts[b])):
                exempt_pairs.add(frozenset((a, b)))
    exempt_ids = set().union(*exempt_pairs) if exempt_pairs else set()
    exempt_cells, blocked_per = {}, {}
    for d in inst.droplets:
        own = _cells_of(rect_of(shapes[d.id], starts[d.id]))
        ex = frozenset(c for c in fault.cells if c in own)
        exempt_cells[d.id] = ex
        blocked_per[d.id] = blocked_mask_of(inst, [c for c in fault.cells if c not in ex])
    prob = RepairProblem(inst, plan, fault, t_d, starts, goals, remaining, stuck, goal_moved,
                         A0, blocked_mask_of(inst, fault.cells), exempt_cells, blocked_per,
                         True, exempt_ids, exempt_pairs, viol, merged)
    from .planner import plan_relaxed  # local import to avoid a cycle
    for d in inst.droplets:
        if plan_relaxed(shapes[d.id], starts[d.id], goals[d.id], t_d, inst.W, inst.H, inst.T_cap,
                        blocked_per[d.id], fault.t_f) is None:
            prob.relaxed_feasible = False
            break
    return prob
