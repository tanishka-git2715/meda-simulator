"""Geometry and data model for MEDA droplet routing.

Conventions
-----------
* The chip is a W x H grid of microelectrodes (MCs); x in [0, W), y in [0, H).
* A droplet occupies an axis-aligned rectangle of MCs. Its *state* is
  (x, y, s): the bottom-left anchor and an index into the droplet's shape list.
* Rectangles are half-open: (x0, y0, x1, y1) covers x0 <= x < x1, y0 <= y < y1.
* Fluidic constraint: two droplets must keep a gap of at least GAP MCs
  (Chebyshev) at the same time step (static) and across consecutive time
  steps (dynamic), otherwise they may merge unintentionally.
* Moves: 8-neighbour step (MEDA allows diagonal moves), wait, or reshape in
  place (MEDA can change a droplet's aspect ratio). Translation and reshape
  durations are handled by the planner.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

GAP = 1  # minimum spacing (in MCs) between two droplets

State = Tuple[int, int, int]  # (x, y, shape index)
Rect = Tuple[int, int, int, int]

MOVES_8 = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]  # includes (0,0) = wait


def shapes_for(size: int, allow_reshape: bool = True) -> List[Tuple[int, int]]:
    """Shape list for a droplet whose nominal footprint is size x size.

    Every shape has exactly the nominal footprint area. Index 0 is the nominal
    shape; the remaining factor pairs are ordered by aspect-ratio difference.
    """
    a = size
    if a < 1:
        raise ValueError("droplet size must be positive")
    if not allow_reshape or a < 3:
        return [(a, a)]
    area = a * a
    alternatives = []
    for width in range(1, area + 1):
        if area % width == 0:
            height = area // width
            if width != a or height != a:
                alternatives.append((width, height))
    alternatives.sort(key=lambda shape: (abs(shape[0] - shape[1]), shape))
    return [(a, a), *alternatives]


def reshape_duration(old: Tuple[int, int], new: Tuple[int, int]) -> int:
    """Geometric proxy duration: one step per half-unit of dimension change."""
    if old == new:
        return 0
    return max(1, (abs(old[0] - new[0]) + abs(old[1] - new[1]) + 1) // 2)


def reshape_anchor(x: int, y: int, old: Tuple[int, int], new: Tuple[int, int]) -> Tuple[int, int]:
    """Anchor of the reshaped droplet, keeping its centre roughly fixed."""
    return x + (old[0] - new[0]) // 2, y + (old[1] - new[1]) // 2


def rect_of(shapes: Sequence[Tuple[int, int]], st: State) -> Rect:
    x, y, s = st
    w, h = shapes[s]
    return (x, y, x + w, y + h)


def expand(r: Rect, g: int = GAP) -> Rect:
    return (r[0] - g, r[1] - g, r[2] + g, r[3] + g)


def overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def cheb_rect_dist(a: Rect, b: Rect) -> int:
    """Chebyshev gap between two rectangles (0 if they touch or overlap)."""
    dx = max(0, b[0] - a[2] + 1, a[0] - b[2] + 1)
    dy = max(0, b[1] - a[3] + 1, a[1] - b[3] + 1)
    return max(dx, dy)


def in_bounds(shapes, st: State, W: int, H: int) -> bool:
    x0, y0, x1, y1 = rect_of(shapes, st)
    return x0 >= 0 and y0 >= 0 and x1 <= W and y1 <= H


def rect_hits_cells(r: Rect, cells) -> bool:
    for (cx, cy) in cells:
        if r[0] <= cx < r[2] and r[1] <= cy < r[3]:
            return True
    return False


def legal_step(shapes, a: State, b: State) -> bool:
    """True if b is the next spatial state after a move or reshape."""
    if a[2] == b[2]:
        return abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1
    ax, ay = reshape_anchor(a[0], a[1], shapes[a[2]], shapes[b[2]])
    return (ax, ay) == (b[0], b[1])


@dataclass
class Droplet:
    id: int
    size: int
    shapes: List[Tuple[int, int]]
    start: State
    goal: State

    def __post_init__(self):
        if self.size < 1:
            raise ValueError("droplet size must be positive")
        if not self.shapes or any(w < 1 or h < 1 for w, h in self.shapes):
            raise ValueError("droplet shapes must be non-empty with positive dimensions")
        if len(set(self.shapes)) != len(self.shapes):
            raise ValueError("droplet shapes must be unique")
        if any(w * h != self.size * self.size for w, h in self.shapes):
            raise ValueError("every droplet shape must conserve its nominal footprint area")
        if not (0 <= self.start[2] < len(self.shapes) and 0 <= self.goal[2] < len(self.shapes)):
            raise ValueError("start and goal shape indices must refer to an available shape")


@dataclass(frozen=True)
class ModuleSite:
    id: str
    module_type: str
    region: Rect
    capacity: int = 1


@dataclass(frozen=True)
class Operation:
    id: str
    droplet_id: int
    module_type: str
    duration: int
    dependencies: Tuple[str, ...] = ()


@dataclass
class Path:
    """A droplet trajectory: states[i] is the state at absolute time t0 + i.

    Before t0 the droplet is taken to be at states[0]; after the last state it
    stays parked there forever.
    """
    t0: int
    states: List[State]

    @property
    def end(self) -> int:
        return self.t0 + len(self.states) - 1

    def at(self, t: int) -> State:
        i = t - self.t0
        if i <= 0:
            return self.states[0]
        if i >= len(self.states):
            return self.states[-1]
        return self.states[i]

    def suffix(self, t: int) -> "Path":
        """The part of this path from time t on (parked if already finished)."""
        if t >= self.end:
            return Path(t, [self.states[-1]])
        return Path(t, [self.at(tt) for tt in range(t, self.end + 1)])

    def moves(self) -> int:
        return sum(1 for a, b in zip(self.states, self.states[1:]) if a != b)


def same_route(p: Path, q: Path, t_from: int) -> bool:
    end = max(p.end, q.end, t_from)
    return all(p.at(t) == q.at(t) for t in range(t_from, end + 1))


@dataclass
class Instance:
    W: int
    H: int
    droplets: List[Droplet]
    T_cap: int  # planning horizon (absolute time steps)
    name: str = ""
    modules: List[ModuleSite] = field(default_factory=list)
    operations: List[Operation] = field(default_factory=list)

    def by_id(self) -> Dict[int, Droplet]:
        return {d.id: d for d in self.droplets}


Plan = Dict[int, Path]


def makespan(plan: Plan) -> int:
    return max(p.end for p in plan.values())


def sum_of_costs(plan: Plan) -> int:
    """Sum over droplets of arrival time (time of last state change + 1)."""
    total = 0
    for p in plan.values():
        last = p.t0
        for i in range(1, len(p.states)):
            if p.states[i] != p.states[i - 1]:
                last = p.t0 + i
        total += last
    return total
