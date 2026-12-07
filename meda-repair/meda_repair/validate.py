"""Independent plan checker (does not reuse planner code paths)."""
from __future__ import annotations

from itertools import combinations
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .model import (GAP, Instance, Plan, State, expand, in_bounds, legal_step,
                    overlap, rect_of, reshape_duration)


def check_plan(inst: Instance, plan: Plan, goals: Optional[Dict[int, State]] = None,
               t_check: int = 0, blocked: Iterable[Tuple[int, int]] = (),
               t_block: int = 10**9, exempt_first: Set[frozenset] = frozenset(),
               exempt_cells: Optional[Dict[int, Iterable]] = None,
               max_errors: int = 20) -> List[str]:
    """Return a list of violations (empty list = valid plan).

    * every spatial transition is legal and in bounds; reshapes occupy their
      full proxy duration and reserve both footprints during the transition
    * no droplet covers a blocked MC after detection, except for its original
      failed-cell footprint while an initial reshape evacuates it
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
    transitions: Dict[int, List[Tuple[int, int, State, State]]] = {}
    transition_targets: Dict[Tuple[int, int], List[Tuple[int, int, int, int]]] = {}

    def exempt_initial_reshape_old_footprint(d: int, t: int, rect) -> bool:
        if not exempt_cells or t <= t_check:
            return False
        exempt = set(exempt_cells.get(d, ()))
        return any(
            start == t_check
            and start < t < finish
            and rect == rect_of(shapes[d], old)
            and {cell for cell in blocked if _cell_in_rect(cell, rect)}.issubset(exempt)
            for start, finish, old, _new in transitions[d]
        )

    for d, p in plan.items():
        transitions[d] = []
        if p.states[-1] != goals[d]:
            errs.append(f"droplet {d} ends at {p.states[-1]} not goal {goals[d]}")
        for t in range(max(t_check, p.t0) + 1, p.end + 1):
            previous, st = p.at(t - 1), p.at(t)
            if t > t_check:
                if not legal_step(shapes[d], previous, st):
                    errs.append(f"droplet {d} illegal step at t={t}: {previous} -> {st}")
                elif previous[2] != st[2]:
                    duration = reshape_duration(shapes[d][previous[2]], shapes[d][st[2]])
                    transition_start = t - duration
                    if transition_start < p.t0 or any(
                        p.at(tt) != previous for tt in range(transition_start, t)
                    ):
                        errs.append(f"droplet {d} reshape is shorter than its {duration}-step duration at t={t}")
                    else:
                        transitions[d].append((transition_start, t, previous, st))
                        new_rect = rect_of(shapes[d], st)
                        for tick in range(transition_start + 1, t):
                            transition_targets.setdefault((d, tick), []).append(new_rect)

    for d, p in plan.items():
        ex = set(exempt_cells.get(d, ())) if exempt_cells else set()
        for t in range(max(t_check, p.t0), p.end + 1):
            st = p.at(t)
            if not in_bounds(shapes[d], st, inst.W, inst.H):
                errs.append(f"droplet {d} out of bounds at t={t}: {st}")
            rectangles = [rect_of(shapes[d], st)]
            rectangles.extend(transition_targets.get((d, t), ()))
            if t > max(t_check, t_block):
                for rect in rectangles:
                    hits = {cell for cell in blocked if _cell_in_rect(cell, rect)}
                    if hits and not (
                        rect == rect_of(shapes[d], st)
                        and hits.issubset(ex)
                        and exempt_initial_reshape_old_footprint(d, t, rect)
                    ):
                        errs.append(f"droplet {d} on failed MC at t={t}")
        if len(errs) >= max_errors:
            return errs

    def footprints_at(d: int, t: int):
        state = plan[d].at(t)
        return [rect_of(shapes[d], state), *transition_targets.get((d, t), ())]

    ids = list(plan.keys())
    for t in range(t_check + 1, end + 1):
        cur = {d: footprints_at(d, t) for d in ids}
        prev = {d: footprints_at(d, t - 1) for d in ids}
        for a, b in combinations(ids, 2):
            if any(overlap(expand(ra, GAP), rb) for ra in cur[a] for rb in cur[b]):
                errs.append(f"static spacing {a}-{b} at t={t}")
            first = (t == t_check + 1) and frozenset((a, b)) in exempt_first
            if not first and (
                any(overlap(expand(ra, GAP), rb) for ra in cur[a] for rb in prev[b])
                or any(overlap(expand(ra, GAP), rb) for ra in prev[a] for rb in cur[b])
            ):
                errs.append(f"dynamic spacing {a}-{b} at t={t}")
            if len(errs) >= max_errors:
                return errs
    return errs


def _cell_in_rect(cell, rect):
    x, y = cell
    return rect[0] <= x < rect[2] and rect[1] <= y < rect[3]
