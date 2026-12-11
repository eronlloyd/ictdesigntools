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

import functools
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
CLOSE = ("Z",)


@dataclass(frozen=True, slots=True)
class PathOp:
    """A path, filled and stroked. ``width`` is in drawing units and ``dash`` the lengths of
    its dashes and gaps (``draw.drawing.dash_pattern``), both before the enclosing transform.
    ``role`` says what part of its ``source`` shape it draws: ``""`` for the shape itself,
    else ``"hatch"``, ``"arrow"``, ``"bore"``, ``"band"`` or ``"edge"``; ``hatch`` names the
    pattern a hatch draws; ``element`` gives a ``Rect``, ``Circle`` or ``Line`` as it was made
    (``("rect", x, y, w, h, rx)``, ``("circle", cx, cy, r)``, ``("line", x1, y1, x2, y2)``),
    for an output that has its own element for it."""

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
    element: tuple = ()  # the shape as an SVG element: see above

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


def lower(drawing: Drawing, theme: dict[str, Style] | None = None, layers: bool = True,
          tree: tuple[LayerNode, ...] | None = None) -> tuple:  # fmt: skip
    """The drawing as primitives, in drawing order: a ``GroupOp`` for each layer, bottom to
    top (``Drawing.layer_tree``), or the content itself when ``layers`` is False or everything
    is on layer "0". Components are drawn where they are placed, in a ``GroupOp`` of kind
    ``"use"``. ``theme`` overrides named styles, as for ``to_svg``. ``tree`` is the drawing's
    ``layer_tree()`` when the caller has it already."""
    lowering = _Lowering(drawing, theme)
    if tree is None:
        tree = drawing.layer_tree() if layers else ()
    if not tree:
        return lowering.items(drawing.items, "0", known=layers and not tree)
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


def flatten(segments, steps_per_turn: int = 72,
            tolerance: float = 0.0) -> list[tuple[list[tuple[float, float]], bool]]:  # fmt: skip
    """A path's subpaths as points, each with whether it is closed. An arc takes
    ``steps_per_turn`` straight steps a full turn (at least two), as ``arc_points``; given a
    ``tolerance`` (in drawing units) it takes as few as keep its segments within that of the
    curve, so a large circle stays round and a small one doesn't waste points.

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
            n = _steps(r, sweep, steps_per_turn, tolerance)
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


def _steps(r: float, sweep: float, steps_per_turn: int, tolerance: float) -> int:
    """The straight steps an arc of radius ``r`` and ``sweep`` degrees is drawn in."""
    if tolerance > 0 and r > tolerance:
        # a chord across angle a lies r(1 - cos(a/2)) from the circle
        per_step = 2 * math.acos(1 - tolerance / r)
        return max(4 if abs(sweep) >= 360 else 2, math.ceil(math.radians(abs(sweep)) / per_step))
    return max(2, math.ceil(steps_per_turn * abs(sweep) / 360))


def as_line(segments) -> tuple[float, float, float, float] | None:
    """(x1, y1, x2, y2) if the path is one straight line, for outputs with a line element."""
    if len(segments) == 2 and segments[0][0] == "M" and segments[1][0] == "L":
        return segments[0][1], segments[0][2], segments[1][1], segments[1][2]
    return None


def as_circle(segments) -> tuple[float, float, float] | None:
    """(cx, cy, r) if the path is a whole circle, as ``circle`` makes it."""
    if len(segments) == 3 and segments[1][0] == "A" and abs(segments[1][5]) == 360:
        return segments[1][1], segments[1][2], segments[1][3]
    return None


def as_rect(segments) -> tuple[float, float, float, float, float] | None:
    """(x, y, w, h, rx) if the path is an upright rectangle as ``rect`` makes it, its corners
    rounded to ``rx``, for outputs with a rectangle element.

    >>> as_rect(rect(1, 2, 30, 20, 4)), as_rect(rect(0, 0, 3, 2)), as_rect(circle(0, 0, 1))
    ((1.0, 2.0, 30.0, 20.0, 4.0), (0.0, 0.0, 3.0, 2.0, 0.0), None)
    """
    kinds = "".join(seg[0] for seg in segments)
    if kinds == "MLLLZ":
        (_, x0, y0), (_, x1, y1a), (_, x1b, y1), (_, x0b, y1b) = segments[:4]
        if y1a == y0 and x1b == x1 and x0b == x0 and y1b == y1 and x1 > x0 and y1 > y0:
            return x0, y0, x1 - x0, y1 - y0, 0.0
        return None
    if kinds == "MAAAAZ":
        tr, tl, bl, br = segments[1:5]
        r = tr[3]
        if any(a[3] != r or a[5] != 90.0 or a[4] != 90.0 * i for i, a in enumerate(segments[1:5])):
            return None
        if tl[2] != tr[2] or bl[1] != tl[1] or br[1] != tr[1] or br[2] != bl[2]:
            return None
        x0, y0 = tl[1] - r, tl[2] - r
        return x0, y0, tr[1] + r - x0, bl[2] + r - y0, r
    return None


def arc_curves(cx: float, cy: float, r: float, start: float,
               sweep: float) -> list[tuple[tuple[float, float], ...]]:  # fmt: skip
    """An arc segment as cubic Bézier curves, a quarter turn at most each, for outputs that
    draw curves but not arcs (PDF): each (start, control, control, end). A quarter turn's
    curve strays from the circle by under 0.03% of its radius.

    >>> [tuple(round(v, 3) for v in p) for p in arc_curves(0, 0, 1, 0, 90)[0]]
    [(1.0, 0.0), (1.0, -0.552), (0.552, -1.0), (0.0, -1.0)]
    """
    return [
        tuple((cx + r * x, cy + r * y) for x, y in curve) for curve in _unit_curves(start, sweep)
    ]


@functools.lru_cache(maxsize=1024)
def _unit_curves(start: float, sweep: float) -> tuple[tuple[tuple[float, float], ...], ...]:
    """``arc_curves`` on the unit circle about the origin: a drawing's arcs mostly start and
    turn by the same few angles (rounded corners, circles), so these are worked out once."""
    n = max(1, math.ceil(abs(sweep) / 90 - 1e-9))
    step = math.radians(sweep / n)
    k = 4 / 3 * math.tan(step / 4)
    out = []
    a = math.radians(start)
    for _ in range(n):
        b = a + step
        ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
        out.append(((ca, -sa), (ca - k * sa, -sa - k * ca), (cb + k * sb, -sb + k * cb), (cb, -sb)))
        a = b
    return tuple(out)


def _near(p: tuple[float, float], q: tuple[float, float]) -> bool:
    return abs(p[0] - q[0]) < 1e-9 and abs(p[1] - q[1]) < 1e-9


def polyline(points, closed: bool = False) -> tuple[Segment, ...]:
    """The segments through ``points``, closed back to the first if ``closed``."""
    pts = [(float(x), float(y)) for x, y in points]
    if not pts:
        return ()
    segs = [("M", *pts[0]), *(("L", x, y) for x, y in pts[1:])]
    return (*segs, CLOSE) if closed else tuple(segs)


def circle(cx: float, cy: float, r: float) -> tuple[Segment, ...]:
    """A full circle from its rightmost point, clockwise as seen on the page (y down, as
    ``hatch_outline`` goes round it)."""
    return (("M", cx + r, cy), ("A", cx, cy, r, 0.0, -360.0), CLOSE)


def rect(x: float, y: float, w: float, h: float, rx: float = 0.0) -> tuple[Segment, ...]:
    """A rectangle, its corners rounded to ``rx`` (at most half its width or height), drawn
    from the top right counter-clockwise as seen on the page, as ``rect_points``."""
    r = float(min(rx, w / 2, h / 2))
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
        self.looks: dict[Style, tuple] = {}

    def layer(self, node: LayerNode) -> GroupOp:
        bare = LayerNode(node.name, node.layer, node.items)
        items = (*self.items(node.items, node.name, known=True),
                 *(self.layer(s) for s in node.sublayers))  # fmt: skip
        return GroupOp("layer", items, layer=node.name, node=bare)

    def items(self, items, inherited: str, known: bool = False) -> tuple:
        """``items`` on layer ``inherited`` unless they name another. ``known`` says that they
        are the content a layer node holds, which is all on that layer already, so a shape
        needn't be asked which layer it is on."""
        out: list = []
        draw = _DRAW
        for it in items:
            kind = type(it)
            fn = draw.get(kind)
            if fn is None:
                fn = next((f for k, f in draw.items() if isinstance(it, k)), None)
                if fn is None:
                    raise TypeError(f"Cannot draw {kind.__name__}.")
            if known and kind is not Group and kind is not Use:
                fn(self, it, inherited, out)
            else:
                fn(self, it, self.d.layer_of(it, inherited), out)
        return tuple(out)

    def group(self, it: Group, layer: str, out: list) -> None:
        items = self.items(it.items, layer)
        if it.clip is not None:
            items = (ClipOp(rect(*it.clip), items),)
        out.append(GroupOp("group", items, it.transform, it.meta, it.title, layer,
                           source=it))  # fmt: skip

    def use(self, it: Use, layer: str, out: list) -> None:
        c = it.component
        key = (id(c), layer)
        if key not in self.components:
            self.components[key] = self.items(c.items, layer)
        out.append(GroupOp("use", self.components[key], it.transform, it.meta,
                           it.title or c.title, layer, c.name, source=it))  # fmt: skip

    def earth(self, it: Earth, layer: str, out: list) -> None:
        segs = tuple(s for a, b, c, e in earth_strokes(it) for s in (("M", a, b), ("L", c, e)))
        base = self.named(it)
        stroke = (base and base.stroke) or SOIL
        width = base.width if base and base.width is not None else self.sw * 0.5
        out.append(PathOp(segs, layer, stroke=stroke, width=width, source=it))

    def rect(self, it: Rect, layer: str, out: list) -> None:
        self.closed(it, rect(it.x, it.y, it.w, it.h, it.rx), layer, out,
                    ("rect", it.x, it.y, it.w, it.h, it.rx))  # fmt: skip

    def circle(self, it: Circle, layer: str, out: list) -> None:
        self.closed(it, circle(it.cx, it.cy, it.r), layer, out, ("circle", it.cx, it.cy, it.r))

    def polygon(self, it: Polygon, layer: str, out: list) -> None:
        self.closed(it, polyline(it.points, closed=True), layer, out)

    def polyline(self, it: Polyline, layer: str, out: list) -> None:
        out.append(self.path(it, polyline(it.points), layer, self.d.style(it, self.theme)))

    def arc(self, it: Arc, layer: str, out: list) -> None:
        x, y = it.point(it.start)
        segs = (("M", x, y), ("A", float(it.cx), float(it.cy), float(it.r), float(it.start),
                              it.sweep))  # fmt: skip
        out.append(self.path(it, segs, layer, self.d.style(it, self.theme)))

    def line(self, it: Line, layer: str, out: list) -> None:
        s = self.d.style(it, self.theme)
        segs = (("M", float(it.x1), float(it.y1)), ("L", float(it.x2), float(it.y2)))
        out.append(self.path(it, segs, layer, s, element=("line", it.x1, it.y1, it.x2, it.y2)))
        if it.arrow:
            width = s.width if s.width is not None else self.sw
            for head in arrowheads(it, max(width * 6, self.d.font * 0.6)):
                out.append(PathOp(polyline(head, closed=True), layer, fill=s.stroke, source=it,
                                  role="arrow"))  # fmt: skip

    def ring(self, it: Ring, layer: str, out: list) -> None:
        mid, band = (it.r_outer + it.r_inner) / 2, it.r_outer - it.r_inner
        cx, cy = it.cx, it.cy

        def part(r: float, role: str, **look) -> PathOp:
            return PathOp(circle(cx, cy, r), layer, source=it, role=role,
                          element=("circle", cx, cy, r), **look)  # fmt: skip

        parts = [part(it.r_inner, "bore", fill=it.bore),
                 part(mid, "band", stroke=it.stroke, width=band)]  # fmt: skip
        if it.edge:
            parts += [part(r, "edge", stroke=it.edge, width=self.sw * 0.6)
                      for r in (it.r_outer, it.r_inner)]  # fmt: skip
        out.append(GroupOp("shape", tuple(parts), meta=it.meta, title=it.title, layer=layer,
                           source=it))  # fmt: skip

    def label(self, it: Text, layer: str, out: list) -> None:
        s = self.d.style(it, self.theme)
        out.append(self.text(it.x, it.y, it.text, it.size, s.color, it.anchor, it.rotate, layer,
                             it, it.valign, it.line_spacing))  # fmt: skip

    def named(self, it) -> Style | None:
        """What a shape's named style sets (the theme's over the drawing's), or None."""
        name = getattr(it, "style", "")
        if not name:
            return None
        base, themed = self.d.styles.get(name), self.theme.get(name) if self.theme else None
        return themed.over(base or Style()) if themed is not None else base

    def dim(self, it: Dim, layer: str, out: list) -> None:
        font = it.size or self.d.font
        line, ext, ticks, (tx, ty, rot) = dim_geometry(it, self.d.font)
        strokes = (line, *ext, *ticks)
        segs = tuple(s for a, b, c, e in strokes for s in (("M", a, b), ("L", c, e)))
        base = self.named(it)
        if base is None:
            stroke, width, dash, color = MUTED, self.sw, (), MUTED
        else:
            stroke = base.stroke or MUTED
            width = base.width if base.width is not None else self.sw
            dash = dash_pattern(base, width, self.sw) if base.dash or base.linetype else ()
            color = base.color or MUTED
        out.append(PathOp(segs, layer, stroke=stroke, width=width, dash=dash, source=it))
        out.append(self.text(tx, ty, it.text, font, color, "middle", rot, layer, it))

    def look(self, s: Style) -> tuple:
        """A style as a path draws it: fill, opacity, stroke, width and dash pattern; drawings
        hold many shapes in few styles, so each is worked out once (by identity: styles come
        from ``Drawing.style``'s cache, and the one kept here can't be freed and its id reused)."""
        found = self.looks.get(id(s))
        if found is None:
            width = s.width if s.width is not None else self.sw
            dash = dash_pattern(s, width, self.sw) if s.stroke else ()
            found = self.looks[id(s)] = (s.fill, s.opacity, s.stroke, width, dash, s)
        return found

    def path(self, it, segments, layer: str, s: Style, closed: bool = False,
             element: tuple = ()) -> PathOp:  # fmt: skip
        fill, opacity, stroke, width, dash, _ = self.looks.get(id(s)) or self.look(s)
        if not closed:
            fill = opacity = None
        return PathOp(segments, layer, fill, opacity, stroke, width, dash, it, "", "", element)

    def closed(self, it, segments, layer: str, out: list, element: tuple = ()) -> None:
        """A closed shape and, after it, its hatch's strokes."""
        s = self.d.style(it, self.theme)
        out.append(self.path(it, segments, layer, s, closed=True, element=element))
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


# How each kind of shape is lowered: the one place that knows them all.
_DRAW = {Group: _Lowering.group, Use: _Lowering.use, Earth: _Lowering.earth,
         Rect: _Lowering.rect, Circle: _Lowering.circle, Polygon: _Lowering.polygon,
         Polyline: _Lowering.polyline, Arc: _Lowering.arc, Line: _Lowering.line,
         Ring: _Lowering.ring, Text: _Lowering.label, Dim: _Lowering.dim}  # fmt: skip
