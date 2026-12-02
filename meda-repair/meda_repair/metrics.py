"""Per-trial metrics for a repair result."""
from __future__ import annotations

from typing import Dict

from .faults import RepairProblem
from .model import Path, makespan, same_route
from .repair import RepairResult
from .validate import check_plan


def _last_change(p: Path):
    last = None
    for i in range(1, len(p.states)):
        if p.states[i] != p.states[i - 1]:
            last = p.t0 + i
    return last


def evaluate(prob: RepairProblem, res: RepairResult) -> Dict:
    inst = prob.inst
    row = {
        "method": res.method,
        "success": int(res.success),
        "level": res.level,
        "repair_set": res.repair_set,
        "n_affected": len(prob.A0),
        "n_stuck": len(prob.stuck),
        "goal_moved": len(prob.goal_moved),
        "runtime_ms": 1000.0 * res.runtime_s,
        "planner_calls": res.planner_calls,
        "expansions": res.expansions,
        "attempts": res.attempts,
        "latency_violations": prob.latency_violations,
        "merged_during_latency": int(prob.merged),
        "relaxed_feasible": int(prob.relaxed_feasible),
    }
    if not res.success:
        row.update(valid=0, errors=-1)
        return row
    errs = check_plan(inst, res.paths, goals=prob.goals, t_check=prob.t_d,
                      blocked=prob.fault.cells, t_block=prob.fault.t_f,
                      exempt_first=prob.exempt_pairs, exempt_cells=prob.exempt_cells)
    row["errors"] = len(errs)
    row["valid"] = int(len(errs) == 0)
    if errs:
        row["first_error"] = errs[0]
    changed = 0
    unaffected = [d for d in prob.ids if d not in prob.A0]
    kept = 0
    soc_delta = 0
    moves_delta = 0
    for d in prob.ids:
        orig_full = prob.plan[d]
        orig_suf = orig_full.suffix(prob.t_d)
        new = res.paths[d]
        same = prob.remaining[d] is not None and same_route(orig_suf, new, prob.t_d)
        if not same:
            changed += 1
        elif d in unaffected:
            kept += 1
        a_orig = _last_change(orig_full) or 0
        lc = _last_change(new)
        a_new = lc if lc is not None else min(a_orig, prob.t_d)
        soc_delta += a_new - a_orig
        moves_delta += new.moves() - orig_suf.moves()
    row["replanned"] = changed
    row["replanned_frac"] = changed / len(prob.ids)
    row["preserved_unaffected"] = kept / len(unaffected) if unaffected else 1.0
    row["makespan_delta"] = makespan(res.paths) - makespan(prob.plan)
    row["soc_delta"] = soc_delta
    row["extra_moves"] = moves_delta
    return row
