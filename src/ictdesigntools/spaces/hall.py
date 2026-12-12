"""A data hall in height: coordination zones, aisle containment and the clear heights over a
``spaces.floor.Layout``, checked and drawn in row elevations and sections.

A ``CoordinationZone`` is a volume of the room kept for one trade: a plan outline and a band
of heights above the finished floor. Its ``kind`` says what may be in it (``ZONE_KINDS``):
an ``ict-pathway`` zone holds telecommunications pathways and keeps out lights, sprinklers,
ducts, beams and power; a ``sprinkler`` or ``lighting`` zone keeps out pathways; and so on. A
zone can take its outline from a ``Space`` (``CoordinationZone.over(hda, 2600, 3000)``) and
then follows it: move or reshape the HDA and the zone moves with it.

``Containment`` closes a hot or cold aisle from ``Layout.aisles()`` with doors and a roof.
``tiers`` stacks pathways over one route: power, fiber and copper at their own heights.
Overhead obstructions are ``Keepout``\\s with a height range (``z_min_mm``, ``z_max_mm``).

``check_heights`` (part of ``Layout.check``) finds racks taller than the room or their
containment, pathways that clash with the racks under them, crowd the ceiling, a light or a
sprinkler, tiers stacked too close, and anything in a coordination zone that does not belong
there. The distances come from ``Heights``, whose defaults are in ``data/clearances.toml``
with their sources; the gaps no public source gives are the design's to set.

``row_elevation(layout, group)`` draws a row of racks front or rear, with what stands over
and under it; ``section(layout, SectionLine(...))`` cuts across the hall. Both are full size,
in mm, with levels above the finished floor; ``floor_plan(sections=...)`` marks the cuts.

>>> from ictdesigntools.spaces.floor import Floor, Grid, Layout, RackGroup, Space, rect
>>> from ictdesigntools.spaces.racks import Rack, rack_type
>>> hda = Space("hda", "HDA 1", rect(1200, 1200, 3600, 2400))
>>> zone = CoordinationZone.over(hda, 2600, 3000, offset_mm=300)
>>> zone.shape[0], zone.shape[2]
((900, 900), (5100, 3900))
>>> hda.outline = rect(2400, 1200, 3600, 2400)  # the HDA moves; the zone follows
>>> zone.shape[0]
(2100, 900)
"""

import itertools
import math
from dataclasses import dataclass, field
from functools import cache

from ..data import LENGTH_MM, rows, value
from ..draw import (
    INK,
    MUTED,
    Dim,
    Drawing,
    Group,
    Line,
    Polyline,
    Rect,
    Style,
    Text,
    standard_layers,
    translate,
)
from ..geometry.plan import bounding_box, boxes_overlap
from .floor import Box, Keepout, Layout, Pathway, PlacedRack, Point, Space
from .rack_views import STYLES as VIEW_STYLES
from .rack_views import _face_items, _side_items, frame

# --- the model --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ZoneKind:
    """How a kind of coordination zone behaves: its ``label`` and ``color``, and ``allows``,
    what may be inside it: pathway services (``telecom``, ``power``) and keepout kinds."""

    label: str
    color: str
    allows: frozenset[str]


ZONE_KINDS = {
    "ict-pathway": ZoneKind("ICT pathway", "#c27c00", frozenset({"telecom"})),
    "power": ZoneKind("Power distribution", "#a61e4d", frozenset({"power", "busway"})),
    "sprinkler": ZoneKind("Sprinkler", "#e03131", frozenset({"sprinkler"})),
    "lighting": ZoneKind("Lighting", "#f59f00", frozenset({"lighting"})),
    "ductwork": ZoneKind("Ductwork", "#1c7ed6", frozenset({"duct"})),
    "structure": ZoneKind("Structure", "#495057", frozenset({"beam", "column"})),
    "clearance": ZoneKind("Clearance", "#e34948", frozenset()),
}


@dataclass
class CoordinationZone:
    """A volume kept for one trade: ``kind`` one of ``ZONE_KINDS``, from ``z_min_mm`` to
    ``z_max_mm`` above the finished floor, over its own ``outline`` or over its ``parent``
    space's, grown by ``offset_mm`` (shrunk when negative). A zone over a parent takes the
    parent's outline each time it is read, so it follows the space; a parent that is not a
    rectangle gives its bounding box."""

    name: str
    kind: str
    z_min_mm: float
    z_max_mm: float
    outline: tuple[Point, ...] = ()
    parent: Space | None = None
    offset_mm: float = 0.0

    def __post_init__(self):
        if self.kind not in ZONE_KINDS:
            raise ValueError(f"Unknown zone kind “{self.kind}”; one of {', '.join(ZONE_KINDS)}.")
        if self.z_max_mm <= self.z_min_mm:
            raise ValueError(f"{self.name}: the top must be above the bottom.")
        if not self.outline and self.parent is None:
            raise ValueError(f"{self.name}: give an outline or a parent space.")

    @classmethod
    def over(cls, space: Space, z_min_mm: float, z_max_mm: float, kind: str = "ict-pathway",
             offset_mm: float = 0.0, name: str = "") -> CoordinationZone:  # fmt: skip
        """A zone over ``space``, linked to it."""
        label = ZONE_KINDS[kind].label if kind in ZONE_KINDS else kind
        return cls(name or f"{space.abbreviation} {label} zone", kind, z_min_mm,
                   z_max_mm, parent=space, offset_mm=offset_mm)  # fmt: skip

    @property
    def shape(self) -> tuple[Point, ...]:
        """The zone's outline now: its own, or its parent's grown by ``offset_mm``."""
        if self.parent is None:
            return self.outline
        x0, y0, x1, y1 = bounding_box(self.parent.outline)
        d = self.offset_mm
        x0, y0, x1, y1 = x0 - d, y0 - d, x1 + d, y1 + d
        return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))

    @property
    def box(self) -> Box:
        return bounding_box(self.shape)


@dataclass(frozen=True, slots=True)
class Containment:
    """Hot or cold aisle containment over the aisle between rack groups ``a`` and ``b`` (as
    ``Layout.aisles()`` names them, north or west one first): doors at its ends and a roof at
    ``height_mm`` above the floor (the tallest rack's top when None)."""

    a: str
    b: str
    kind: str = "cold"
    height_mm: float | None = None
    roof: bool = True
    doors: bool = True
    name: str = ""

    @property
    def label(self) -> str:
        return self.name or f"{self.kind.capitalize()} aisle containment"

    def box(self, layout: Layout) -> Box | None:
        """The aisle it closes, or None when the two groups have no aisle between them."""
        return next((box for a, b, _, _, box in layout.aisles() if (a, b) == (self.a, self.b)),
                    None)  # fmt: skip

    def top(self, layout: Layout) -> float:
        if self.height_mm is not None:
            return self.height_mm
        racks = [p for p in layout.racks if p.group and p.group.slug in (self.a, self.b)]
        return max((top(p) for p in racks), default=0.0)


def tiers(name: str, points: tuple[Point, ...], *levels: tuple, kind: str = "overhead"
          ) -> list[Pathway]:  # fmt: skip
    """Pathways stacked over one route, one for each level ``(service, elevation_mm,
    width_mm, depth_mm)``, lowest first, named after the route and the level's service."""
    out = []
    for i, (service, elevation, width, depth) in enumerate(levels, 1):
        label = "power" if service == "power" else service
        out.append(Pathway(f"{name} · tier {i} {label}", tuple(points), width, elevation, kind,
                           "power" if service == "power" else "telecom", depth))  # fmt: skip
    return out


@cache
def overhead() -> dict[str, tuple[float, str]]:
    """The overhead distances in ``data/clearances.toml``: slug to (mm, source)."""
    return {r["slug"]: (value(r, "distance", LENGTH_MM), r["source"])
            for r in rows("clearances", "overhead")}  # fmt: skip


def _default(slug: str):
    return field(default_factory=lambda: overhead()[slug][0])


@dataclass(frozen=True, slots=True)
class Heights:
    """The vertical gaps the checks keep, in mm. ``above_pathway_mm``, ``below_sprinkler_mm``
    and ``from_light_mm`` default to ``data/clearances.toml`` (see ``overhead()`` for their
    sources). No public source gives a gap between the top of a rack and a pathway over it,
    or between stacked tiers: set ``above_rack_mm`` and ``between_tiers_mm`` to the design's
    (None checks only that they do not clash)."""

    above_pathway_mm: float = _default("tray-access")
    below_sprinkler_mm: float = _default("sprinkler-clearance")
    from_light_mm: float = _default("light-fixture")
    above_rack_mm: float | None = None
    between_tiers_mm: float | None = None


def top(p: PlacedRack) -> float:
    """The height of a rack's top above the floor."""
    return frame(p.rack.rack_type).height


# --- checks -----------------------------------------------------------------------------------


def _z_overlap(a0: float, a1: float, b0: float, b1: float) -> bool:
    return min(a1, b1) - max(a0, b0) > 1e-6


def _covered(b: Box, boxes: list[Box]) -> bool:
    """``b`` lies wholly within the union of ``boxes``: cut it at their edges, and every
    piece's middle is inside one of them."""
    xs = sorted({b[0], b[2], *(v for o in boxes for v in (o[0], o[2]) if b[0] < v < b[2])})
    ys = sorted({b[1], b[3], *(v for o in boxes for v in (o[1], o[3]) if b[1] < v < b[3])})
    for x0, x1 in itertools.pairwise(xs):
        for y0, y1 in itertools.pairwise(ys):
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if not any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o in boxes):
                return False
    return True


def _run_boxes(w: Pathway) -> list[Box]:
    """A pathway's segments as boxes grown across the run but not past its ends (``boxes()``
    also grows them along it, to close the corners)."""
    h = w.width_mm / 2
    out = []
    for (x1, y1), (x2, y2) in zip(w.points, w.points[1:], strict=False):
        dx, dy = (0.0, h) if y1 == y2 else (h, 0.0)
        out.append((min(x1, x2) - dx, min(y1, y2) - dy, max(x1, x2) + dx, max(y1, y2) + dy))
    return out


def _plan_hits(w: Pathway, b: Box) -> bool:
    return any(boxes_overlap(pb, b) for pb in w.boxes())


def _keep_top(k: Keepout, ceiling: float) -> float:
    return ceiling if k.z_max_mm is None else k.z_max_mm


def _stacked(a: Pathway, b: Pathway) -> bool:
    """Two pathways run one over the other along a stretch: parallel runs that overlap in
    plan for longer than they are wide. Crossings and tees are junctions, not tiers."""
    for (p0, p1), ba in zip(zip(a.points, a.points[1:], strict=False), a.boxes(), strict=False):
        for (q0, q1), bb in zip(zip(b.points, b.points[1:], strict=False), b.boxes(),
                                strict=False):  # fmt: skip
            if (p0[0] == p1[0]) != (q0[0] == q1[0]) or not boxes_overlap(ba, bb):
                continue
            along = 1 if p0[0] == p1[0] else 0  # the axis they run on
            run = min(ba[2 + along], bb[2 + along]) - max(ba[along], bb[along])
            if run > max(a.width_mm, b.width_mm):
                return True
    return False


def check_heights(layout: Layout, names: list[str] | None = None) -> list:
    """Racks over the clear height or their containment, pathways clashing with racks,
    the ceiling, lights, sprinklers or each other, and coordination zones holding what they
    keep out. Each a ``Problem``, kind ``height`` or ``zone``."""
    from .floor import Problem

    fl = layout.floor
    h = layout.heights or Heights()
    names = names or [layout.label(p) for p in layout.racks]
    out: list[Problem] = []
    over = [w for w in layout.pathways if w.kind == "overhead"]
    for i, p in enumerate(layout.racks):
        t = top(p)
        if t > fl.ceiling_mm:
            out.append(Problem("height", f"{names[i]} is {t:g} mm tall, over the "
                               f"{fl.ceiling_mm:g} mm clear height.", (i,)))  # fmt: skip
        for w in over:
            if not _plan_hits(w, p.box):
                continue
            gap = w.elevation_mm - t
            need = h.above_rack_mm or 0.0
            if gap < need or gap < 0:
                what = "clashes with" if gap < 0 else f"is {gap:g} mm over"
                want = f"; keep {need:g} mm" if need else ""
                out.append(Problem("height", f"{w.name} {what} {names[i]}{want}.", (i,)))
    aisles = {(a, b): kind for a, b, kind, _, _ in layout.aisles()}
    for c in layout.containment:
        kind = aisles.get((c.a, c.b))
        if kind is None:
            out.append(Problem("height", f"{c.label} ({c.a}, {c.b}) has no aisle between its "
                               "rows."))  # fmt: skip
            continue
        if kind != c.kind:
            out.append(Problem("height", f"{c.label} ({c.a}, {c.b}) closes a {kind} aisle."))
        roof = c.top(layout)
        tall = [i for i, p in enumerate(layout.racks)
                if p.group and p.group.slug in (c.a, c.b) and top(p) > roof + 1e-6]  # fmt: skip
        if tall:
            which = names[tall[0]] if len(tall) == 1 else f"{len(tall)} racks"
            rows_ = " and ".join(dict.fromkeys(layout.racks[i].group.name for i in tall))
            out.append(Problem("height", f"{which} in {rows_} "
                               f"{'is' if len(tall) == 1 else 'are'} taller than the "
                               f"{c.label.lower()} ({roof:g} mm).", tuple(tall)))  # fmt: skip
        if roof > fl.ceiling_mm:
            out.append(Problem("height", f"{c.label} is over the {fl.ceiling_mm:g} mm "
                               "clear height."))  # fmt: skip
    for w in over:
        lid = w.elevation_mm + w.depth_mm
        if w.service != "power" and lid + h.above_pathway_mm > fl.ceiling_mm:
            out.append(Problem("height", f"{w.name} leaves {fl.ceiling_mm - lid:g} mm to the "
                               f"ceiling; keep {h.above_pathway_mm:g} mm above it."))  # fmt: skip
        for k in fl.keepouts:
            if k.on_floor or not any(
                boxes_overlap(pb, bounding_box(k.outline)) for pb in w.boxes()
            ):
                continue
            gaps = {"sprinkler": h.below_sprinkler_mm, "lighting": h.from_light_mm}
            need = gaps.get(k.kind, 0.0)
            kt = _keep_top(k, fl.ceiling_mm)
            gap = max(k.z_min_mm - lid, w.elevation_mm - kt)
            if gap < need or gap < 0:
                what = "runs through" if gap < 0 else f"is {gap:g} mm from"
                want = f"; keep {need:g} mm" if need else ""
                out.append(Problem("height", f"{w.name} {what} {k.name}{want}."))
    for a_i, a in enumerate(over):
        for b in over[a_i + 1 :]:
            if not _stacked(a, b):
                continue
            lo, hi = sorted((a, b), key=lambda w: w.elevation_mm)
            gap = hi.elevation_mm - (lo.elevation_mm + lo.depth_mm)
            need = h.between_tiers_mm or 0.0
            if gap < 0 or gap < need:
                what = "overlaps" if gap < 0 else f"is {gap:g} mm over"
                want = f"; keep {need:g} mm between tiers" if need else ""
                out.append(Problem("height", f"{hi.name} {what} {lo.name}{want}."))
    out += _check_zones(layout)
    return out


def _covered(b: Box, boxes: list[Box]) -> bool:
    """``b`` lies wholly within the union of ``boxes``: every cell of the grid their edges
    cut ``b`` into is inside one of them."""
    xs = sorted({b[0], b[2], *(v for o in boxes for v in (o[0], o[2]) if b[0] < v < b[2])})
    ys = sorted({b[1], b[3], *(v for o in boxes for v in (o[1], o[3]) if b[1] < v < b[3])})
    for x0, x1 in itertools.pairwise(xs):
        for y0, y1 in itertools.pairwise(ys):
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if not any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o in boxes):
                return False
    return True


def _check_zones(layout: Layout) -> list:
    from .floor import Problem

    fl = layout.floor
    out = []
    zones = layout.zones
    for z in zones:
        zk = ZONE_KINDS[z.kind]
        b = z.box
        for w in layout.pathways:
            if (
                w.service not in zk.allows
                and _plan_hits(w, b)
                and _z_overlap(w.elevation_mm, w.elevation_mm + w.depth_mm, z.z_min_mm, z.z_max_mm)
            ):
                out.append(Problem("zone", f"{w.name} ({w.service}) is in {z.name}, "
                                   f"kept for {zk.label}s."))  # fmt: skip
        for k in fl.keepouts:
            if k.on_floor or not boxes_overlap(bounding_box(k.outline), b):
                continue
            if _z_overlap(k.z_min_mm, _keep_top(k, fl.ceiling_mm), z.z_min_mm, z.z_max_mm) and (
                k.kind not in zk.allows
            ):
                out.append(Problem("zone", f"{k.name} ({k.kind}) intrudes into {z.name}."))
        for i, p in enumerate(layout.racks):
            if boxes_overlap(p.box, b) and _z_overlap(0.0, top(p), z.z_min_mm, z.z_max_mm):
                out.append(Problem("zone", f"{layout.label(p)} reaches into {z.name}.", (i,)))
        if z.z_max_mm > fl.ceiling_mm:
            out.append(Problem("zone", f"{z.name} runs above the {fl.ceiling_mm:g} mm ceiling."))
    for i, a in enumerate(zones):
        for b in zones[i + 1 :]:
            if (
                a.kind != b.kind
                and boxes_overlap(a.box, b.box)
                and _z_overlap(a.z_min_mm, a.z_max_mm, b.z_min_mm, b.z_max_mm)
            ):
                out.append(Problem("zone", f"{a.name} and {b.name} overlap."))
    ict = [z for z in zones if z.kind == "ict-pathway"]
    if ict:
        for w in layout.pathways:
            if w.kind != "overhead" or w.service == "power":
                continue
            fits = [z.box for z in ict if z.z_min_mm <= w.elevation_mm
                    and w.elevation_mm + w.depth_mm <= z.z_max_mm]  # fmt: skip
            inside = all(_covered(pb, fits) for pb in _run_boxes(w))
            if not inside:
                p = Problem("zone", f"{w.name} is not wholly inside an ICT pathway zone.")
                out.append(p)
    return out


# --- views ------------------------------------------------------------------------------------

STYLES = {
    **VIEW_STYLES,
    "slab": Style(layer="spaces", fill="#d6d5cf", stroke="#52514e", width=4.0),
    "plenum": Style(layer="spaces", fill="#f4f3ef", stroke="#9b9a93", width=3.0),
    "tile-line": Style(layer="grid", stroke="#52514e", width=6.0),
    "pedestal": Style(layer="grid", stroke="#9b9a93", width=4.0),
    "perforated-tile": Style(layer="grid/perforated", fill="#d4e8fb", stroke="#2a78d6", width=6.0),
    "ceiling": Style(layer="spaces", stroke=INK, width=10.0, dash=True),
    "tray": Style(layer="pathways", fill="#fff3d6", stroke="#c27c00", width=6.0),
    "tray-power": Style(layer="power", fill="#fbe3ea", stroke="#a61e4d", width=6.0),
    "tray-under": Style(layer="underfloor", fill="#f1ecfb", stroke="#6250d6", width=6.0),
    "tray-label": Style(layer="pathways/labels", color="#7a4e00"),
    "keepout-high": Style(layer="spaces/keepouts", fill="#dee2e6", stroke="#495057", width=4.0),
    "keepout-label": Style(layer="spaces/keepouts/labels", color="#495057"),
    "containment": Style(layer="equipment/containment", stroke="#1c5aa3", width=14.0),
    "containment-hot": Style(layer="equipment/containment", stroke="#b42318", width=14.0),
    "containment-label": Style(layer="equipment/containment/labels", color="#1c5aa3"),
    "level": Style(layer="dimensions", fill=INK),
    "level-label": Style(layer="dimensions", color=INK),
    "rack-label": Style(layer="equipment/labels", color=INK),
    "aisle-label": Style(layer="spaces/labels", color="#1c5aa3"),
    "hot-label": Style(layer="spaces/labels", color="#b42318"),
    "zone-label": Style(layer="spaces/zones/labels", color="#3d3c39"),
    "title": Style(layer="notes", color=INK),
    "note": Style(layer="notes", color=MUTED),
    "problem": Style(layer="checks", stroke="#b42318", width=24.0),
    "drop-line": Style(layer="pathways", stroke="#c27c00", width=14.0),
    "door-leaf": Style(layer="equipment/containment", fill="#ffffff", stroke="#1c5aa3", width=8.0),
}

_FRONT = {"north": (0.0, -1.0), "south": (0.0, 1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}


@dataclass(frozen=True, slots=True)
class SectionLine:
    """A straight cut across the plan from ``start`` to ``end``, along x or y, named ``name``
    (A for section A–A). The section is drawn from ``start`` on the left to ``end`` on the
    right, so it looks to the left of the way from start to end. ``sheet`` names the sheet
    the section is drawn on (``A-301``); the plan's bubbles show it under the name."""

    name: str
    start: Point
    end: Point
    sheet: str = ""

    def __post_init__(self):
        (x0, y0), (x1, y1) = self.start, self.end
        if (x0 != x1) == (y0 != y1):
            raise ValueError("A section line runs along x or along y, and has a length.")

    @property
    def direction(self) -> Point:
        (x0, y0), (x1, y1) = self.start, self.end
        n = abs(x1 - x0) + abs(y1 - y0)
        return (x1 - x0) / n, (y1 - y0) / n

    @property
    def look(self) -> Point:
        dx, dy = self.direction
        return dy, -dx


@dataclass(frozen=True, slots=True)
class ElevationMark:
    """An elevation of rack group ``group`` seen from its ``front`` or ``rear``, marked on the
    plan as ``name`` (``1``) with the ``sheet`` it is drawn on, pointing at the row."""

    name: str
    group: str
    face: str = "front"
    sheet: str = ""

    def __post_init__(self):
        if self.face not in ("front", "rear"):
            raise ValueError(f"Face must be front or rear, not “{self.face}”.")


class _View:
    """A vertical view: plan points become u (left to right), heights become y = -z."""

    def __init__(self, origin: Point, direction: Point):
        self.o, self.d = origin, direction

    def u(self, p: Point) -> float:
        return (p[0] - self.o[0]) * self.d[0] + (p[1] - self.o[1]) * self.d[1]

    def span(self, b: Box) -> tuple[float, float]:
        us = [self.u((x, y)) for x in (b[0], b[2]) for y in (b[1], b[3])]
        return min(us), max(us)


def _band(v: _View, b: Box, z0: float, z1: float, style: str, title: str = "") -> Rect:
    u0, u1 = v.span(b)
    return Rect(u0, -z1, u1 - u0, z1 - z0, style=style, title=title)


def _strip(items) -> tuple:
    return tuple(it for it in items if not isinstance(it, (Dim, Text))
                 and getattr(it, "style", "") != "hidden")  # fmt: skip


def _context(d: Drawing, layout: Layout, v: _View, lo: float, hi: float, cut: Box,
             problems: set) -> list[tuple[float, str]]:  # fmt: skip
    """The slab, raised floor, ceiling, pathways, overhead keepouts, coordination zones and
    perforated tiles in the band ``cut``, from u ``lo`` to ``hi``; the levels to mark."""
    fl = layout.floor
    st = fl.structure
    raised = st.raised_floor_mm or 0.0
    levels = [(0.0, "FFL ±0"), (fl.ceiling_mm, f"Ceiling +{fl.ceiling_mm:g}")]
    d.add(Rect(lo, raised, hi - lo, 250, style="slab", title="Slab"))
    if raised:
        d.add(Rect(lo, 0, hi - lo, raised, style="plenum", title="Raised floor"))
        g = fl.tiles
        pitch = st.tile_mm or (g.pitch if g else 600.0)
        u = lo
        while u <= hi + 1:
            d.add(Line(u, 30, u, raised, style="pedestal"))
            u += pitch
        for px, py in layout.perforated:
            tw, th = (g.pitch, g.py) if g else (pitch, pitch)
            tb = (px - tw / 2, py - th / 2, px + tw / 2, py + th / 2)
            if g and boxes_overlap(tb, cut):
                u0, u1 = v.span(tb)
                d.add(Rect(u0, -10, u1 - u0, 40, style="perforated-tile", title="Perforated tile"))
        d.add(Line(lo, 0, hi, 0, style="tile-line"))
        levels.append((-raised, f"Slab −{raised:g}"))
    d.add(Line(lo, -fl.ceiling_mm, hi, -fl.ceiling_mm, style="ceiling"))
    along = 0  # pathways labeled along the view so far
    for z in layout.zones:
        if boxes_overlap(z.box, cut):
            color = ZONE_KINDS[z.kind].color
            d.styles[f"zone-{z.kind}"] = Style(fill=color, opacity=0.14, stroke=color, width=8.0,
                                               dash=True, layer="spaces/zones")  # fmt: skip
            r = _band(v, z.box, z.z_min_mm, z.z_max_mm, f"zone-{z.kind}", z.name)
            d.add(r)
            text = f"{z.name} · {z.z_min_mm:g}–{z.z_max_mm:g}"
            if r.w > 2500:  # along the view: inside its top edge
                d.add(Text(r.x + 60, r.y + 90, text, 90, anchor="start", style="zone-label"))
            else:  # across it: over the zone
                d.add(Text(r.x + r.w / 2, r.y - 90, text, 80, style="zone-label"))
    for k in fl.keepouts:
        if k.on_floor or not boxes_overlap(bounding_box(k.outline), cut):
            continue
        kt = _keep_top(k, fl.ceiling_mm)
        r = _band(v, bounding_box(k.outline), k.z_min_mm, kt, "keepout-high", k.name)
        d.add(r)
        d.add(Text(r.x + r.w / 2, r.y + r.h + 90, k.name, 90, style="keepout-label"))
    for w in layout.pathways:
        boxes = [pb for pb in w.boxes() if boxes_overlap(pb, cut)]
        if not boxes:
            continue
        style = "tray-power" if w.service == "power" else "tray"
        if w.kind == "underfloor":
            style = "tray-power" if w.service == "power" else "tray-under"
        for pb in boxes:
            r = _band(v, pb, w.elevation_mm, w.elevation_mm + w.depth_mm, style, w.name)
            d.add(r)
            if w.name in problems:
                d.add(Rect(r.x, r.y, r.w, r.h, style="problem"))
        u0 = min(v.span(pb)[0] for pb in boxes)
        u1 = max(v.span(pb)[1] for pb in boxes)
        label = f"{w.name} · {w.width_mm:g} × {w.depth_mm:g}"
        if u1 - u0 > 2500:  # runs along the view: label it by the band, staggered
            k = along
            along += 1
            y = -(w.elevation_mm + w.depth_mm) - 60 if k % 2 else -w.elevation_mm + 90
            d.add(Text(u0 + 300 + (k // 2) * 4000, y, label, 90, anchor="start",
                       style="tray-label"))  # fmt: skip
        else:  # crosses the view: label it beside its section
            d.add(Text(u1 + 60, -(w.elevation_mm + w.depth_mm / 2), label, 90, anchor="start",
                       style="tray-label"))  # fmt: skip
        if w.kind == "overhead":
            levels.append((w.elevation_mm, f"{w.name} +{w.elevation_mm:g}"))
    return levels


def _levels(d: Drawing, at: float, levels: list[tuple[float, str]]) -> None:
    """Level markers on the right, at most one a height, spread so their labels do not touch."""
    seen: dict[float, str] = {}
    for z, label in sorted(levels):
        seen.setdefault(round(z), label)
    last = None
    for z, label in sorted(seen.items()):
        y = -z
        ty = y if last is None or last - y >= 170 else last - 170
        d.add(Line(at - 150, y, at + 250, y, style="pedestal", layer="dimensions"))
        d.add(Rect(at - 60, y - 120, 120, 120, style="level"))
        d.add(Text(at + 300, ty, label, 110, anchor="start", style="level-label"))
        last = ty


def _sheet(d: Drawing, lo: float, hi: float, layout: Layout, title: str) -> Drawing:
    fl = layout.floor
    raised = fl.structure.raised_floor_mm or 0.0
    top_ = -fl.ceiling_mm - 700
    d.add(Text(lo, top_ - 300, title, 240, anchor="start", style="title"))
    sx, sy = lo, raised + 700
    for k in range(5):
        d.add(Rect(sx + k * 1000, sy, 1000, 100,
                   style="shell" if k % 2 == 0 else "outline", layer="notes"))  # fmt: skip
        d.add(Text(sx + k * 1000, sy + 250, f"{k}", 110, style="note"))
    d.add(Text(sx + 5000, sy + 250, "5 m", 110, style="note"))
    return d.fit(400)


def _flagged(layout: Layout) -> tuple[set[int], set[str]]:
    racks, ways = set(), set()
    names = sorted({w.name for w in layout.pathways}, key=len, reverse=True)
    for p in layout.check():
        if p.kind in ("height", "zone", "separation"):
            racks.update(p.racks)
            hit = next((n for n in names if p.message.startswith(n + " ")), None)
            if hit:  # the longest name it starts with, so "Route" is not "Route · tier 1"
                ways.add(hit)
    return racks, ways


def _drops(d: Drawing, layout: Layout, v: _View, racks: list[PlacedRack]) -> None:
    """Each rack's cable drop from the overhead pathway over it: a waterfall where the cables
    leave the tray's edge and the drop down to the rack's top, with its length."""
    from .routes import drops as find_drops

    ways = layout.pathways
    found = [dr for dr in find_drops(layout) if layout.racks[dr.rack] in racks]
    tiers_ = sorted({dr.index for dr in found}, key=lambda n: ways[n].elevation_mm)
    for dr in found:
        p = layout.racks[dr.rack]
        w = ways[dr.index]
        if w.kind != "overhead":
            continue
        u = v.u(dr.point)
        u0, u1 = v.span(p.box)
        u += (tiers_.index(dr.index) - (len(tiers_) - 1) / 2) * 120  # tiers' drops side by side
        u = min(max(u, u0 + 80), u1 - 80)
        z_top, z_tray = top(p), w.elevation_mm
        r = 90.0  # the waterfall's bend, a quarter circle off the tray's underside
        pts = [(u - r + r * math.cos(t * math.pi / 12), -z_tray + r * (1 - math.sin(
            t * math.pi / 12))) for t in range(7)]  # fmt: skip
        d.add(Polyline(tuple(pts), style="drop-line", title=f"{w.name}: waterfall"))
        d.add(Line(u, -z_tray + r, u, -z_top, style="drop-line"))


def row_elevation(layout: Layout, group: str, face: str = "front", problems: bool = True,
                  title: str | None = None, drops: bool = True) -> Drawing:  # fmt: skip
    """The racks of rack group ``group`` side by side, seen from the ``front`` or ``rear``,
    with their devices, labels and heights; the raised floor, the ceiling, and the pathways,
    overhead keepouts, coordination zones and containment over them, with levels above the
    finished floor. With ``drops``, each rack's cable drop from the tray over it, with its
    waterfall; containment doors stand at the row's ends. Problems from ``check_heights`` are
    outlined when ``problems``."""
    if face not in ("front", "rear"):
        raise ValueError(f"Face must be front or rear, not “{face}”.")
    racks = [p for p in layout.racks if p.group and p.group.slug == group]
    if not racks:
        raise ValueError(f"No racks in group “{group}”.")
    facing = racks[0].facing
    fx, fy = _FRONT[facing]
    # left to right as seen by someone facing the row's front: the viewer's right hand, the
    # front's direction turned anticlockwise on the page (south-facing: east is to the right)
    dx, dy = fy, -fx
    if face == "rear":
        dx, dy = -dx, -dy
    x0 = min(p.box[0] for p in racks)
    y0 = min(p.box[1] for p in racks)
    v = _View((x0, y0), (dx, dy))
    box = (x0, y0, max(p.box[2] for p in racks), max(p.box[3] for p in racks))
    cut = (box[0] - 300, box[1] - 300, box[2] + 300, box[3] + 300)
    lo, hi = v.span(box)
    lo, hi = lo - 1200, hi + 1200
    name = racks[0].group.name
    d = Drawing(units="mm", font=110.0, stroke=4.0, styles=dict(STYLES), layers=standard_layers(),
                title=title or f"{name} · {face} elevation",
                desc=f"{face.capitalize()} elevation of {name}: {len(racks)} racks.")  # fmt: skip
    flagged, bad_ways = _flagged(layout) if problems else (set(), set())
    levels = _context(d, layout, v, lo, hi, cut, bad_ways)
    for p in sorted(racks, key=lambda p: v.span(p.box)[0]):
        f = frame(p.rack.rack_type)
        u0, _ = v.span(p.box)
        items, styles = _face_items(p.rack, face)
        d.styles = {**styles, **d.styles}
        d.add(Group(_strip(items), translate(u0, -f.height)))
        label = p.rack.name or layout.identifier(p) or layout.location(p)
        d.add(Text(u0 + f.width / 2, -f.height - 120, label, 100, style="rack-label"))
        if layout.racks.index(p) in flagged:
            d.add(Rect(u0, -f.height, f.width, f.height, style="problem"))
        levels.append((f.height, f"Rack top +{f.height:g}"))
    for c in layout.containment:
        if group in (c.a, c.b):
            roof = c.top(layout)
            u0, u1 = v.span(box)
            style = "containment-hot" if c.kind == "hot" else "containment"
            d.add(Line(u0, -roof - 40, u1, -roof - 40, style=style))
            for u in (u0, u1):
                d.add(Line(u, 0, u, -roof - 40, style=style))
            d.add(Text((u0 + u1) / 2, -roof - 260, c.label, 100, style="containment-label"))
            if c.doors:  # the doors at each end, standing in the aisle beside the end racks
                for u, k in ((u0, -1), (u1, 1)):
                    d.add(Rect(min(u, u + k * 60), -roof, 60, roof, style="door-leaf",
                               title=f"{c.label}: door"))  # fmt: skip
            levels.append((roof, f"Containment +{roof:g}"))
    if drops:
        _drops(d, layout, v, racks)
    u_first = v.span(box)[0]
    tallest = max(top(p) for p in racks)
    d.add(
        Dim(
            u_first - 400,
            0,
            u_first - 400,
            -tallest,
            f"{tallest:g}",
            -150,
            vertical=True,
            layer="equipment/dimensions",
        )
    )
    _levels(d, hi + 200, levels)
    return _sheet(d, lo, hi, layout, d.title)


def section(layout: Layout, line: SectionLine, problems: bool = True,
            title: str | None = None) -> Drawing:  # fmt: skip
    """The hall cut along ``line``: every rack the line crosses (in side view when the cut
    runs front to back, else front or rear as it faces the viewer), the aisles and their
    widths and containment, the raised floor and its perforated tiles, pathways in section
    with their tiers, overhead keepouts, coordination zones and the ceiling, with levels."""
    v = _View(line.start, line.direction)
    (ax, ay), (bx, by) = line.start, line.end
    cut = (min(ax, bx) - 1, min(ay, by) - 1, max(ax, bx) + 1, max(ay, by) + 1)
    lo, hi = sorted((v.u(line.start), v.u(line.end)))
    d = Drawing(units="mm", font=110.0, stroke=4.0, styles=dict(STYLES), layers=standard_layers(),
                title=title or f"Section {line.name}–{line.name}"
                + (f" · sheet {line.sheet}" if line.sheet else ""),
                desc=f"Section {line.name}–{line.name} through {layout.floor.name}.")  # fmt: skip
    flagged, bad_ways = _flagged(layout) if problems else (set(), set())
    levels = _context(d, layout, v, lo, hi, cut, bad_ways)
    lx, ly = line.look
    ux, uy = line.direction
    for i, p in enumerate(layout.racks):
        if not boxes_overlap(p.box, cut):
            continue
        f = frame(p.rack.rack_type)
        u0, u1 = v.span(p.box)
        fx, fy = _FRONT[p.facing]
        along = fx * ux + fy * uy
        if abs(along) > 0.5:  # the cut runs front to back: a side view, front where it is
            items = _side_items(p.rack, "left" if along > 0 else "right", None)
        else:  # the cut runs along the row: its face, as it looks at the viewer
            items, styles = _face_items(p.rack, "front" if fx * lx + fy * ly < 0 else "rear")
            d.styles = {**styles, **d.styles}
        d.add(Group(_strip(items), translate(u0, -f.height)))
        if i in flagged:
            d.add(Rect(u0, -f.height, u1 - u0, f.height, style="problem"))
        label = p.rack.name or layout.identifier(p) or layout.location(p)
        d.add(Text((u0 + u1) / 2, -f.height - 120, label, 100, style="rack-label"))
        levels.append((f.height, f"Rack top +{f.height:g}"))
    for a, b, kind, width, box in layout.aisles():
        if not boxes_overlap(box, cut):
            continue
        u0, u1 = v.span(box)
        y = -150
        d.add(Dim(u0, y, u1, y, f"{width:g}", 0, layer="spaces/dimensions"))
        d.add(Text((u0 + u1) / 2, -450, f"{kind.upper()} AISLE", 110,
                   style="aisle-label" if kind == "cold" else "hot-label"))  # fmt: skip
        for c in layout.containment:
            if (c.a, c.b) == (a, b):
                roof = c.top(layout)
                style = "containment-hot" if c.kind == "hot" else "containment"
                if c.roof:
                    d.add(Line(u0, -roof - 40, u1, -roof - 40, style=style))
                d.add(Text((u0 + u1) / 2, -roof - 200, c.label, 90, style="containment-label"))
                levels.append((roof, f"Containment +{roof:g}"))
    _levels(d, hi + 200, levels)
    return _sheet(d, lo, hi, layout, d.title)


__all__ = [
    "ZONE_KINDS",
    "Containment",
    "CoordinationZone",
    "ElevationMark",
    "Heights",
    "SectionLine",
    "ZoneKind",
    "check_heights",
    "overhead",
    "row_elevation",
    "section",
    "tiers",
    "top",
]
