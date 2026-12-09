"""Basic correctness tests. Run: python -m pytest -q  (or: python tests/test_core.py)"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from meda_repair.faults import (
    Fault,
    build_problem,
    execute_until_detection,
    inject_fault,
    repair_fault_sequence,
)
from meda_repair.instances import make_instance
from meda_repair.metrics import evaluate
from meda_repair.model import (
    Droplet,
    Instance,
    ModuleSite,
    Operation,
    Path,
    rect_hits_cells,
    rect_of,
    reshape_duration,
    shapes_for,
)
from meda_repair.occupancy import Occupancy
from meda_repair.planner import plan_single
from meda_repair.repair import METHODS, _paths_conflict, repair
from meda_repair.operations import plan_operations, repair_operation_faults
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


def test_mapf_lns2_adaptation_returns_valid_fault_repair():
    seed = 865944
    inst = make_instance("random", 30, 6, seed)
    fault = inject_fault(inst, inst._plan, random.Random(seed + 99), "on_path", 2)
    prob = build_problem(inst, inst._plan, fault, 0)

    result = repair(prob, "mapf_lns2", seed=seed)
    repeated = repair(prob, "mapf_lns2", seed=seed)

    assert result.success
    assert result.attempts > 0
    assert repeated.success == result.success
    assert repeated.paths == result.paths
    assert check_plan(
        inst, result.paths, goals=prob.goals, t_check=prob.t_d,
        blocked=prob.fault.cells, t_block=prob.fault.t_f,
        exempt_first=prob.exempt_pairs, exempt_cells=prob.exempt_cells,
    ) == []


def test_conflict_detection_includes_in_progress_reshape_footprints():
    shapes_a = [(4, 4), (16, 1)]
    shapes_b = [(1, 1)]
    path_a = Path(0, [(8, 0, 0)] * 8 + [(2, 1, 1)])
    path_b = Path(0, [(5, 2, 0)])

    assert _paths_conflict(shapes_a, path_a, shapes_b, path_b, 0)


def test_mapf_lns2_does_not_report_invalid_repair_as_success():
    seed = 8_656_510
    inst = make_instance("random", 30, 4, seed)
    fault = inject_fault(inst, inst._plan, random.Random(seed + 99), "on_path", 2)
    prob = build_problem(inst, inst._plan, fault, 0)

    result = repair(prob, "mapf_lns2", seed=seed)

    assert not result.success or check_plan(
        inst, result.paths, goals=prob.goals, t_check=prob.t_d,
        blocked=prob.fault.cells, t_block=prob.fault.t_f,
        exempt_first=prob.exempt_pairs, exempt_cells=prob.exempt_cells,
    ) == []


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

    names = ["main", "foundation", "scaling", "ablation", "latency", "random_faults", "smoke"]
    for name in names:
        assert sum(1 for _ in suite_configs(name)) > 0

    smoke = list(suite_configs("smoke"))
    assert {cfg["fault"] for cfg in smoke} >= {"single2x2", "multi3x3"}
    assert all(cfg["variants"] == ["ladder", "global", "naive", "mapf_lns2"] for cfg in smoke)


def test_occupancy_uses_absolute_path_start_time():
    inst = make_instance("random", 30, 4, 9)
    occ = Occupancy(inst.W, inst.H, inst.T_cap)
    sh = [(2, 2)]

    occ.add(sh, Path(10, [(5, 5, 0), (6, 5, 0)]))

    assert not occ.occ[:10].any()
    assert occ.occ[10, 5, 5]
    assert occ.occ[11:, 6, 5].all()


def test_reshape_shapes_preserve_exact_footprint_area():
    for size in (3, 4, 5):
        shapes = shapes_for(size)
        assert shapes[0] == (size, size)
        assert all(width * height == size * size for width, height in shapes)


def test_reshape_duration_proxy_changes_with_geometry_and_planner_reserves_interval():
    assert reshape_duration((6, 2), (2, 6)) == 4
    assert reshape_duration((2, 3), (3, 2)) == 1

    shapes = [(3, 3), (1, 9)]
    start = (4, 4, 0)
    goal = (5, 1, 1)
    path = plan_single(shapes, start, goal, 0, Occupancy(16, 16, 30))

    assert path is not None
    assert path.end == reshape_duration(shapes[0], shapes[1])
    assert path.states[:-1] == [start] * path.end
    occ = Occupancy(16, 16, 30)
    occ.add(shapes, path)
    assert occ.occ[1, 5, 1] > 0
    assert occ.occ[path.end, 5, 1] > 0


def test_validator_rejects_reshape_that_finishes_before_proxy_duration():
    shapes = [(3, 3), (1, 9)]
    inst = Instance(
        16,
        16,
        [Droplet(0, 3, shapes, (4, 4, 0), (5, 1, 1))],
        20,
    )
    short_path = Path(0, [(4, 4, 0), (5, 1, 1)])

    errors = check_plan(inst, {0: short_path})

    assert any("reshape is shorter" in error for error in errors)


def test_fault_during_reshape_reservation_stops_transition():
    shapes = [(3, 3), (1, 9)]
    droplet = Droplet(0, 3, shapes, (4, 4, 0), (5, 1, 1))
    inst = Instance(16, 16, [droplet], 20)
    path = Path(0, [(4, 4, 0)] * 4 + [(5, 1, 1)])

    _t_d, _states, stuck, _violations, _merged = execute_until_detection(
        inst, {0: path}, Fault(2, [(5, 2)]), latency=1
    )

    assert stuck == {0}


def test_droplet_rejects_nonconserving_custom_shapes():
    import pytest

    with pytest.raises(ValueError, match="conserve"):
        Droplet(0, 3, [(3, 3), (2, 5)], (0, 0, 0), (0, 0, 0))


def test_faulted_start_is_replanned_off_dead_cells_without_reentry():
    shapes = shapes_for(2, allow_reshape=False)
    droplet = Droplet(0, 2, shapes, (2, 2, 0), (8, 8, 0))
    inst = Instance(16, 16, [droplet], 40)
    path = Path(0, [(2, 2, 0)] * 3 + [(x, x, 0) for x in range(3, 9)])
    fault = Fault(1, [(2, 2)])
    prob = build_problem(inst, {0: path}, fault)

    assert 0 in prob.A0
    result = repair(prob, "ladder")

    assert result.success and result.paths is not None
    assert all(
        not rect_hits_cells(rect_of(shapes, result.paths[0].at(t)), fault.cells)
        for t in range(prob.t_d + 1, result.paths[0].end + 1)
    )


def test_operation_scheduler_reschedules_to_compatible_module_and_propagates_dependencies():
    shapes = shapes_for(2, allow_reshape=False)
    inst = Instance(
        24,
        24,
        [Droplet(0, 2, shapes, (0, 0, 0), (0, 0, 0))],
        100,
        modules=[
            ModuleSite("failed-site", "mix", (8, 8, 12, 12)),
            ModuleSite("available-site", "mix", (15, 15, 20, 20)),
            ModuleSite("detector", "detect", (2, 15, 7, 20)),
        ],
        operations=[
            Operation("mix-1", 0, "mix", 3),
            Operation("detect-1", 0, "detect", 2, ("mix-1",)),
        ],
    )

    schedule = plan_operations(inst, blocked_cells={(9, 9)})

    assert schedule.success, schedule.error
    assert schedule.operations["mix-1"].module_id == "available-site"
    assert schedule.operations["detect-1"].start >= schedule.operations["mix-1"].finish
    assert schedule.operations["detect-1"].finish - schedule.operations["detect-1"].start == 2
    assert schedule.plan[0].end == schedule.operations["detect-1"].finish


def test_route_only_repair_rejects_instances_with_operation_constraints():
    import pytest

    shapes = shapes_for(2, allow_reshape=False)
    inst = Instance(
        20,
        20,
        [Droplet(0, 2, shapes, (0, 0, 0), (0, 0, 0))],
        80,
        modules=[ModuleSite("mix", "mix", (8, 8, 12, 12))],
        operations=[Operation("mix-1", 0, "mix", 2)],
    )
    schedule = plan_operations(inst)
    assert schedule.success, schedule.error
    problem = build_problem(inst, schedule.plan, Fault(1, [(2, 2)]))

    with pytest.raises(ValueError, match="repair_operation_faults"):
        repair(problem, "ladder")


def test_module_capacity_is_reserved_until_operation_finish():
    shapes = shapes_for(2, allow_reshape=False)
    inst = Instance(
        28,
        24,
        [
            Droplet(0, 2, shapes, (0, 0, 0), (0, 0, 0)),
            Droplet(1, 2, shapes, (26, 0, 0), (26, 0, 0)),
        ],
        120,
        modules=[ModuleSite("mix", "mix", (12, 10, 17, 17))],
        operations=[
            Operation("mix-a", 0, "mix", 5),
            Operation("mix-b", 1, "mix", 3),
        ],
    )

    schedule = plan_operations(inst)

    assert schedule.success, schedule.error
    first, second = schedule.operations["mix-a"], schedule.operations["mix-b"]
    assert second.start >= first.finish


def test_dependent_droplet_waits_at_a_safe_staging_region():
    shapes = shapes_for(2, allow_reshape=False)
    inst = Instance(
        30,
        24,
        [
            Droplet(0, 2, shapes, (0, 0, 0), (0, 0, 0)),
            Droplet(1, 2, shapes, (26, 0, 0), (26, 0, 0)),
        ],
        100,
        modules=[
            ModuleSite("mix", "mix", (8, 8, 12, 12)),
            ModuleSite("detect", "detect", (20, 12, 25, 18)),
        ],
        operations=[
            Operation("mix-1", 0, "mix", 3),
            Operation("detect-1", 1, "detect", 2, ("mix-1",)),
        ],
    )

    schedule = plan_operations(inst)

    assert schedule.success, schedule.error
    assert schedule.operations["detect-1"].start >= schedule.operations["mix-1"].finish
    staging = rect_of(shapes, schedule.plan[1].at(schedule.operations["mix-1"].finish - 1))
    assert all(
        not (
            staging[0] < module.region[2]
            and module.region[0] < staging[2]
            and staging[1] < module.region[3]
            and module.region[1] < staging[3]
        )
        for module in inst.modules
    )


def test_operation_fault_sequence_replans_remaining_dependency_graph():
    shapes = shapes_for(2, allow_reshape=False)
    inst = Instance(
        24,
        24,
        [Droplet(0, 2, shapes, (0, 0, 0), (0, 0, 0))],
        100,
        modules=[
            ModuleSite("mix", "mix", (8, 8, 12, 12)),
            ModuleSite("detect", "detect", (15, 15, 20, 20)),
        ],
        operations=[
            Operation("mix-1", 0, "mix", 2),
            Operation("detect-1", 0, "detect", 2, ("mix-1",)),
        ],
    )
    initial = plan_operations(inst)
    assert initial.success, initial.error

    result = repair_operation_faults(
        inst,
        initial,
        [Fault(2, [(3, 3)]), Fault(8, [(6, 6)])],
    )

    assert result.success, result.error
    assert result.plan is not None
    assert result.schedule.operations["detect-1"].start >= result.schedule.operations["mix-1"].finish
    assert set(result.completed_operations).issubset({"mix-1", "detect-1"})


def test_module_failure_reassigns_operation_and_delays_downstream_dependency():
    shapes = shapes_for(2, allow_reshape=False)
    inst = Instance(
        24,
        24,
        [Droplet(0, 2, shapes, (0, 0, 0), (0, 0, 0))],
        100,
        modules=[
            ModuleSite("primary", "mix", (8, 8, 12, 12)),
            ModuleSite("backup", "mix", (14, 8, 18, 12)),
            ModuleSite("detector", "detect", (10, 14, 14, 18)),
        ],
        operations=[
            Operation("mix-1", 0, "mix", 3),
            Operation("detect-1", 0, "detect", 2, ("mix-1",)),
        ],
    )
    initial = plan_operations(inst)
    assert initial.success, initial.error
    mix = initial.operations["mix-1"]
    assert mix.module_id == "primary"

    repaired = repair_operation_faults(
        inst,
        initial,
        [Fault(mix.start + 1, [(11, 11)])],
    )

    assert repaired.success, repaired.error
    assert repaired.schedule.operations["mix-1"].module_id == "backup"
    assert repaired.schedule.operations["detect-1"].start >= repaired.schedule.operations["mix-1"].finish
    assert repaired.schedule.operations["detect-1"].start > initial.operations["detect-1"].start


def test_route_fault_sequence_handles_distinct_failure_times():
    shapes = shapes_for(2, allow_reshape=False)
    droplet = Droplet(0, 2, shapes, (0, 0, 0), (15, 15, 0))
    inst = Instance(20, 20, [droplet], 80)
    initial = plan_single(shapes, droplet.start, droplet.goal, 0, Occupancy(20, 20, 80))
    assert initial is not None

    result = repair_fault_sequence(
        inst,
        {0: initial},
        [Fault(2, [(3, 3)]), Fault(8, [(10, 10)])],
    )

    assert result.success, result.error
    assert result.paths is not None
    assert len(result.repairs) == 2


def test_route_fault_sequence_rejects_overlapping_detection_windows():
    shapes = shapes_for(2, allow_reshape=False)
    droplet = Droplet(0, 2, shapes, (0, 0, 0), (15, 15, 0))
    inst = Instance(20, 20, [droplet], 80)
    initial = plan_single(shapes, droplet.start, droplet.goal, 0, Occupancy(20, 20, 80))
    assert initial is not None

    result = repair_fault_sequence(
        inst,
        {0: initial},
        [Fault(2, [(3, 3)]), Fault(4, [(4, 4)])],
        latency=2,
    )

    assert not result.success
    assert "overlap" in result.error


def test_completed_droplet_is_evacuated_when_its_module_fails():
    shapes = shapes_for(2, allow_reshape=False)
    inst = Instance(
        20,
        20,
        [Droplet(0, 2, shapes, (0, 0, 0), (0, 0, 0))],
        80,
        modules=[ModuleSite("mix", "mix", (8, 8, 12, 12))],
        operations=[Operation("mix-1", 0, "mix", 1)],
    )
    initial = plan_operations(inst)
    assert initial.success, initial.error
    finish = initial.operations["mix-1"].finish
    result = repair_operation_faults(inst, initial, [Fault(finish + 1, [(9, 9)])])

    assert result.success, result.error
    assert result.completed_operations["mix-1"] == finish
    assert not rect_hits_cells(rect_of(shapes, result.plan[0].states[-1]), [(9, 9)])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
