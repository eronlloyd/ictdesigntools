"""Gravity-style circle packing for cable cross-section diagrams.

Cables are dropped one at a time (largest first) to the lowest free spot, touching the
container wall or other cables, so the picture looks like cables resting in a run.
Containers decide what "inside" means: a round conduit bore or an open-top tray.

Coordinates are in inches with y pointing down, matching SVG.
"""

import heapq
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

EPS = 1e-7

Placed = tuple[float, float, float, int]  # x, y, radius, line index


class Container(Protocol):
    def seed(self, r: float) -> tuple[float, float] | None: ...
    def anchors(self, r: float) -> list[tuple[float, float]]: ...
    def wall_candidates(self, x: float, y: float, rj: float, r: float): ...
    def contains(self, x: float, y: float, r: float) -> bool: ...


def intersections(x0, y0, r0, x1, y1, r1):
    """Intersection points of two circles (0, 1 or 2 points)."""
    dx, dy = x1 - x0, y1 - y0
    d = math.hypot(dx, dy)
    if d < 1e-12 or d > r0 + r1 + EPS or d < abs(r0 - r1) - EPS:
        return []
    a = (r0 * r0 - r1 * r1 + d * d) / (2 * d)
    h = math.sqrt(max(r0 * r0 - a * a, 0.0))
    xm, ym = x0 + a * dx / d, y0 + a * dy / d
    return [(xm + h * dy / d, ym - h * dx / d), (xm - h * dy / d, ym + h * dx / d)]


@dataclass(frozen=True, slots=True)
class CircleContainer:
    """A round bore centered on the origin."""

    radius: float

    def seed(self, r):
        return (0.0, self.radius - r) if r <= self.radius + EPS else None

    def anchors(self, r):
        return []

    def wall_candidates(self, x, y, rj, r):
        return intersections(0.0, 0.0, self.radius - r, x, y, rj + r)

    def contains(self, x, y, r):
        return x * x + y * y <= (self.radius - r + EPS) ** 2


@dataclass(frozen=True, slots=True)
class RectContainer:
    """An open-top box: floor at ``bottom``, side walls at +-half_width, usable from ``top``."""

    half_width: float
    top: float
    bottom: float

    def seed(self, r):
        fits = 2 * r <= 2 * self.half_width + EPS and 2 * r <= self.bottom - self.top + EPS
        return (0.0, self.bottom - r) if fits else None

    def anchors(self, r):
        if self.seed(r) is None:
            return []
        y = self.bottom - r
        return [(-self.half_width + r, y), (self.half_width - r, y)]  # floor corners

    def wall_candidates(self, x, y, rj, r):
        reach = rj + r
        points = []
        floor = self.bottom - r
        if abs(floor - y) <= reach:
            dx = math.sqrt(reach * reach - (floor - y) ** 2)
            points += [(x - dx, floor), (x + dx, floor)]
        for wall in (-self.half_width + r, self.half_width - r):
            if abs(wall - x) <= reach:
                dy = math.sqrt(reach * reach - (wall - x) ** 2)
                points += [(wall, y - dy), (wall, y + dy)]
        return points

    def contains(self, x, y, r):
        return (
            abs(x) <= self.half_width - r + EPS and self.top + r - EPS <= y <= self.bottom - r + EPS
        )


class _Grid:
    """Uniform grid over placed circles, for neighbor lookups in roughly constant time."""

    def __init__(self, cell: float):
        self.cell = cell
        self.cells: dict[tuple[int, int], list[Placed]] = {}

    def add(self, item: Placed):
        self.cells.setdefault(self._key(item[0], item[1]), []).append(item)

    def _key(self, x: float, y: float) -> tuple[int, int]:
        return math.floor(x / self.cell), math.floor(y / self.cell)

    def near(self, x: float, y: float, cells: int = 1):
        kx, ky = self._key(x, y)
        for i in range(kx - cells, kx + cells + 1):
            for j in range(ky - cells, ky + cells + 1):
                yield from self.cells.get((i, j), ())


def _sort_key(point: tuple[float, float]):
    return (-round(point[1], 9), abs(point[0]))


def _candidates_for(container: Container, grid: _Grid, item: Placed, r: float):
    """Spots of radius r touching ``item`` and the wall or another nearby circle."""
    xj, yj, rj, _ = item
    points = list(container.wall_candidates(xj, yj, rj, r))
    for xk, yk, rk, _ in grid.near(xj, yj, cells=2):
        if (xk, yk) != (xj, yj) and math.hypot(xj - xk, yj - yk) <= rj + rk + 2 * r:
            points += intersections(xj, yj, rj + r, xk, yk, rk + r)
    return points


def _free(container: Container, grid: _Grid, x: float, y: float, r: float) -> bool:
    return container.contains(x, y, r) and all(
        math.hypot(x - xj, y - yj) >= rj + r - EPS for xj, yj, rj, _ in grid.near(x, y)
    )


def _pack(container: Container, radii: tuple[tuple[float, int], ...]):
    """Drop circles (largest first) to the lowest free spot.

    Candidate spots are kept in a heap per radius. A spot that is blocked stays blocked
    (circles are only ever added), so it is discarded for good; placing a circle adds only
    the spots that touch it. That keeps large loads fast.
    """
    items = sorted(radii, key=lambda item: -item[0])
    placed: list[Placed] = []
    unplaced = 0
    if not items:
        return (), 0
    grid = _Grid(2 * items[0][0] + EPS)
    heap: list = []
    heap_radius = None

    for r, index in items:
        if not placed:
            spot = container.seed(r)
            if spot is None or not container.contains(*spot, r):
                unplaced += 1
                continue
        else:
            if r != heap_radius:  # new size: rebuild its candidate spots from what is placed
                heap_radius = r
                points = list(container.anchors(r))
                for item in placed:
                    points += _candidates_for(container, grid, item, r)
                heap = [(_sort_key(pt), pt) for pt in points]
                heapq.heapify(heap)
            spot = None
            while heap:
                _, (x, y) = heapq.heappop(heap)
                if _free(container, grid, x, y, r):
                    spot = (x, y)
                    break
            if spot is None:
                unplaced += 1
                continue
        item = (spot[0], spot[1], r, index)
        grid.add(item)
        placed.append(item)
        if heap_radius == r:
            for pt in _candidates_for(container, grid, item, r):
                heapq.heappush(heap, (_sort_key(pt), pt))
    return tuple(placed), unplaced


@lru_cache(maxsize=256)
def pack(container: CircleContainer | RectContainer, radii: tuple[tuple[float, int], ...]):
    """Pack (radius, line_index) items, largest first. Returns (placed, unplaced_count)."""
    return _pack(container, radii)
