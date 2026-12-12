"""Cable routes through a layout's pathways: where each rack drops out of a pathway, and the
shortest route and its length from one rack to another.

The pathways of a ``spaces.floor.Layout`` form a network. Each pathway runs along its
centerline at its own elevation. Pathways of the same kind (overhead or underfloor, never
power) join where their centerlines meet or cross in plan, with a rise or drop between their
elevations. A rack joins the network where a pathway passes over (or under) it. That point is
its drop-out, and the cable rises or drops between it and the top of the rack (or the floor).

``route(layout, a, b)`` finds the shortest route between two racks and gives its length,
horizontal and vertical, with ``slack_m`` added at each end for the service loop and the
run inside the rack. ``lengths(layout, to)`` gives the route from every rack to one rack,
such as the MDA's, for a first estimate of cable lengths. ``floor_plan(routes=...)`` draws
the routes.

>>> from ictdesigntools.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesigntools.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Room", rect(0, 0, 12000, 9600)))
>>> cab = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> a = lay.place(cab, 1200, 1330)
>>> b = lay.place(cab, 6000, 1330)
>>> lay.pathways.append(Pathway("Tray", ((600, 1865), (9000, 1865)), 300, 2700))
>>> r = route(lay, a, b)
>>> round(r.horizontal_m, 2), round(r.vertical_m, 2)
(4.8, 1.4)
"""

import heapq
import itertools
from dataclasses import dataclass

from ..geometry.plan import boxes_overlap, grow_box
from .floor import Layout, Pathway, PlacedRack, Point
from .rack_views import frame

_EPS = 1e-6


@dataclass(frozen=True, slots=True)
class Drop:
    """Where a rack meets a pathway: the point on the pathway's centerline over (or under) the
    rack, and the rise or drop between them in mm."""

    rack: int  # index into layout.racks
    pathway: str
    point: Point
    vertical_mm: float
    index: int = -1  # the pathway's index into layout.pathways


@dataclass(frozen=True, slots=True)
class Route:
    """A cable route between two racks: its plan ``points`` (rack, drop-out, turns and
    junctions, drop-out, rack), the pathways it runs in, and its length in meters: horizontal,
    vertical, the slack at both ends and the total."""

    a: int
    b: int
    points: tuple[Point, ...]
    pathways: tuple[str, ...]
    horizontal_m: float
    vertical_m: float
    slack_m: float

    @property
    def length_m(self) -> float:
        return round(self.horizontal_m + self.vertical_m + self.slack_m, 3)


def _segments(w: Pathway) -> list[tuple[Point, Point]]:
    return list(zip(w.points, w.points[1:], strict=False))


def _project(p: Point, a: Point, b: Point) -> Point:
    """The nearest point to ``p`` on the segment from ``a`` to ``b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return a[0] + t * dx, a[1] + t * dy


def _cross(a: Point, b: Point, c: Point, d: Point) -> Point | None:
    """Where two square-turned segments meet, or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < _EPS:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if -_EPS <= t <= 1 + _EPS and -_EPS <= u <= 1 + _EPS:
        return a[0] + t * r[0], a[1] + t * r[1]
    return None


def _height(p: PlacedRack) -> float:
    return frame(p.rack.rack_type).height


def drops(layout: Layout) -> list[Drop]:
    """Where each rack meets each telecom pathway that passes over or under it."""
    out = []
    for i, p in enumerate(layout.racks):
        x0, y0, x1, y1 = p.box
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        for n, w in enumerate(layout.pathways):
            if w.service == "power":
                continue
            for (a, b), box in zip(_segments(w), w.boxes(), strict=True):
                if not boxes_overlap(grow_box(p.box, 50), box):
                    continue
                q = _project(c, a, b)
                vertical = (w.elevation_mm - _height(p) if w.kind == "overhead"
                            else abs(w.elevation_mm))  # fmt: skip
                out.append(Drop(i, w.name, q, max(vertical, 0.0), n))
                break
    return out


def _graph(layout: Layout):
    """The pathway network: nodes (point, pathway index) with their neighbors and costs, and
    the drop-outs as extra nodes on their pathways."""
    keep = [n for n, w in enumerate(layout.pathways) if w.service != "power"]
    ways = [layout.pathways[n] for n in keep]
    at = {n: i for i, n in enumerate(keep)}  # layout.pathways index -> ways index
    found = drops(layout)
    cuts: dict[tuple[int, int], set[Point]] = {}
    for i, w in enumerate(ways):
        for k, (a, b) in enumerate(_segments(w)):
            cuts.setdefault((i, k), set()).update((a, b))
    for i, wa in enumerate(ways):
        for j, wb in enumerate(ways):
            if j <= i or wa.kind != wb.kind:
                continue
            for ka, (a, b) in enumerate(_segments(wa)):
                for kb, (c, d) in enumerate(_segments(wb)):
                    x = _cross(a, b, c, d)
                    if x is None:  # an end that stops on the other run (a tee)
                        for e in (a, b):
                            q = _project(e, c, d)
                            if abs(q[0] - e[0]) + abs(q[1] - e[1]) <= wb.width_mm / 2 + _EPS:
                                x = q
                        for e in (c, d):
                            q = _project(e, a, b)
                            if abs(q[0] - e[0]) + abs(q[1] - e[1]) <= wa.width_mm / 2 + _EPS:
                                x = q
                    if x is not None:
                        x = (round(x[0], 3), round(x[1], 3))
                        cuts[(i, ka)].add(x)
                        cuts[(j, kb)].add(x)
    for dr in found:
        i = at[dr.index]
        for k, (a, b) in enumerate(_segments(ways[i])):
            q = _project(dr.point, a, b)
            if abs(q[0] - dr.point[0]) + abs(q[1] - dr.point[1]) < 1:
                cuts[(i, k)].add((round(q[0], 3), round(q[1], 3)))
                break
    adj: dict = {}

    def link(u, v, cost):
        adj.setdefault(u, []).append((v, cost))
        adj.setdefault(v, []).append((u, cost))

    for (i, k), pts in cuts.items():
        a, b = _segments(ways[i])[k]
        line = sorted(pts, key=lambda q: abs(q[0] - a[0]) + abs(q[1] - a[1]))
        for u, v in itertools.pairwise(line):
            link((u, i), (v, i), abs(u[0] - v[0]) + abs(u[1] - v[1]))
    by_point: dict[Point, list[int]] = {}
    for q, i in list(adj):
        by_point.setdefault(q, []).append(i)
    for q, idx in by_point.items():
        for m, i in enumerate(idx):
            for j in idx[m + 1 :]:
                if ways[i].kind != ways[j].kind:  # no riser between overhead and underfloor
                    continue
                link((q, i), (q, j), abs(ways[i].elevation_mm - ways[j].elevation_mm) * 1.0001)
    return ways, found, adj, at


def route(layout: Layout, a: PlacedRack | int, b: PlacedRack | int, slack_m: float = 0.0,
          _cache=None) -> Route:  # fmt: skip
    """The shortest route between racks ``a`` and ``b`` through the pathways, with ``slack_m``
    at each end. Raises ValueError when a rack has no pathway or no route joins them."""
    ia = a if isinstance(a, int) else layout.racks.index(a)
    ib = b if isinstance(b, int) else layout.racks.index(b)
    ways, found, adj, at = _cache or _graph(layout)

    def node(d: Drop):
        return (round(d.point[0], 3), round(d.point[1], 3)), at[d.index]

    starts = [d for d in found if d.rack == ia]
    ends = [d for d in found if d.rack == ib]
    for r, ds in ((ia, starts), (ib, ends)):
        if not ds:
            label = layout.label(layout.racks[r])
            raise ValueError(f"{label} has no pathway over or under it.")
    targets = {node(d): d for d in ends}
    sink = ("sink", -1)  # reached from each target with its drop added, so the end drop counts
    heap: list = []
    best: dict = {}
    prev: dict = {}
    for d in starts:
        best[node(d)] = d.vertical_mm
        heapq.heappush(heap, (d.vertical_mm, node(d)))
    goal = None
    while heap:
        cost, here = heapq.heappop(heap)
        if here == sink:
            goal = prev[sink]
            break
        if cost > best.get(here, float("inf")):
            continue
        steps = list(adj.get(here, ()))
        if here in targets:
            steps.append((sink, targets[here].vertical_mm))
        for nxt, step in steps:
            c = cost + step
            if c < best.get(nxt, float("inf")):
                best[nxt], prev[nxt] = c, here
                heapq.heappush(heap, (c, nxt))
    if goal is None:
        la, lb = layout.label(layout.racks[ia]), layout.label(layout.racks[ib])
        raise ValueError(f"No pathway route joins {la} and {lb}.")
    path = [goal]
    while path[-1] in prev:
        path.append(prev[path[-1]])
    path.reverse()
    path_v = sum(
        abs(ways[u[1]].elevation_mm - ways[v[1]].elevation_mm)
        for u, v in itertools.pairwise(path)
        if u[0] == v[0]
    )
    start = next(d for d in starts if node(d) == path[0])
    vertical = path_v + start.vertical_mm + targets[goal].vertical_mm
    horizontal = sum(abs(u[0][0] - v[0][0]) + abs(u[0][1] - v[0][1])
                     for u, v in itertools.pairwise(path))  # fmt: skip

    def center(p: PlacedRack) -> Point:
        x0, y0, x1, y1 = p.box
        return (x0 + x1) / 2, (y0 + y1) / 2

    pts = [center(layout.racks[ia])]
    for q, _ in path:
        if q != pts[-1]:
            pts.append(q)
    pts.append(center(layout.racks[ib]))
    used = tuple(dict.fromkeys(ways[i].name for _, i in path))
    return Route(ia, ib, tuple(pts), used, round(horizontal / 1000, 3),
                 round(vertical / 1000, 3), round(2 * slack_m, 3))  # fmt: skip


def lengths(layout: Layout, to: PlacedRack | int, slack_m: float = 0.0) -> list[Route]:
    """The route from every other rack with a pathway to rack ``to``; racks with no route are
    left out."""
    cache = _graph(layout)
    it = to if isinstance(to, int) else layout.racks.index(to)
    out = []
    for i in range(len(layout.racks)):
        if i == it:
            continue
        try:
            out.append(route(layout, i, it, slack_m, _cache=cache))
        except ValueError:
            continue
    return out


__all__ = ["Drop", "Route", "drops", "lengths", "route"]
