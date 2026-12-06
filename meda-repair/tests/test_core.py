"""Basic correctness tests. Run: python -m pytest -q  (or: python tests/test_core.py)"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from meda_repair.faults import Fault, build_problem, inject_fault
from meda_repair.instances import make_instance
from meda_repair.metrics import evaluate
from meda_repair.model import Droplet, Instance, Path, shapes_for
from meda_repair.occupancy import Occupancy
from meda_repair.planner import plan_single
from meda_repair.repair import METHODS, repair
from meda_repair.validate import check_plan


def test_single_droplet_straight_line():
    occ = Occupancy(20, 20, 60)
    sh = shapes_for(3)
    p = plan_single(sh, (0, 0, 0), (10, 10, 0), 0, occ)
    assert p is not None and p.end == 10  # diagonal moves: Chebyshev distance


def test_planner_avoids_blocked_cells():
    import numpy as np
    occ = Occupancy(20, 20, 80)
    sh = shapes_for(3, allow_reshape=False)
    blocked = np.zeros((20, 20), bool)
    blocked[8:12, 0:15] = True  # wall with a gap at the top
    p = plan_single(sh, (0, 0, 0), (15, 0, 0), 0, occ, blocked, t_block=0)
    assert p is not None
    for st in p.states[1:]:
        x, y, _ = st
        assert not blocked[x:x + 3, y:y + 3].any()


def test_spacing_respected_between_two_droplets():
    sh = shapes_for(3, allow_reshape=False)
    inst = Instance(20, 20, [Droplet(0, 3, sh, (0, 8, 0), (16, 8, 0)),
                             Droplet(1, 3, sh, (16, 8, 0), (0, 8, 0))], 80)
    occ = Occupancy(20, 20, 80)
    p0 = plan_single(sh, (0, 8, 0), (16, 8, 0), 0, occ)
    occ.add(sh, p0)
    p1 = plan_single(sh, (16, 8, 0), (0, 8, 0), 0, occ)
    assert p1 is not None
    assert check_plan(inst, {0: p0, 1: p1}) == []


def test_validator_catches_collision():
    sh = shapes_for(3, allow_reshape=False)
    inst = Instance(20, 20, [Droplet(0, 3, sh, (0, 0, 0), (0, 0, 0)),
                             Droplet(1, 3, sh, (3, 0, 0), (3, 0, 0))], 20)
    errs = check_plan(inst, {0: Path(0, [(0, 0, 0)]), 1: Path(0, [(3, 0, 0)])})
    assert any("static" in e for e in errs)


def test_all_methods_produce_valid_plans():
    for seed in range(6):
        inst = make_instance("random", 30, 6, seed)
        fault = inject_fault(inst, inst._plan, random.Random(seed), "on_path", 2)
        prob = build_problem(inst, inst._plan, fault, 0)
        for m in METHODS:
            row = evaluate(prob, repair(prob, m, seed=seed))
            if row["success"]:
                assert row["valid"] == 1, (seed, m, row.get("first_error"))


def test_ladder_never_worse_than_naive():
    for seed in range(8):
        inst = make_instance("random", 30, 8, seed)
        fault = inject_fault(inst, inst._plan, random.Random(seed), "on_path", 3, n_faults=2)
        prob = build_problem(inst, inst._plan, fault, 0)
        naive = repair(prob, "naive", seed=seed)
        lad = repair(prob, "ladder", seed=seed)
        if naive.success:
            assert lad.success and lad.level == 1


def test_unaffected_routes_untouched_by_ladder():
    inst = make_instance("random", 60, 10, 3)
    fault = inject_fault(inst, inst._plan, random.Random(3), "on_path", 2)
    prob = build_problem(inst, inst._plan, fault, 0)
    res = repair(prob, "ladder", seed=3)
    assert res.success
    if res.level == 1:
        row = evaluate(prob, res)
        assert row["preserved_unaffected"] == 1.0


def test_benchmark_suites_cover_all_documented_categories():
    from experiments import suite_configs

    names = ["main", "scaling", "ablation", "latency", "random_faults", "smoke"]
    for name in names:
        assert sum(1 for _ in suite_configs(name)) > 0

    smoke = list(suite_configs("smoke"))
    assert {cfg["fault"] for cfg in smoke} >= {"single2x2", "multi3x3"}
    assert all(cfg["variants"] == ["ladder", "global", "naive"] for cfg in smoke)


def test_occupancy_uses_absolute_path_start_time():
    inst = make_instance("random", 30, 4, 9)
    occ = Occupancy(inst.W, inst.H, inst.T_cap)
    sh = [(2, 2)]

    occ.add(sh, Path(10, [(5, 5, 0), (6, 5, 0)]))

    assert not occ.occ[:10].any()
    assert occ.occ[10, 5, 5]
    assert occ.occ[11:, 6, 5].all()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
