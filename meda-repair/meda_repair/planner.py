"""Space-time A* for one MEDA droplet and prioritized planning for a set.

The single-droplet planner searches over (x, y, shape, t) with 8-neighbour
moves, wait and in-place reshaping, against a time-indexed reservation of the
other droplets (fluidic static + dynamic constraints) and blocked (failed) MCs.
It is complete for one droplet within the horizon; prioritized planning for a
set is not complete, which is why the repair methods retry several orders.
"""
from __future__ import annotations

import heapq
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .model import MOVES_8, Path, State, reshape_anchor, reshape_duration
from .occupancy import MaskCache, Occupancy

NO_BLOCK = 10**9


class PlanStats:
    def __init__(self):
        self.calls = 0
        self.expansions = 0

    def add(self, other: "PlanStats"):
        self.calls += other.calls
        self.expansions += other.expansions


def plan_single(shapes: Sequence[Tuple[int, int]], start: State, goal: State, t0: int,
                occ: Occupancy, blocked_mask: Optional[np.ndarray] = None,
                t_block: int = NO_BLOCK, t_limit: Optional[int] = None,
                first_exempt: bool = False, max_expansions: int = 150_000,
                stats: Optional[PlanStats] = None,
                goal_candidates: Optional[Sequence[State]] = None,
                goal_hold_until: Optional[int] = None) -> Optional[Path]:
    """Shortest-time path for one droplet, or None if none exists within limits."""
    if stats is not None:
        stats.calls += 1
    T = occ.T
    if t_limit is None or t_limit > T - 1:
        t_limit = T - 1
    mc = MaskCache(occ, shapes, blocked_mask, t_block)
    candidates = [goal] if goal_candidates is None else list(goal_candidates)
    earliest_by_goal = {}
    earliest_tables = {}
    for candidate in candidates:
        if (
            not (0 <= candidate[2] < len(shapes))
            or mc.goal_blocked(candidate)
        ):
            continue
        if goal_hold_until is not None or len(candidates) > 32:
            table = earliest_tables.get(candidate[2])
            if table is None:
                table = mc.goal_clear_times(candidate[2], t0, goal_hold_until)
                earliest_tables[candidate[2]] = table
            earliest = int(table[candidate[0], candidate[1]])
            if earliest < 0:
                continue
        else:
            earliest = mc.goal_clear_from(candidate, t0)
        if earliest is not None and earliest <= t_limit:
            earliest_by_goal[candidate] = earliest
    if not earliest_by_goal:
        return None
    # After t_static nothing in the world changes any more, so (x, y, s) states
    # at different times are equivalent for duplicate detection.
    t_static = max(
        occ.last_change,
        t_block if t_block < NO_BLOCK else 0,
        max(earliest_by_goal.values()),
    ) + 1

    nshapes = len(shapes)

    def h(x, y, s):
        return min(
            max(
                abs(x - gx),
                abs(y - gy),
                reshape_duration(shapes[s], shapes[gs]),
            )
            for gx, gy, gs in earliest_by_goal
        )

    sx, sy, ss = start
    heap = [(t0 + h(sx, sy, ss), -t0, 0, sx, sy, ss, t0, None)]
    parent: Dict[Tuple[int, int, int, int], Optional[Tuple[int, int, int, int]]] = {}
    seen = set()
    cnt = 1
    exp = 0
    while heap:
        f, _, _, x, y, s, t, par = heapq.heappop(heap)
        key = (x, y, s, t if t < t_static else -1)
        if key in seen:
            continue
        seen.add(key)
        parent[(x, y, s, t)] = par
        exp += 1
        if (x, y, s) in earliest_by_goal and t >= earliest_by_goal[(x, y, s)]:
            if stats is not None:
                stats.expansions += exp
            timed_states: List[Tuple[State, int]] = []
            cur = (x, y, s, t)
            while cur is not None:
                timed_states.append((cur[:3], cur[3]))
                cur = parent[cur]
            timed_states.reverse()
            states: List[State] = [timed_states[0][0]]
            for (prev_state, prev_time), (next_state, next_time) in zip(
                timed_states, timed_states[1:]
            ):
                states.extend([prev_state] * (next_time - prev_time - 1))
                states.append(next_state)
            return Path(t0, states)
        if exp > max_expansions or t >= t_limit:
            if exp > max_expansions:
                break
            continue
        t2 = t + 1
        first = first_exempt and t == t0
        if not first and not mc.free(t2, s)[x][y]:
            continue  # someone moves next to my current position: no action is safe
        okm = mc.ok_first(t2, s) if first else mc.ok(t2, s)
        nx, ny = mc.dims[s]
        k2t = t2 if t2 < t_static else -1
        for dx, dy in MOVES_8:
            x2, y2 = x + dx, y + dy
            if 0 <= x2 < nx and 0 <= y2 < ny and okm[x2][y2]:
                if (x2, y2, s, k2t) in seen:
                    continue
                heapq.heappush(heap, (t2 + h(x2, y2, s), -t2, cnt, x2, y2, s, t2, (x, y, s, t)))
                cnt += 1
        if nshapes > 1:
            for s2 in range(nshapes):
                if s2 == s:
                    continue
                x2, y2 = reshape_anchor(x, y, shapes[s], shapes[s2])
                nx2, ny2 = mc.dims[s2]
                if not (0 <= x2 < nx2 and 0 <= y2 < ny2):
                    continue
                duration = reshape_duration(shapes[s], shapes[s2])
                t2 = t + duration
                k2t = t2 if t2 < t_static else -1
                if t2 <= t_limit and mc.reshape_ok(
                    t, (x, y, s), (x2, y2, s2), duration, first
                ) and (x2, y2, s2, k2t) not in seen:
                    heapq.heappush(heap, (t2 + h(x2, y2, s2), -t2, cnt, x2, y2, s2, t2, (x, y, s, t)))
                    cnt += 1
    if stats is not None:
        stats.expansions += exp
    return None


def plan_set(shapes: Dict[int, Sequence[Tuple[int, int]]], order: Sequence[int],
             starts: Dict[int, State], goals: Dict[int, State], t0: int,
             occ_base: Occupancy, blocked_mask=None,
             t_block: int = NO_BLOCK, first_exempt: Iterable[int] = (),
             max_expansions: int = 150_000, stats: Optional[PlanStats] = None):
    """Prioritized planning of `order` (highest priority first) on top of the
    reservations in occ_base. Returns (paths, failed_id); paths is None on failure.

    blocked_mask may be one array for all droplets or a dict id -> array."""
    occ = occ_base.copy()
    fe = set(first_exempt)
    out: Dict[int, Path] = {}
    for d in order:
        bm = blocked_mask.get(d) if isinstance(blocked_mask, dict) else blocked_mask
        p = plan_single(shapes[d], starts[d], goals[d], t0, occ, bm, t_block,
                        first_exempt=(d in fe), max_expansions=max_expansions, stats=stats)
        if p is None:
            return None, d
        occ.add(shapes[d], p)
        out[d] = p
    return out, None


def plan_relaxed(shapes, start: State, goal: State, t0: int, W: int, H: int, T: int,
                 blocked_mask=None, t_block: int = NO_BLOCK, stats=None) -> Optional[Path]:
    """Path for one droplet ignoring all other droplets (only blocked MCs)."""
    occ = Occupancy(W, H, T)
    return plan_single(shapes, start, goal, t0, occ, blocked_mask, t_block,
                       first_exempt=True, stats=stats)
