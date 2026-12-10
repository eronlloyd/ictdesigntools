"""The lowering pass: a drawing's shapes as four primitives that the outputs draw.

Every kind of shape is worked out here once, into a tree of

* ``PathOp``: segments (move, line, arc, close) with a resolved fill, stroke, width and dash
  pattern; a shape's hatch is a ``PathOp`` of strokes after it;
* ``TextOp``: lines of text on their baselines, with size, anchor, rotation and color;
* ``ClipOp``: a closed path and the primitives it clips;
* ``GroupOp``: a layer, a ``Group``, a placed component or a shape drawn in several parts,
  with its transform and meta.

so an output draws primitives instead of knowing every kind of shape, and a new kind of shape
is added here. Shapes stay what users build, store and diff; only the outputs see primitives.
Coordinates are drawing units, y down, in the coordinates of the enclosing ``GroupOp``;
``leaves`` gives each primitive with its transform to the drawing.

>>> from ictdesigntools.draw import Drawing, Rect
>>> d = Drawing().add(Rect(0, 0, 10, 5, stroke="#000"))
>>> [op.segments for op in lower(d)]
[(('M', 0.0, 0.0), ('L', 10.0, 0.0), ('L', 10.0, 5.0), ('L', 0.0, 5.0), ('Z',))]
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass

from .drawing import (
    MUTED,
    SOIL,
    Drawing,
    LayerNode,
    arrowheads,
    dash_pattern,
    dim_geometry,
    earth_strokes,
    hatch_look,
    hatch_outline,
    hatch_segments,
)
from .shapes import (
    Arc,
    Circle,
    Dim,
    Earth,
    Group,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
)
from .text import CAP_HEIGHT, DESCENT, LINE_SPACING, baselines, text_width
from .transform import IDENTITY, Transform

# A segment of a path: ("M", x, y) moves the pen, ("L", x, y) draws a line to a point,
# ("A", cx, cy, r, start, sweep) draws along the circle about (cx, cy) from ``start`` degrees
# through ``sweep`` degrees (both counter-clockwise as seen on the page, 0 pointing right),
# with a line to the arc's first point if the pen is elsewhere, and ("Z",) closes the subpath.
Segment = tuple
NO_META = Meta()


@dataclass(frozen=True, slots=True)
class PathOp:
    """A path, filled and stroked. ``width`` is in drawing units and ``dash`` the lengths of
    its dashes and gaps (``draw.drawing.dash_pattern``), both before the enclosing transform.
    ``role`` says what part of its ``source`` shape it draws: ``""`` for the shape itself,
    else ``"hatch"``, ``"arrow"``, ``"bore"``, ``"band"`` or ``"edge"``; ``hatch`` names the
    pattern a hatch draws."""

    segments: tuple[Segment, ...]
    layer: str = "0"
    fill: str | None = None
    opacity: float | None = None
    stroke: str | None = None
    width: float = 0.0
    dash: tuple[float, ...] = ()
    source: object = None
    role: str = ""
    hatch: str = ""

    @property
    def closed(self) -> bool:
        return bool(self.segments) and self.segments[-1][0] == "Z"


@dataclass(frozen=True, slots=True)
class TextOp:
    """Text at (x, y): each of ``rows`` is a line and how far below ``y`` its baseline sits,
    across the turned text (``draw.text.baselines``)."""

    x: float
    y: float
    text: str
    rows: tuple[tuple[str, float], ...]
    size: float
    color: str
    anchor: str = "middle"
    rotate: float = 0.0
    layer: str = "0"
    source: object = None

    def corners(self) -> list[tuple[float, float]]:
        """The corners of the box the text takes, as ``draw.drawing.text_box``."""
        w = text_width(self.text, self.size)
        x0 = {"start": 0.0, "middle": -w / 2, "end": -w}[self.anchor]
        top = self.rows[0][1] - self.size * CAP_HEIGHT
        bottom = self.rows[-1][1] + self.size * DESCENT
        rot = Transform.rotate(self.rotate)
        return [
            (self.x + px, self.y + py)
            for px, py in (rot.vector(x, y) for x in (x0, x0 + w) for y in (top, bottom))
        ]


@dataclass(frozen=True, slots=True)
class ClipOp:
    """``items`` drawn only inside the closed path ``segments``."""

    segments: tuple[Segment, ...]
    items: tuple = ()


@dataclass(frozen=True, slots=True)
class GroupOp:
    """Primitives drawn together. ``kind`` is ``"layer"`` (``node`` is the ``LayerNode``,
    without its sublayers, which follow as ``GroupOp`` in ``items``), ``"group"`` (a
    ``Group``), ``"use"`` (a placed component, named by ``component``) or ``"shape"`` (a shape
    drawn in several parts, such as a ``Ring``). ``source`` is the shape, group or ``Use``."""

    kind: str
    items: tuple = ()
    transform: Transform = IDENTITY
    meta: Meta = NO_META
    title: str = ""
    layer: str = "0"
    component: str = ""
    node: LayerNode | None = None
    source: object = None


def lower(drawing: Drawing, theme: dict[str, Style] | None = None,
          layers: bool = True) -> tuple:  # fmt: skip
    """The drawing as primitives, in drawing order: a ``GroupOp`` for each layer, bottom to
    top (``Drawing.layer_tree``), or the content itself when ``layers`` is False or everything
    is on layer "0". Components are drawn where they are placed, in a ``GroupOp`` of kind
    ``"use"``. ``theme`` overrides named styles, as for ``to_svg``."""
    lowering = _Lowering(drawing, theme)
    tree = drawing.layer_tree() if layers else ()
    if not tree:
        return lowering.items(drawing.items, "0")
    return tuple(lowering.layer(node) for node in tree)


def lower_items(drawing: Drawing, items, theme: dict[str, Style] | None = None,
                layer: str = "0") -> tuple:  # fmt: skip
    """``items`` of ``drawing`` (a component's, say) as primitives, on ``layer`` unless they
    name their own."""
    return _Lowering(drawing, theme).items(items, layer)


def leaves(ops, transform: Transform = IDENTITY) -> Iterator[tuple[object, Transform]]:
    """Every ``PathOp`` and ``TextOp`` in ``ops`` with its transform to the drawing, in
    drawing order, through groups and clips."""
    for op in ops:
        if isinstance(op, GroupOp):
            t = transform if op.transform.is_identity else transform @ op.transform
            yield from leaves(op.items, t)
        elif isinstance(op, ClipOp):
            yield from leaves(op.items, transform)
        else:
            yield op, transform


def flatten(segments, steps_per_turn: int = 72) -> list[tuple[list[tuple[float, float]], bool]]:
    """A path's subpaths as points, each with whether it is closed; an arc takes
    ``steps_per_turn`` straight steps a full turn (at least two), as ``arc_points``.

    >>> flatten((("M", 0, 0), ("L", 4, 0), ("L", 4, 3), ("Z",)))
    [([(0, 0), (4, 0), (4, 3)], True)]
    """
    out: list[tuple[list[tuple[float, float]], bool]] = []
    pts: list[tuple[float, float]] = []
    for seg in segments:
        op = seg[0]
        if op == "M":
            if len(pts) > 1:
                out.append((pts, False))
            pts = [(seg[1], seg[2])]
        elif op == "L":
            pts.append((seg[1], seg[2]))
        elif op == "A":
            _, cx, cy, r, start, sweep = seg
            n = max(2, math.ceil(steps_per_turn * abs(sweep) / 360))
            for i in range(n + 1):
                t = math.radians(start + sweep * i / n)
                p = (cx + r * math.cos(t), cy - r * math.sin(t))
                if i == 0 and pts and _near(pts[-1], p):
                    continue
                pts.append(p)
        elif op == "Z":
            if len(pts) > 1 and _near(pts[0], pts[-1]):
                pts.pop()
            if pts:
                out.append((pts, True))
            pts = []
    if len(pts) > 1:
        out.append((pts, False))
    return out


def _near(p: tuple[float, float], q: tuple[float, float]) -> bool:
    return abs(p[0] - q[0]) < 1e-9 and abs(p[1] - q[1]) < 1e-9


def polyline(points, closed: bool = False) -> tuple[Segment, ...]:
    """The segments through ``points``, closed back to the first if ``closed``."""
    pts = [(float(x), float(y)) for x, y in points]
    if not pts:
        return ()
    segs = [("M", *pts[0]), *(("L", x, y) for x, y in pts[1:])]
    return (*segs, ("Z",)) if closed else tuple(segs)


def circle(cx: float, cy: float, r: float) -> tuple[Segment, ...]:
    """A full circle from its rightmost point, clockwise as seen on the page (y down, as
    ``hatch_outline`` goes round it)."""
    return (("M", cx + r, cy), ("A", cx, cy, r, 0.0, -360.0), ("Z",))


def rect(x: float, y: float, w: float, h: float, rx: float = 0.0) -> tuple[Segment, ...]:
    """A rectangle, its corners rounded to ``rx`` (at most half its width or height), drawn
    from the top right counter-clockwise as seen on the page, as ``rect_points``."""
    r = min(rx, w / 2, h / 2)
    x0, y0, x1, y1 = float(x), float(y), float(x + w), float(y + h)
    if r <= 0:
        return (("M", x0, y0), ("L", x1, y0), ("L", x1, y1), ("L", x0, y1), ("Z",))
    return (
        ("M", x1, y0 + r),
        ("A", x1 - r, y0 + r, r, 0.0, 90.0),
        ("A", x0 + r, y0 + r, r, 90.0, 90.0),
        ("A", x0 + r, y1 - r, r, 180.0, 90.0),
        ("A", x1 - r, y1 - r, r, 270.0, 90.0),
        ("Z",),
    )


class _Lowering:
    """One pass over a drawing: the drawing, theme and line width it lowers with, and the
    components it has lowered, so each placement of one reuses its primitives."""

    def __init__(self, drawing: Drawing, theme: dict[str, Style] | None):
        self.d, self.theme, self.sw = drawing, theme, drawing.stroke
        self.components: dict[tuple[int, str], tuple] = {}

    def layer(self, node: LayerNode) -> GroupOp:
        bare = LayerNode(node.name, node.layer, node.items)
        items = (*self.items(node.items, node.name), *(self.layer(s) for s in node.sublayers))
        return GroupOp("layer", items, layer=node.name, node=bare)

    def items(self, items, inherited: str) -> tuple:
        out: list = []
        for it in items:
            self.item(it, inherited, out)
        return tuple(out)

    def item(self, it, inherited: str, out: list) -> None:
        d = self.d
        layer = d.layer_of(it, inherited)
        if isinstance(it, Group):
            out.append(GroupOp("group", self.items(it.items, layer), it.transform, it.meta,
                               it.title, layer, source=it))  # fmt: skip
        elif isinstance(it, Use):
            c = it.component
            key = (id(c), layer)
            if key not in self.components:
                self.components[key] = self.items(c.items, layer)
            out.append(GroupOp("use", self.components[key], it.transform, it.meta,
                               it.title or c.title, layer, c.name, source=it))  # fmt: skip
        elif isinstance(it, Earth):
            segs = tuple(s for a, b, c, e in earth_strokes(it) for s in (("M", a, b), ("L", c, e)))
            out.append(PathOp(segs, layer, stroke=SOIL, width=self.sw * 0.5, source=it))
        elif isinstance(it, Rect):
            self.closed(it, rect(it.x, it.y, it.w, it.h, it.rx), layer, out)
        elif isinstance(it, Circle):
            self.closed(it, circle(it.cx, it.cy, it.r), layer, out)
        elif isinstance(it, Polygon):
            self.closed(it, polyline(it.points, closed=True), layer, out)
        elif isinstance(it, Polyline):
            out.append(self.stroked(it, polyline(it.points), layer))
        elif isinstance(it, Arc):
            x, y = it.point(it.start)
            segs = (("M", x, y), ("A", float(it.cx), float(it.cy), float(it.r),
                                  float(it.start), it.sweep))  # fmt: skip
            out.append(self.stroked(it, segs, layer))
        elif isinstance(it, Line):
            s = d.style(it, self.theme)
            segs = (("M", float(it.x1), float(it.y1)), ("L", float(it.x2), float(it.y2)))
            out.append(self.path(it, segs, layer, s))
            width = s.width if s.width is not None else self.sw
            for head in arrowheads(it, max(width * 6, d.font * 0.6)):
                out.append(PathOp(polyline(head, closed=True), layer, fill=s.stroke, source=it,
                                  role="arrow"))  # fmt: skip
        elif isinstance(it, Ring):
            mid, band = (it.r_outer + it.r_inner) / 2, it.r_outer - it.r_inner
            parts = [
                PathOp(circle(it.cx, it.cy, it.r_inner), layer, fill=it.bore, source=it,
                       role="bore"),
                PathOp(circle(it.cx, it.cy, mid), layer, stroke=it.color, width=band, source=it,
                       role="band"),
            ]  # fmt: skip
            if it.edge:
                parts += [PathOp(circle(it.cx, it.cy, r), layer, stroke=it.edge,
                                 width=self.sw * 0.6, source=it, role="edge")
                          for r in (it.r_outer, it.r_inner)]  # fmt: skip
            out.append(GroupOp("shape", tuple(parts), meta=it.meta, title=it.title, layer=layer,
                               source=it))  # fmt: skip
        elif isinstance(it, Text):
            s = d.style(it, self.theme)
            out.append(self.text(it.x, it.y, it.text, it.size, s.color, it.anchor, it.rotate,
                                 layer, it, it.valign, it.line_spacing))  # fmt: skip
        elif isinstance(it, Dim):
            line, ext, ticks, (tx, ty, rot) = dim_geometry(it, d.font)
            strokes = (line, *ext, *ticks)
            segs = tuple(s for a, b, c, e in strokes for s in (("M", a, b), ("L", c, e)))
            out.append(PathOp(segs, layer, stroke=MUTED, width=self.sw, source=it))
            out.append(self.text(tx, ty, it.text, d.font, MUTED, "middle", rot, layer, it))
        else:
            raise TypeError(f"Cannot draw {type(it).__name__}.")

    def path(self, it, segments, layer: str, s: Style, closed: bool = False) -> PathOp:
        width = s.width if s.width is not None else self.sw
        return PathOp(segments, layer, s.fill if closed else None, s.opacity if closed else None,
                      s.stroke, width, dash_pattern(s, width, self.sw) if s.stroke else (),
                      it)  # fmt: skip

    def stroked(self, it, segments, layer: str) -> PathOp:
        return self.path(it, segments, layer, self.d.style(it, self.theme))

    def closed(self, it, segments, layer: str, out: list) -> None:
        """A closed shape and, after it, its hatch's strokes."""
        s = self.d.style(it, self.theme)
        out.append(self.path(it, segments, layer, s, closed=True))
        if s.hatch is None:
            return
        segs = hatch_segments(hatch_outline(it), s.hatch, self.d.units, self.sw * 0.5)
        if segs:
            color, width = hatch_look(self.d, s)
            strokes = tuple(p for a, b, c, e in segs for p in (("M", a, b), ("L", c, e)))
            out.append(PathOp(strokes, layer, stroke=color, width=width, source=it, role="hatch",
                              hatch=s.hatch.pattern.upper()))  # fmt: skip

    @staticmethod
    def text(x, y, value, size, color, anchor, rotate, layer, source, valign="middle",
             line_spacing=LINE_SPACING) -> TextOp:  # fmt: skip
        rows = tuple(baselines(value, size, valign, line_spacing))
        return TextOp(x, y, value, rows, size, color or "#000000", anchor, rotate, layer, source)
