"""Time-indexed occupancy grid and fast per-shape feasibility masks."""
from __future__ import annotations

from typing import Dict, Iterable, Optional, Sequence, Tuple

import numpy as np

from .model import GAP, Path, State, rect_of, reshape_duration


class Occupancy:
    """occ[t, x, y] = number of (reserved) droplets covering MC (x, y) at time t.

    Paths are parked after their last state, so occupancy for t >= T is taken to
    equal occupancy at T - 1.
    """

    def __init__(self, W: int, H: int, T: int):
        self.W, self.H, self.T = W, H, T
        self.occ = np.zeros((T, W, H), dtype=np.int16)
        self.last_change = 0  # last time step at which occupancy changes

    def copy(self) -> "Occupancy":
        o = Occupancy.__new__(Occupancy)
        o.W, o.H, o.T = self.W, self.H, self.T
        o.occ = self.occ.copy()
        o.last_change = self.last_change
        return o

    def add(self, shapes, path: Path, sign: int = 1) -> None:
        T = self.T
        if path is None:
            return
        start = max(0, min(path.t0, T))
        if start >= T:
            return
        runs = []  # (t_a, t_b, state), half-open in time
        cur = path.at(start)
        ta = start
        for t in range(start + 1, min(path.end + 1, T)):
            st = path.at(t)
            if st != cur:
                if st[2] != cur[2]:
                    duration = reshape_duration(shapes[cur[2]], shapes[st[2]])
                    transition_start = max(start, t - duration + 1)
                    x0, y0, x1, y1 = rect_of(shapes, st)
                    if transition_start < t:
                        self.occ[transition_start:t, x0:x1, y0:y1] += sign
                runs.append((ta, t, cur))
                cur, ta = st, t
        runs.append((ta, T, cur))
        for (a, b, st) in runs:
            x0, y0, x1, y1 = rect_of(shapes, st)
            self.occ[a:b, x0:x1, y0:y1] += sign
        if sign > 0:
            self.last_change = max(self.last_change, min(path.end, T - 1))


class MaskCache:
    """Lazily computed feasibility masks for one droplet against an Occupancy.

    free(t, s)[x][y]  -> expanded footprint of shape s at (x, y) is clear of all
                         reserved droplets at time t.
    ok(t, s)[x][y]    -> the droplet may *be* at (x, y, s) at time t, having
                         moved there from time t-1: free at t, free at t-1
                         (dynamic constraint) and not on a blocked MC (if the
                         block is active at t).
    """

    def __init__(self, occ: Occupancy, shapes: Sequence[Tuple[int, int]],
                 blocked_mask: Optional[np.ndarray] = None, t_block: int = 10**9,
                 gap: int = GAP):
        self.o = occ
        self.shapes = list(shapes)
        self.t_block = t_block
        W, H = occ.W, occ.H
        self.dims = []
        self.idx = []
        self.blockfree = []
        if blocked_mask is not None:
            bI = np.zeros((W + 1, H + 1), dtype=np.int32)
            bI[1:, 1:] = blocked_mask.astype(np.int32).cumsum(0).cumsum(1)
        for (w, h) in self.shapes:
            nx, ny = W - w + 1, H - h + 1
            self.dims.append((nx, ny))
            ax = np.arange(nx)
            ay = np.arange(ny)
            X0 = np.clip(ax - gap, 0, W)[:, None]
            X1 = np.clip(ax + w + gap, 0, W)[:, None]
            Y0 = np.clip(ay - gap, 0, H)[None, :]
            Y1 = np.clip(ay + h + gap, 0, H)[None, :]
            self.idx.append((X0, X1, Y0, Y1))
            if blocked_mask is not None:
                rx0, rx1 = ax[:, None], (ax + w)[:, None]
                ry0, ry1 = ay[None, :], (ay + h)[None, :]
                s = bI[rx1, ry1] - bI[rx0, ry1] - bI[rx1, ry0] + bI[rx0, ry0]
                self.blockfree.append(s == 0)
            else:
                self.blockfree.append(np.ones((nx, ny), dtype=bool))
        self._integral: Dict[int, np.ndarray] = {}
        self._free_np: Dict[Tuple[int, int], np.ndarray] = {}
        self._free: Dict[Tuple[int, int], list] = {}
        self._ok: Dict[Tuple[int, int], list] = {}
        self._okfirst: Dict[Tuple[int, int], list] = {}

    def _tt(self, t: int) -> int:
        return min(max(t, 0), self.o.T - 1)

    def _integ(self, t: int) -> np.ndarray:
        t = self._tt(t)
        I = self._integral.get(t)
        if I is None:
            b = (self.o.occ[t] > 0).astype(np.int32)
            I = np.zeros((self.o.W + 1, self.o.H + 1), dtype=np.int32)
            I[1:, 1:] = b.cumsum(0).cumsum(1)
            self._integral[t] = I
        return I

    def free_np(self, t: int, s: int) -> np.ndarray:
        key = (self._tt(t), s)
        m = self._free_np.get(key)
        if m is None:
            I = self._integ(t)
            X0, X1, Y0, Y1 = self.idx[s]
            m = (I[X1, Y1] - I[X0, Y1] - I[X1, Y0] + I[X0, Y0]) == 0
            self._free_np[key] = m
        return m

    def free(self, t: int, s: int) -> list:
        key = (self._tt(t), s)
        m = self._free.get(key)
        if m is None:
            m = self.free_np(t, s).tolist()
            self._free[key] = m
        return m

    def ok(self, t: int, s: int) -> list:
        key = (min(t, self.o.T), s)  # all t >= T share one mask (parked world)
        m = self._ok.get(key)
        if m is None:
            a = self.free_np(t, s) & self.free_np(t - 1, s)
            if t > self.t_block:
                a = a & self.blockfree[s]
            m = a.tolist()
            self._ok[key] = m
        return m

    def ok_first(self, t: int, s: int) -> list:
        """Like ok() but without the dynamic constraint (used only for the
        first move out of a start state that already violates spacing)."""
        key = (min(t, self.o.T), s)
        m = self._okfirst.get(key)
        if m is None:
            a = self.free_np(t, s)
            if t > self.t_block:
                a = a & self.blockfree[s]
            m = a.tolist()
            self._okfirst[key] = m
        return m

    def reshape_ok(self, t: int, old: State, new: State, duration: int,
                   first_exempt: bool = False) -> bool:
        """Check the old/new footprint union throughout a reshape interval."""
        ox, oy, os = old
        nx, ny, ns = new
        for offset in range(1, duration + 1):
            tick = t + offset
            first = first_exempt and offset == 1
            for x, y, shape in ((ox, oy, os), (nx, ny, ns)):
                if not self.free_np(tick, shape)[x, y]:
                    return False
                if not first and not self.free_np(tick - 1, shape)[x, y]:
                    return False
                if tick > self.t_block and not self.blockfree[shape][x, y]:
                    if shape == ns or not first_exempt:
                        return False
        return True

    def goal_clear_from(self, goal, t0: int) -> Optional[int]:
        """Earliest time >= t0 from which the goal's expanded footprint stays
        clear forever; None if it is never clear (occupied at the horizon)."""
        gx, gy, gs = goal
        w, h = self.shapes[gs]
        x0, y0 = max(gx - GAP, 0), max(gy - GAP, 0)
        x1, y1 = min(gx + w + GAP, self.o.W), min(gy + h + GAP, self.o.H)
        col = self.o.occ[:, x0:x1, y0:y1].reshape(self.o.T, -1).any(axis=1)
        if col[-1]:
            return None
        bad = np.nonzero(col[t0:])[0]
        return t0 + int(bad[-1]) + 1 if len(bad) else t0

    def goal_clear_times(
        self, shape: int, t0: int, clear_through: Optional[int] = None
    ) -> np.ndarray:
        """Return earliest clear times, permanently or through a finite deadline."""
        nx, ny = self.dims[shape]
        earliest = np.zeros((nx, ny), dtype=np.int32)
        if t0 >= self.o.T:
            earliest.fill(-1)
            return earliest
        end = self.o.T - 1 if clear_through is None else min(clear_through, self.o.T - 1)
        last_bad = np.full((nx, ny), -1, dtype=np.int32)
        for tick in range(max(t0, 0), end + 1):
            free = self.free_np(tick, shape)
            last_bad[~free] = tick
        earliest[:] = np.maximum(last_bad + 1, t0)
        earliest[earliest > end] = -1
        return earliest

    def goal_blocked(self, goal) -> bool:
        gx, gy, gs = goal
        nx, ny = self.dims[gs]
        if not (0 <= gx < nx and 0 <= gy < ny):
            return True
        return not bool(self.blockfree[gs][gx, gy])
