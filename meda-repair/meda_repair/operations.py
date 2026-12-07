"""Dependency-aware operation placement and route generation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

from .model import (
    Droplet,
    Instance,
    ModuleSite,
    Operation,
    Path,
    Plan,
    State,
    rect_hits_cells,
    rect_of,
)
from .occupancy import Occupancy
from .planner import plan_single
from .validate import check_plan

if TYPE_CHECKING:
    from .faults import Fault


@dataclass(frozen=True)
class ScheduledOperation:
    operation_id: str
    module_id: str
    start: int
    finish: int
    goal: State


@dataclass
class OperationSchedule:
    success: bool
    plan: Optional[Plan]
    operations: Dict[str, ScheduledOperation]
    error: Optional[str] = None


@dataclass
class OperationRepairSequence:
    success: bool
    plan: Optional[Plan]
    schedule: OperationSchedule
    completed_operations: Dict[str, int]
    failure_index: Optional[int] = None
    error: Optional[str] = None


def _topological_order(
    operations: Sequence[Operation], completed: Dict[str, int]
) -> List[Operation]:
    by_id = {operation.id: operation for operation in operations}
    if len(by_id) != len(operations):
        raise ValueError("operation IDs must be unique")

    incoming = {operation.id: set(operation.dependencies) for operation in operations}
    for operation in operations:
        missing = incoming[operation.id] - by_id.keys() - completed.keys()
        if missing:
            raise ValueError(f"operation {operation.id!r} has unknown dependencies: {sorted(missing)}")
        incoming[operation.id] -= completed.keys()

    # Operations assigned to one droplet are serialized in declaration order.
    previous_for_droplet: Dict[int, str] = {}
    for operation in operations:
        previous = previous_for_droplet.get(operation.droplet_id)
        if previous is not None:
            incoming[operation.id].add(previous)
        previous_for_droplet[operation.droplet_id] = operation.id

    order: List[Operation] = []
    ready = [operation.id for operation in operations if not incoming[operation.id]]
    while ready:
        current = ready.pop(0)
        order.append(by_id[current])
        for operation in operations:
            if current in incoming[operation.id]:
                incoming[operation.id].remove(current)
                if not incoming[operation.id]:
                    ready.append(operation.id)
    if len(order) != len(operations):
        raise ValueError("operation dependencies contain a cycle")
    return order


def _module_anchors(
    module: ModuleSite, shape: Tuple[int, int], W: int, H: int
) -> List[State]:
    x0, y0, x1, y1 = module.region
    width, height = shape
    if x0 < 0 or y0 < 0 or x1 > W or y1 > H or x0 >= x1 or y0 >= y1:
        return []
    return [
        (x, y, 0)
        for x in range(x0, x1 - width + 1)
        for y in range(y0, y1 - height + 1)
    ]


def _reserve_module(occupancy: Occupancy, module: ModuleSite, start: int, finish: int) -> None:
    x0, y0, x1, y1 = module.region
    a, b = max(0, start), min(occupancy.T, finish)
    if a < b:
        occupancy.occ[a:b, x0:x1, y0:y1] += 1
        occupancy.last_change = max(occupancy.last_change, b - 1)


def _blocked_under_start(droplet: Droplet, start: State, blocked_cells) -> Set[Tuple[int, int]]:
    x0, y0, x1, y1 = rect_of(droplet.shapes, start)
    return {
        (x, y)
        for x, y in blocked_cells
        if x0 <= x < x1 and y0 <= y < y1
    }


def _occupancy(
    inst: Instance,
    plan: Dict[int, Path],
    current_droplet: int,
    bookings: Sequence[ScheduledOperation],
    modules: Dict[str, ModuleSite],
) -> Occupancy:
    occ = Occupancy(inst.W, inst.H, inst.T_cap)
    for droplet_id, path in plan.items():
        if droplet_id != current_droplet:
            occ.add(inst.by_id()[droplet_id].shapes, path)
    for booking in bookings:
        _reserve_module(occ, modules[booking.module_id], booking.start, booking.finish)
    return occ


def _available_at(
    module: ModuleSite,
    earliest: int,
    duration: int,
    bookings: Sequence[ScheduledOperation],
) -> int:
    start = earliest
    while True:
        overlapping = [
            booking
            for booking in bookings
            if booking.module_id == module.id
            and booking.start < start + duration
            and start < booking.finish
        ]
        if len(overlapping) < module.capacity:
            return start
        start = min(booking.finish for booking in overlapping)


def _join_path(
    previous: Optional[Path],
    initial: State,
    segment: Path,
    finish: int,
    start_time: int,
) -> Path:
    if previous is None:
        states = [initial] * (segment.t0 - start_time + 1)
        path_start = start_time
    else:
        states = list(previous.states)
        states.extend([states[-1]] * (segment.t0 - previous.end))
        path_start = previous.t0
    states.extend(segment.states[1:])
    states.extend([segment.states[-1]] * (finish - segment.end))
    return Path(path_start, states)


def _evacuate_blocked_droplets(
    inst: Instance,
    paths: Dict[int, Path],
    starts: Dict[int, State],
    bookings: Sequence[ScheduledOperation],
    modules: Dict[str, ModuleSite],
    blocked_cells: Sequence[Tuple[int, int]],
    blocked_mask: Optional[np.ndarray],
    start_time: int,
    t_block: int,
    max_expansions: int,
) -> Optional[str]:
    for droplet in inst.droplets:
        if droplet.id in paths:
            continue
        start = starts[droplet.id]
        if not rect_hits_cells(rect_of(droplet.shapes, start), blocked_cells):
            paths[droplet.id] = Path(start_time, [start])
            continue

        occupied_regions = [module.region for module in modules.values()]
        goals = []
        width, height = droplet.shapes[start[2]]
        for x in range(inst.W - width + 1):
            for y in range(inst.H - height + 1):
                goal = (x, y, start[2])
                region = rect_of(droplet.shapes, goal)
                if rect_hits_cells(region, blocked_cells):
                    continue
                if any(
                    region[0] < r[2] and r[0] < region[2]
                    and region[1] < r[3] and r[1] < region[3]
                    for r in occupied_regions
                ):
                    continue
                distance = max(abs(x - start[0]), abs(y - start[1]))
                goals.append((distance, x, y, goal))
        occupancy = _occupancy(inst, paths, droplet.id, bookings, modules)
        evacuated = None
        for _, _, _, goal in sorted(goals):
            evacuated = plan_single(
                droplet.shapes,
                start,
                goal,
                start_time,
                occupancy,
                blocked_mask,
                t_block,
                first_exempt=True,
                max_expansions=max_expansions,
            )
            if evacuated is not None:
                break
        if evacuated is None:
            return f"no safe parking route for droplet {droplet.id}"
        paths[droplet.id] = evacuated
    return None


def _stage_during_dependency_wait(
    inst: Instance,
    droplet: Droplet,
    source: State,
    previous: Optional[Path],
    available: int,
    ready: int,
    starts: Dict[int, State],
    paths: Dict[int, Path],
    bookings: Sequence[ScheduledOperation],
    modules: Dict[str, ModuleSite],
    blocked_cells: Sequence[Tuple[int, int]],
    blocked_mask: Optional[np.ndarray],
    t_block: int,
    max_expansions: int,
) -> Tuple[State, Optional[Path], bool]:
    if ready <= available:
        return source, previous, True

    occupied_regions = [module.region for module in modules.values()]
    occ = _occupancy(inst, paths, droplet.id, bookings, modules)
    width, height = droplet.shapes[source[2]]
    anchors = []
    for x in range(inst.W - width + 1):
        for y in range(inst.H - height + 1):
            goal = (x, y, source[2])
            region = rect_of(droplet.shapes, goal)
            if rect_hits_cells(region, blocked_cells):
                continue
            if any(
                region[0] < r[2] and r[0] < region[2]
                and region[1] < r[3] and r[1] < region[3]
                for r in occupied_regions
            ):
                continue
            anchors.append(goal)
    if not anchors:
        return source, previous, False

    segment = plan_single(
        droplet.shapes,
        source,
        anchors[0],
        available,
        occ,
        blocked_mask,
        t_block,
        t_limit=ready,
        first_exempt=rect_hits_cells(rect_of(droplet.shapes, source), blocked_cells),
        max_expansions=max_expansions,
        goal_candidates=anchors,
        goal_hold_until=ready,
    )
    if segment is None or segment.end > ready:
        return source, previous, False
    goal = segment.states[-1]
    prefix = _join_path(
        previous, starts[droplet.id], segment, ready, previous.t0 if previous else available
    )
    return goal, prefix, True


def plan_operations(
    inst: Instance,
    operations: Optional[Sequence[Operation]] = None,
    modules: Optional[Sequence[ModuleSite]] = None,
    blocked_cells: Iterable[Tuple[int, int]] = (),
    t_block: int = 0,
    max_expansions: int = 150_000,
    starts: Optional[Dict[int, State]] = None,
    start_time: int = 0,
    completed: Optional[Dict[str, int]] = None,
) -> OperationSchedule:
    """Assign fixed compatible modules, reserve their processing time, and route droplets.

    The route planner remains prioritized and therefore is not complete. A
    dependency- or resource-delayed droplet is routed to a safe staging point
    anywhere on the chip; all output paths are checked together before
    success is reported.
    """
    operations = list(inst.operations if operations is None else operations)
    modules = list(inst.modules if modules is None else modules)
    completed = {} if completed is None else dict(completed)
    starts = {d.id: d.start for d in inst.droplets} if starts is None else dict(starts)
    if start_time < 0 or start_time >= inst.T_cap:
        raise ValueError("start_time must be within the planning horizon")
    if set(starts) != set(inst.by_id()):
        raise ValueError("starts must provide one state for every droplet")
    module_by_id = {module.id: module for module in modules}
    if len(module_by_id) != len(modules):
        raise ValueError("module IDs must be unique")
    droplets = inst.by_id()
    if any(module.capacity != 1 for module in modules):
        raise ValueError("fixed rectangular module sites currently require capacity=1")

    order = _topological_order(operations, completed)
    for operation in order:
        if operation.duration < 1:
            raise ValueError(f"operation {operation.id!r} duration must be positive")
        if operation.droplet_id not in droplets:
            raise ValueError(f"operation {operation.id!r} references an unknown droplet")
        if not any(module.module_type == operation.module_type for module in modules):
            raise ValueError(f"no module supports operation type {operation.module_type!r}")

    paths: Dict[int, Path] = {}
    scheduled: Dict[str, ScheduledOperation] = {}
    bookings: List[ScheduledOperation] = []
    blocked_cells = tuple(blocked_cells)
    blocked_mask = None
    if blocked_cells:
        blocked_mask = np.zeros((inst.W, inst.H), dtype=bool)
        for x, y in blocked_cells:
            if not (0 <= x < inst.W and 0 <= y < inst.H):
                raise ValueError(f"failed cell {(x, y)} lies outside the chip")
            blocked_mask[x, y] = True

    for operation in order:
        droplet = droplets[operation.droplet_id]
        previous = paths.get(droplet.id)
        initial = starts[droplet.id]
        source = previous.at(previous.end) if previous is not None else initial
        available = previous.end if previous is not None else start_time
        dependency_ready = max(
            (
                scheduled[dep].finish if dep in scheduled else completed[dep]
                for dep in operation.dependencies
            ),
            default=start_time,
        )
        earliest = max(available, dependency_ready)
        choices = []
        for module in modules:
            if module.module_type != operation.module_type:
                continue
            mx0, my0, mx1, my1 = module.region
            if any(mx0 <= x < mx1 and my0 <= y < my1 for x, y in blocked_cells):
                continue
            anchors = _module_anchors(module, droplet.shapes[0], inst.W, inst.H)
            initial_departure = _available_at(
                module, earliest, operation.duration, bookings
            )
            occupancy = _occupancy(inst, paths, droplet.id, bookings, module_by_id)
            staged_at = {}
            for goal in anchors:
                if rect_hits_cells(rect_of(droplet.shapes, goal), blocked_cells):
                    continue
                departure = initial_departure
                for _ in range(len(bookings) + 2):
                    if departure not in staged_at:
                        staged_at[departure] = _stage_during_dependency_wait(
                            inst,
                            droplet,
                            source,
                            previous,
                            available,
                            departure,
                            starts,
                            paths,
                            bookings,
                            module_by_id,
                            blocked_cells,
                            blocked_mask,
                            t_block,
                            max_expansions,
                        )
                    route_source, route_prefix, stage_ok = staged_at[departure]
                    if not stage_ok:
                        break
                    segment = plan_single(
                        droplet.shapes,
                        route_source,
                        goal,
                        departure,
                        occupancy,
                        blocked_mask,
                        t_block,
                        first_exempt=rect_hits_cells(
                            rect_of(droplet.shapes, source), blocked_cells
                        ),
                        max_expansions=max_expansions,
                    )
                    if segment is None:
                        break
                    next_departure = _available_at(
                        module, segment.end, operation.duration, bookings
                    )
                    if next_departure == segment.end:
                        finish = segment.end + operation.duration
                        if finish < inst.T_cap:
                            candidate_path = _join_path(
                                route_prefix, initial, segment, finish, start_time
                            )
                            choices.append(
                                (segment.end, finish, module.id, goal, candidate_path)
                            )
                        break
                    departure = max(departure + 1, next_departure)

        if not choices:
            return OperationSchedule(
                False,
                None,
                scheduled,
                f"no feasible route and available compatible module for operation {operation.id!r}",
            )
        arrival, finish, module_id, goal, path = min(
            choices, key=lambda item: (item[0], item[1], item[2], item[3])
        )
        paths[droplet.id] = path
        booking = ScheduledOperation(operation.id, module_id, arrival, finish, goal)
        scheduled[operation.id] = booking
        bookings.append(booking)

    evacuation_error = _evacuate_blocked_droplets(
        inst,
        paths,
        starts,
        bookings,
        module_by_id,
        blocked_cells,
        blocked_mask,
        start_time,
        t_block,
        max_expansions,
    )
    if evacuation_error:
        return OperationSchedule(False, None, scheduled, evacuation_error)
    goals = {
        droplet_id: path.states[-1]
        for droplet_id, path in paths.items()
    }
    exempt_cells = {
        droplet.id: _blocked_under_start(droplet, starts[droplet.id], blocked_cells)
        for droplet in inst.droplets
    }
    errors = check_plan(
        inst,
        paths,
        goals=goals,
        t_check=start_time,
        blocked=blocked_cells,
        t_block=t_block,
        exempt_cells=exempt_cells,
    )
    if errors:
        return OperationSchedule(False, None, scheduled, f"invalid prioritized route plan: {errors[0]}")
    return OperationSchedule(True, paths, scheduled)


def repair_operation_faults(
    inst: Instance,
    initial: OperationSchedule,
    faults: Sequence["Fault"],
    latency: int = 0,
    max_expansions: int = 150_000,
) -> OperationRepairSequence:
    """Replan all unfinished operations after each ordered, non-overlapping fault.

    Faults that arrive before the prior fault is detected are rejected because
    this simulator has no controller model for overlapping detection windows.
    """
    from .faults import Fault, build_problem

    if not initial.success or initial.plan is None:
        raise ValueError("initial operation schedule must be successful")
    if latency < 0:
        raise ValueError("latency must be non-negative")
    current_plan = initial.plan
    current_schedule = initial
    completed: Dict[str, int] = {}
    all_operations = list(inst.operations)
    all_modules = {module.id: module for module in inst.modules}
    cumulative_cells = set()
    fault_events: List[Tuple[int, set]] = []
    current_time = 0

    grouped: Dict[int, Set[Tuple[int, int]]] = {}
    modes: Dict[int, str] = {}
    for fault in faults:
        if fault.t_f < 0 or not fault.cells or any(
            not (0 <= x < inst.W and 0 <= y < inst.H) for x, y in fault.cells
        ):
            raise ValueError("fault time and cells must be non-negative and in bounds")
        grouped.setdefault(fault.t_f, set()).update(fault.cells)
        modes.setdefault(fault.t_f, fault.mode)

    for index, fault_time in enumerate(sorted(grouped)):
        fault = Fault(fault_time, sorted(grouped[fault_time]), modes[fault_time])
        if index > 0 and fault.t_f <= current_time:
            return OperationRepairSequence(
                False,
                current_plan,
                current_schedule,
                completed,
                index,
                "fault detection windows overlap; choose a later fault time or model overlapping detection",
            )
        cumulative_cells.update(fault.cells)
        fault_events.append((fault.t_f, set(fault.cells)))
        event = Fault(fault.t_f, sorted(cumulative_cells), fault.mode)
        problem = build_problem(inst, current_plan, event, latency)
        current_time = problem.t_d

        for operation_id, booking in current_schedule.operations.items():
            module = all_modules[booking.module_id]
            x0, y0, x1, y1 = module.region
            module_failed_during_operation = any(
                booking.start <= event_time < booking.finish
                and any(x0 <= x < x1 and y0 <= y < y1 for x, y in cells)
                for event_time, cells in fault_events
            )
            if booking.finish <= current_time and not module_failed_during_operation:
                completed[operation_id] = booking.finish

        remaining = [
            operation
            for operation in all_operations
            if operation.id not in completed
        ]
        next_schedule = plan_operations(
            inst,
            operations=remaining,
            starts=problem.starts,
            start_time=current_time,
            completed=completed,
            blocked_cells=cumulative_cells,
            t_block=current_time - 1,
            max_expansions=max_expansions,
        )
        if not next_schedule.success or next_schedule.plan is None:
            return OperationRepairSequence(
                False,
                None,
                next_schedule,
                completed,
                index,
                next_schedule.error,
            )
        current_schedule = next_schedule
        current_plan = next_schedule.plan

    return OperationRepairSequence(True, current_plan, current_schedule, completed)
