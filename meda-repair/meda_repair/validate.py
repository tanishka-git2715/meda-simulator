"""Independent plan checker (does not reuse planner code paths)."""
from __future__ import annotations

from itertools import combinations
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .model import (GAP, Instance, Plan, State, expand, in_bounds, legal_step,
                    overlap, rect_hits_cells, rect_of)


def check_plan(inst: Instance, plan: Plan, goals: Optional[Dict[int, State]] = None,
               t_check: int = 0, blocked: Iterable[Tuple[int, int]] = (),
               t_block: int = 10**9, exempt_first: Set[frozenset] = frozenset(),
               exempt_cells: Optional[Dict[int, Iterable]] = None,
               max_errors: int = 20) -> List[str]:
    """Return a list of violations (empty list = valid plan).

    * every step is legal (8-neighbour, wait or reshape) and in bounds
    * no droplet covers a blocked MC at any t > max(t_check, t_block), except
      dead MCs it was already sitting on at t_check (exempt_cells: it may
      move off them, since its other MCs still actuate)
    * static spacing at every t > t_check, dynamic spacing for every transition
      t-1 -> t with t > t_check (pairs in exempt_first are excused for the
      first transition only: they already violated spacing at t_check)
    * every droplet ends at its goal
    """
    errs: List[str] = []
    shapes = {d.id: d.shapes for d in inst.droplets}
    goals = goals or {d.id: d.goal for d in inst.droplets}
    blocked = list(blocked)
    end = max(p.end for p in plan.values()) + 1
    for d, p in plan.items():
        ex = set(exempt_cells.get(d, ())) if exempt_cells else set()
        dead = [c for c in blocked if c not in ex]
        if p.states[-1] != goals[d]:
            errs.append(f"droplet {d} ends at {p.states[-1]} not goal {goals[d]}")
        for t in range(max(t_check, p.t0), p.end + 1):
            st = p.at(t)
            if not in_bounds(shapes[d], st, inst.W, inst.H):
                errs.append(f"droplet {d} out of bounds at t={t}: {st}")
            if t > t_check and not legal_step(shapes[d], p.at(t - 1), st):
                errs.append(f"droplet {d} illegal step at t={t}: {p.at(t-1)} -> {st}")
            if dead and t > max(t_check, t_block) and rect_hits_cells(rect_of(shapes[d], st), dead):
                errs.append(f"droplet {d} on failed MC at t={t}")
        if len(errs) >= max_errors:
            return errs
    ids = list(plan.keys())
    for t in range(t_check + 1, end + 1):
        cur = {d: rect_of(shapes[d], plan[d].at(t)) for d in ids}
        prev = {d: rect_of(shapes[d], plan[d].at(t - 1)) for d in ids}
        for a, b in combinations(ids, 2):
            if overlap(expand(cur[a], GAP), cur[b]):
                errs.append(f"static spacing {a}-{b} at t={t}")
            first = (t == t_check + 1) and frozenset((a, b)) in exempt_first
            if not first and (overlap(expand(cur[a], GAP), prev[b]) or overlap(expand(prev[a], GAP), cur[b])):
                errs.append(f"dynamic spacing {a}-{b} at t={t}")
            if len(errs) >= max_errors:
                return errs
    return errs
