"""Online route repair after a sudden electrode failure.

Methods (all use the same space-time A* + prioritized planner, so differences
come from *which droplets are replanned*, not from the low-level planner):

ladder        Proposed escalating local repair:
              L1 affected set A0 -> L2 conflict closure -> L3 growing window
              around the fault -> L4 global fallback.
global        Replan every droplet from the detection time.
naive         Replan only A0, one priority order, no escalation.
fixed_window  Replan A0 plus all droplets passing within R MCs of the fault.
lns           Project-specific: A0 plus a random proximity-weighted neighbourhood,
              re-sampled for a fixed number of iterations (no global fallback).
mapf_lns2     Fault-adapted MAPF-LNS2: repair conflict neighborhoods, then improve
              sum of costs while retaining a valid solution.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .faults import RepairProblem
from .model import (GAP, Path, Plan, cheb_rect_dist, expand, makespan, overlap, rect_of,
                    reshape_duration, same_route)
from .occupancy import Occupancy
from .planner import PlanStats, plan_relaxed, plan_set
from .validate import check_plan


@dataclass
class RepairConfig:
    orders_local: int = 4          # priority orders tried per local attempt (L1-L3)
    orders_global: int = 10        # priority orders tried for a global replan
    closure_iters: int = 3         # max conflict-closure expansions (L2)
    radii: Tuple[int, ...] = (4, 8, 16)  # window radii in MCs (L3)
    fixed_radius: int = 8          # fixed_window baseline
    lns_iters: int = 10
    lns_size: int = 4
    mapf_lns2_iters: int = 20
    mapf_lns2_size: int = 4
    max_expansions: int = 150_000
    # ablation switches for the ladder
    use_closure: bool = True
    use_window: bool = True
    footprint_detection: bool = True  # False: detect affected droplets by centre MC only


@dataclass
class RepairResult:
    method: str
    success: bool
    level: int = 0                  # ladder level that succeeded (0 = nothing to do / failed)
    repair_set: int = 0             # droplets handed to the planner
    paths: Optional[Plan] = None    # final plan from t_d (all droplets)
    runtime_s: float = 0.0
    planner_calls: int = 0
    expansions: int = 0
    attempts: int = 0


# ---------------------------------------------------------------- helpers

def _fixed_occupancy(prob: RepairProblem, fixed: Sequence[int], paths=None) -> Occupancy:
    inst = prob.inst
    occ = Occupancy(inst.W, inst.H, inst.T_cap)
    sh = prob.shapes
    for d in fixed:
        path = (prob.remaining if paths is None else paths)[d]
        if path is not None:
            occ.add(sh[d], path)
    return occ


def _remaining_dist(prob: RepairProblem, d: int) -> int:
    s, g = prob.starts[d], prob.goals[d]
    return max(abs(s[0] - g[0]), abs(s[1] - g[1]))


def _orders(prob: RepairProblem, S: Set[int], k: int, rng: random.Random) -> List[List[int]]:
    ids = sorted(S)
    first = sorted(ids, key=lambda d: (d not in prob.A0, -_remaining_dist(prob, d)))
    out = [first]
    seen = {tuple(first)}
    for _ in range(4 * k):
        if len(out) >= k:
            break
        o = rng.sample(ids, len(ids))
        if tuple(o) not in seen:
            seen.add(tuple(o))
            out.append(o)
    return out


def _try_set(prob: RepairProblem, S: Set[int], k: int, rng: random.Random, cfg: RepairConfig,
             stats: PlanStats, res: RepairResult):
    """Try up to k priority orders for repair set S with all others fixed."""
    fixed = [d for d in prob.ids if d not in S]
    base = _fixed_occupancy(prob, fixed)
    failed: List[int] = []
    for order in _orders(prob, S, k, rng):
        res.attempts += 1
        paths, bad = plan_set(prob.shapes, order, prob.starts, prob.goals, prob.t_d, base,
                              prob.blocked_per, prob.fault.t_f, first_exempt=prob.exempt_ids,
                              max_expansions=cfg.max_expansions, stats=stats)
        if paths is not None:
            return paths, failed
        failed.append(bad)
    return None, failed


def _path_footprints(shapes, path: Path, t_from: int, end: int):
    footprints = {
        t: [rect_of(shapes, path.at(t))]
        for t in range(t_from, end + 1)
    }
    for t in range(max(path.t0 + 1, t_from + 1), min(path.end, end) + 1):
        previous, current = path.at(t - 1), path.at(t)
        if previous[2] == current[2]:
            continue
        duration = reshape_duration(shapes[previous[2]], shapes[current[2]])
        transition_start = t - duration
        target = rect_of(shapes, current)
        for tick in range(max(t_from + 1, transition_start + 1), min(t, end + 1)):
            footprints[tick].append(target)
    return footprints


def _paths_conflict(sh_a, pa: Path, sh_b, pb: Path, t_from: int,
                    first_exempt: bool = False) -> bool:
    end = max(pa.end, pb.end, t_from) + 1
    a = _path_footprints(sh_a, pa, t_from, end)
    b = _path_footprints(sh_b, pb, t_from, end)
    for t in range(t_from + 1, end + 1):
        current_a, current_b = a[t], b[t]
        if any(overlap(expand(ra, GAP), rb)
               for ra in current_a for rb in current_b):
            return True
        if t == t_from + 1 and first_exempt:
            continue
        if any(overlap(expand(ra, GAP), rb)
               for ra in current_a for rb in b[t - 1]) or any(
                   overlap(expand(ra, GAP), rb)
                   for ra in a[t - 1] for rb in current_b
               ):
            return True
    return False


def _conflict_pairs(prob: RepairProblem, paths: Plan) -> Set[Tuple[int, int]]:
    pairs = set()
    for i, a in enumerate(prob.ids):
        for b in prob.ids[i + 1:]:
            if _paths_conflict(
                prob.shapes[a], paths[a], prob.shapes[b], paths[b], prob.t_d,
                first_exempt=frozenset((a, b)) in prob.exempt_pairs,
            ):
                pairs.add((a, b))
    return pairs


def _conflict_graph(ids: Sequence[int], pairs: Set[Tuple[int, int]]) -> Dict[int, Set[int]]:
    graph = {d: set() for d in ids}
    for a, b in pairs:
        graph[a].add(b)
        graph[b].add(a)
    return graph


def _mapf_lns2_neighborhood(ids: Sequence[int], graph: Dict[int, Set[int]], size: int,
                           rng: random.Random) -> Set[int]:
    size = min(size, len(ids))
    edges = [(a, b) for a in ids for b in sorted(graph[a]) if a < b]
    if not edges:
        return set(rng.sample(sorted(ids), size))

    a, b = rng.choice(edges)
    selected = {a}
    if size > 1:
        selected.add(b)
    while len(selected) < size:
        frontier = set().union(*(graph[d] for d in selected)) - selected
        candidates = frontier or (set(ids) - selected)
        if not candidates:
            break
        selected.add(rng.choice(sorted(candidates)))
    return selected


def _mapf_lns2_replan(prob: RepairProblem, paths: Plan, selected: Set[int],
                      rng: random.Random, cfg: RepairConfig, stats: PlanStats,
                      res: RepairResult) -> Optional[Plan]:
    fixed = [d for d in prob.ids if d not in selected]
    base = _fixed_occupancy(prob, fixed, paths)
    order = rng.sample(sorted(selected), len(selected))
    res.attempts += 1
    replanned, _ = plan_set(
        prob.shapes, order, prob.starts, prob.goals, prob.t_d, base,
        prob.blocked_per, prob.fault.t_f, first_exempt=prob.exempt_ids,
        max_expansions=cfg.max_expansions, stats=stats,
    )
    if replanned is None:
        return None
    candidate = dict(paths)
    candidate.update(replanned)
    return candidate


def _repair_mapf_lns2(prob: RepairProblem, cfg: RepairConfig, rng: random.Random,
                      stats: PlanStats, res: RepairResult) -> Optional[Plan]:
    paths: Plan = {}
    affected = _affected(prob, cfg)
    for d in prob.ids:
        if d not in affected and prob.remaining[d] is not None:
            paths[d] = prob.remaining[d]
            continue
        path = plan_relaxed(
            prob.shapes[d], prob.starts[d], prob.goals[d], prob.t_d,
            prob.inst.W, prob.inst.H, prob.inst.T_cap, prob.blocked_per[d],
            prob.fault.t_f, stats=stats,
        )
        if path is None:
            return None
        paths[d] = path

    pairs = _conflict_pairs(prob, paths)
    for _ in range(cfg.mapf_lns2_iters):
        if not pairs:
            break
        graph = _conflict_graph(prob.ids, pairs)
        selected = _mapf_lns2_neighborhood(prob.ids, graph, cfg.mapf_lns2_size, rng)
        res.repair_set = max(res.repair_set, len(selected))
        candidate = _mapf_lns2_replan(prob, paths, selected, rng, cfg, stats, res)
        if candidate is None:
            continue
        candidate_pairs = _conflict_pairs(prob, candidate)
        if len(candidate_pairs) < len(pairs):
            paths, pairs = candidate, candidate_pairs

    if pairs:
        return None

    best_cost = sum(path.end - prob.t_d for path in paths.values())
    for _ in range(cfg.mapf_lns2_iters):
        selected = _mapf_lns2_neighborhood(
            prob.ids, {d: set() for d in prob.ids}, cfg.mapf_lns2_size, rng,
        )
        res.repair_set = max(res.repair_set, len(selected))
        candidate = _mapf_lns2_replan(prob, paths, selected, rng, cfg, stats, res)
        if candidate is None:
            continue
        candidate_cost = sum(path.end - prob.t_d for path in candidate.values())
        if candidate_cost < best_cost and not _conflict_pairs(prob, candidate):
            paths, best_cost = candidate, candidate_cost
    errors = check_plan(
        prob.inst, paths, goals=prob.goals, t_check=prob.t_d,
        blocked=prob.fault.cells, t_block=prob.fault.t_f,
        exempt_first=prob.exempt_pairs, exempt_cells=prob.exempt_cells,
    )
    return paths if not errors else None


def _blockers(prob: RepairProblem, d: int, S: Set[int], stats: PlanStats) -> Set[int]:
    """Fixed droplets whose routes conflict with d's fault-avoiding relaxed path."""
    inst = prob.inst
    sh = prob.shapes
    pi = plan_relaxed(sh[d], prob.starts[d], prob.goals[d], prob.t_d, inst.W, inst.H, inst.T_cap,
                      prob.blocked_per[d], prob.fault.t_f, stats=stats)
    if pi is None:
        return set()
    out = set()
    for j in prob.ids:
        if j in S or j == d:
            continue
        if _paths_conflict(
            sh[d], pi, sh[j], prob.remaining[j], prob.t_d,
            first_exempt=frozenset((d, j)) in prob.exempt_pairs,
        ):
            out.add(j)
    return out


def _near_fault(prob: RepairProblem, r: int) -> Set[int]:
    fb = prob.fault.bbox()
    sh = prob.shapes
    out = set()
    for d in prob.ids:
        p = prob.remaining[d]
        if p is None:
            out.add(d)
            continue
        for t in range(prob.t_d, p.end + 1):
            if cheb_rect_dist(rect_of(sh[d], p.at(t)), fb) <= r:
                out.add(d)
                break
    return out


def _assemble(prob: RepairProblem, new_paths: Dict[int, Path]) -> Plan:
    out = {}
    for d in prob.ids:
        out[d] = new_paths[d] if d in new_paths else prob.remaining[d]
    return out


def _affected(prob: RepairProblem, cfg: RepairConfig) -> Set[int]:
    if cfg.footprint_detection:
        return set(prob.A0)
    # ablation: only droplets whose *centre* MC passes over a dead MC
    sh = prob.shapes
    cells = set(prob.fault.cells)
    A = set(prob.stuck) | set(prob.goal_moved)
    for d in prob.ids:
        p = prob.remaining[d]
        if p is None or d in A:
            continue
        for t in range(prob.t_d + 1, p.end + 2):
            x0, y0, x1, y1 = rect_of(sh[d], p.at(t))
            if ((x0 + x1) // 2, (y0 + y1) // 2) in cells:
                A.add(d)
                break
    return A


# ---------------------------------------------------------------- methods

def repair(prob: RepairProblem, method: str, cfg: Optional[RepairConfig] = None,
           seed: int = 0) -> RepairResult:
    if prob.inst.operations:
        raise ValueError(
            "operation instances must use repair_operation_faults so module and dependency constraints are preserved"
        )
    cfg = cfg or RepairConfig()
    rng = random.Random(seed)
    stats = PlanStats()
    res = RepairResult(method, False)
    t0 = time.perf_counter()
    A0 = _affected(prob, cfg)
    if not A0:
        res.success, res.paths = True, _assemble(prob, {})
        res.runtime_s = time.perf_counter() - t0
        return res

    all_ids = set(prob.ids)
    paths = None
    S: Set[int] = set(A0)

    if method == "global":
        S = set(all_ids)
        paths, _ = _try_set(prob, S, cfg.orders_global, rng, cfg, stats, res)
        res.level = 4 if paths else 0

    elif method == "naive":
        paths, _ = _try_set(prob, S, 1, rng, cfg, stats, res)
        res.level = 1 if paths else 0

    elif method == "fixed_window":
        S = set(A0) | _near_fault(prob, cfg.fixed_radius)
        paths, _ = _try_set(prob, S, cfg.orders_local, rng, cfg, stats, res)
        res.level = 3 if paths else 0

    elif method == "lns":
        fb = prob.fault.bbox()
        others = [d for d in prob.ids if d not in A0]
        sh = prob.shapes
        w = []
        for d in others:
            dist = cheb_rect_dist(rect_of(sh[d], prob.starts[d]), fb)
            w.append(1.0 / (1.0 + dist))
        for it in range(cfg.lns_iters):
            k = min(cfg.lns_size, len(others))
            pick: Set[int] = set()
            if k:
                cand, ww = list(others), list(w)
                while len(pick) < k:
                    j = rng.choices(range(len(cand)), weights=ww)[0]
                    pick.add(cand.pop(j))
                    ww.pop(j)
            S = set(A0) | pick
            paths, _ = _try_set(prob, S, 1, rng, cfg, stats, res)
            if paths:
                res.level = 2
                break

    elif method == "mapf_lns2":
        paths = _repair_mapf_lns2(prob, cfg, rng, stats, res)

    elif method == "ladder":
        paths, failed = _try_set(prob, S, cfg.orders_local, rng, cfg, stats, res)
        if paths:
            res.level = 1
        if paths is None and cfg.use_closure:
            for _ in range(cfg.closure_iters):
                new: Set[int] = set()
                for d in set(failed):
                    new |= _blockers(prob, d, S, stats)
                new -= S
                if not new:
                    break
                S |= new
                paths, failed = _try_set(prob, S, cfg.orders_local, rng, cfg, stats, res)
                if paths:
                    res.level = 2
                    break
        if paths is None and cfg.use_window:
            for r in cfg.radii:
                W = S | _near_fault(prob, r)
                if W == S:
                    continue
                S = W
                if S == all_ids:
                    break
                paths, _ = _try_set(prob, S, cfg.orders_local, rng, cfg, stats, res)
                if paths:
                    res.level = 3
                    break
        if paths is None:
            S = set(all_ids)
            # Earlier ladder levels consume the shared RNG.  Re-seeding for L4
            # makes the global fallback behave as a real global retry instead
            # of accidentally inheriting a depleted/biased random-order stream.
            fallback_rng = random.Random(seed)
            paths, _ = _try_set(prob, S, cfg.orders_global, fallback_rng, cfg, stats, res)
            res.level = 4 if paths else 0
    else:
        raise ValueError(method)

    res.repair_set = len(S)
    res.runtime_s = time.perf_counter() - t0
    res.planner_calls, res.expansions = stats.calls, stats.expansions
    if paths is not None:
        res.success = True
        res.paths = _assemble(prob, paths)
    return res


METHODS = ["ladder", "global", "naive", "fixed_window", "lns", "mapf_lns2"]
