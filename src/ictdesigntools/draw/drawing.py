"""A drawing: its frame, shapes, layers and named styles, and the walk every output shares."""

import functools
import math
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from operator import attrgetter

from ..errors import ICTDesignError
from .shapes import (
    Arc,
    Circle,
    Component,
    Dim,
    Earth,
    Group,
    Hatch,
    Line,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
    own_style,
)
from .transform import IDENTITY, Transform

INK, MUTED, SOIL, PAPER = "#0b0b0b", "#52514e", "#9a9890", "#fcfcfb"
UNITS = ("mm", "in")


def hex6(color: str) -> str:
    """A CSS hex color as ``#rrggbb`` (``#abc`` is expanded), for outputs that need six digits."""
    c = color.lstrip("#")
    if len(c) in (3, 4):
        c = "".join(ch * 2 for ch in c[:3])
    return "#" + c[:6].lower()


class LayerError(ICTDesignError):
    """A layer name that the outputs cannot write."""


SEP = "/"  # between a parent layer's name and its sublayer's: "cabling/fiber"
_BAD = set("<>\\\":;?*|='`")  # characters CAD programs refuse in a layer name


@dataclass(frozen=True, slots=True)
class Layer:
    """A layer: shapes shown, hidden, printed and edited together in every output.

    A shape names its layer (``layer="cabling"``); a name with a slash (``"cabling/fiber"``)
    is a sublayer, hidden when its parent is. These settings, declared once in
    ``Drawing.layers``, are what each output understands of them:

    * ``color`` (an AutoCAD color index) and ``linetype``: DXF.
    * ``label``: the name a viewer shows (PDF and Inkscape), the DXF layer's description;
      empty gives the last part of the layer's name.
    * ``visible``: shown when the file is opened. Hidden layers are off in PDF and DXF and
      ``display="none"`` in SVG.
    * ``printable``: printed from PDF (whether shown or not) and plotted from DXF.
    * ``locked``: locked in Inkscape and DXF, and in the PDF viewer's layer panel.
    """

    color: int = 7
    linetype: str = ""
    label: str = ""
    visible: bool = True
    printable: bool = True
    locked: bool = False


# The layers drawings share, bottom to top, so every generated drawing names and stacks its
# content alike: a reader who hides "labels" in one drawing knows what to hide in the next.
STANDARD_LAYERS: dict[str, Layer] = {
    "frame": Layer(7, label="Frame and title block"),
    "spaces": Layer(8, label="Spaces"),
    "grid": Layer(8, label="Grid"),
    "underfloor": Layer(6, label="Underfloor pathways"),
    "equipment": Layer(5, label="Equipment"),
    "pathways": Layer(6, label="Pathways"),
    "power": Layer(1, label="Power"),
    "cabling": Layer(3, label="Cabling"),
    "labels": Layer(7, label="Labels"),
    "dimensions": Layer(2, label="Dimensions"),
    "checks": Layer(1, label="Checks"),
    "notes": Layer(7, label="Notes"),
}


# The kinds of annotation. Each goes on a sublayer of what it annotates ("cabling/labels",
# "equipment/dimensions"), so it shows and hides with it; the top-level "labels", "dimensions"
# and "notes" layers hold what annotates the sheet as a whole (a title, a legend, a scale).
ANNOTATIONS = ("labels", "dimensions", "notes")


def annotation(layer: str, kind: str = "labels") -> str:
    """The sublayer of ``layer`` for its annotations of ``kind`` (labels, dimensions or notes).

    >>> annotation("cabling"), annotation("spaces/clearances", "dimensions")
    ('cabling/labels', 'spaces/clearances/dimensions')
    """
    if kind not in ANNOTATIONS:
        raise LayerError(f"No annotation kind {kind!r}; use one of {', '.join(ANNOTATIONS)}.")
    return f"{check_layer_name(layer)}{SEP}{kind}"


def standard_layers(*names: str, **extra: Layer) -> dict[str, Layer]:
    """``Drawing.layers`` for the named standard layers (all of them when none are named), in
    the standard order, then the ``extra`` ones in the order given.

    >>> list(standard_layers("labels", "cabling"))
    ['cabling', 'labels']
    """
    unknown = [n for n in names if n not in STANDARD_LAYERS]
    if unknown:
        raise LayerError(f"No standard layer {unknown[0]!r}; use one of "
                         f"{', '.join(STANDARD_LAYERS)} or pass it as a keyword.")  # fmt: skip
    chosen = {n: lay for n, lay in STANDARD_LAYERS.items() if not names or n in names}
    return chosen | extra


def check_layer_name(name: str) -> str:
    """``name`` if every output can write it, else a ``LayerError`` that says why."""
    parts = name.split(SEP)
    if not name or not all(p.strip() for p in parts):
        raise LayerError(f"Layer name {name!r} has an empty part; write it as 'parent/child'.")
    bad = sorted(set(name) & _BAD)
    if bad:
        raise LayerError(f"Layer name {name!r} has {''.join(bad)!r}, which CAD programs refuse.")
    return name


@dataclass(frozen=True, slots=True)
class LayerNode:
    """A layer as the outputs write it: its full ``name``, its settings, the content on it in
    drawing order (groups cut down to their parts on this layer) and its sublayers."""

    name: str
    layer: Layer
    items: tuple = ()
    sublayers: tuple[LayerNode, ...] = ()

    @property
    def label(self) -> str:
        """The declared label, else the last part of the name with a capital: "Fiber"."""
        last = self.name.rsplit(SEP, 1)[-1]
        return self.layer.label or last[:1].upper() + last[1:]

    def walk(self) -> Iterator[LayerNode]:
        """This layer and every layer below it, parents first."""
        yield self
        for sub in self.sublayers:
            yield from sub.walk()


@functools.cache
def _linetypes() -> dict[str, tuple[float, ...]]:
    from ..data import rows

    return {r["name"]: tuple(float(v) for v in r["pattern"])
            for r in rows("linetypes", "linetype")}  # fmt: skip


def linetypes() -> tuple[str, ...]:
    """The names of the line types a ``Style`` can take, as in ``data/linetypes.toml``.

    >>> linetypes()[:4]
    ('CONTINUOUS', 'DASHED', 'HIDDEN', 'DASHEDSPACED')
    """
    return tuple(_linetypes())


def linetype_pattern(name: str) -> tuple[float, ...]:
    """The repeat of line type ``name`` in multiples of the line's width: positive lengths
    drawn, negative ones gaps; empty for a continuous line.

    >>> linetype_pattern("center")
    (24.0, -3.0, 0.5, -3.0)
    """
    try:
        return _linetypes()[name.upper()]
    except KeyError:
        raise ValueError(f"No line type {name!r}; use one of {', '.join(_linetypes())}.") from None


def dash_pattern(s: Style, width: float, stroke: float) -> tuple[float, ...]:
    """The lengths, in drawing units, that a line of look ``s`` and ``width`` is drawn in:
    a dash, a gap, a dash, … repeated; empty for a continuous line. A ``linetype`` is scaled by
    the line's width; ``dash`` alone is the library's short dash, 6 and 4 times ``stroke`` (the
    drawing's line width)."""
    if s.linetype:
        if width <= 0:
            return ()
        return tuple(abs(v) * width for v in linetype_pattern(s.linetype))
    if s.dash:
        return (stroke * 6, stroke * 4)
    return ()


DEFAULT_STYLE = Style(dash=False, color=INK, cad_color=False)  # closed shapes: no stroke unless set


@functools.lru_cache(maxsize=4096)
def _resolve(own: Style, named: Style | None, themed: Style | None, line: bool) -> Style:
    """A shape's look from its own values, its named style (the theme's over the drawing's)
    and the defaults. Drawings hold many shapes but few distinct looks, so each is worked out
    once: styles are frozen, so the answer can't go stale."""
    base = named or Style()
    if themed is not None:
        base = themed.over(base)
    s = own.over(base).over(DEFAULT_STYLE)
    if s.stroke is None and line:  # lines are always inked
        s = Style(stroke=INK).over(s)
    return s


_LINES = (Line, Polyline, Arc)
_FILLED = (attrgetter("fill", "stroke", "width", "dash"), lambda v: Style(*v))
_OWN: dict[type, tuple] = {
    Rect: _FILLED, Circle: _FILLED, Polygon: _FILLED,
    Polyline: (attrgetter("stroke", "width", "dash"),
               lambda v: Style(stroke=v[0], width=v[1], dash=v[2])),
    Arc: (attrgetter("stroke", "width", "dash"),
          lambda v: Style(stroke=v[0], width=v[1], dash=v[2])),
    Line: (attrgetter("stroke", "width", "dash"),
           lambda v: Style(stroke=v[0], width=v[1], dash=v[2])),
    Text: (attrgetter("color"), lambda v: Style(color=v)),
}  # fmt: skip
# The looks resolved so far, by shape kind, own values and the identity of the named styles
# (kept alive with the answer, so an id can't be reused while it is a key).
_LOOKS: dict[tuple, tuple] = {}


@dataclass
class Drawing:
    """A drawing in ``units`` (``"mm"``, the default, or ``"in"``), framed by ``view``
    (x, y, width, height; ``fit()`` sets it from the content)."""

    view: tuple[float, float, float, float] = (0.0, 0.0, 100.0, 100.0)
    items: list = field(default_factory=list)
    title: str = ""
    desc: str = ""
    units: str = "mm"
    stroke: float = 0.35  # default line width
    font: float = 2.5  # dimension text size
    layers: dict[str, Layer] = field(default_factory=dict)
    styles: dict[str, Style] = field(default_factory=dict)

    def __post_init__(self):
        if self.units not in UNITS:
            raise ValueError(f"units must be one of {', '.join(UNITS)}")

    def add(self, *items) -> Drawing:
        self.items.extend(items)
        return self

    def style(self, it, theme: dict[str, Style] | None = None) -> Style:
        """The look of a shape: its own values, then its named style (from ``theme`` first,
        then the drawing's), then the defaults."""
        name = getattr(it, "style", "")
        named = self.styles.get(name) if name else None
        themed = theme.get(name) if name and theme else None
        kind = type(it)
        spec = _OWN.get(kind)
        if spec is None:  # a shape of some other kind: the general way
            return _resolve(own_style(it), named, themed, isinstance(it, (Line, Polyline, Arc)))
        key = (kind, spec[0](it), id(named), id(themed))
        found = _LOOKS.get(key)
        if found is None:
            if len(_LOOKS) > 8192:
                _LOOKS.clear()
            style = _resolve(spec[1](spec[0](it)), named, themed, kind in _LINES)
            found = _LOOKS[key] = (style, named, themed)  # the styles kept alive, so ids hold
        return found[0]

    def components(self) -> list[Component]:
        """Every component placed, inner ones first, each once."""
        found: dict[str, Component] = {}

        def visit(items):
            for it in items:
                if isinstance(it, Group):
                    visit(it.items)
                elif isinstance(it, Use):
                    c = it.component
                    if c.name in found:
                        if found[c.name] is not c and found[c.name] != c:
                            raise ValueError(f"Two different components are named {c.name!r}.")
                        continue
                    visit(c.items)
                    found[c.name] = c

        visit(self.items)
        return list(found.values())

    def layer_of(self, it, inherited: str = "0") -> str:
        """The layer a shape is on: its own ``layer`` unless that is "0", else its named
        style's ``layer`` (the drawing's styles), else ``inherited``, its group's. A group or
        a placed component is on its own layer, else ``inherited``."""
        if isinstance(it, (Group, Use)):
            return it.layer or inherited
        own = getattr(it, "layer", "0")
        if own != "0":
            return own
        name = getattr(it, "style", "")
        styled = self.styles[name].layer if name in self.styles else None
        return styled or inherited

    def layer(self, name: str) -> Layer:
        """The settings of layer ``name``: as declared, else its nearest declared parent's
        (without that parent's label), else the defaults."""
        if name in self.layers:
            return self.layers[name]
        parts = name.split(SEP)
        for i in range(len(parts) - 1, 0, -1):
            parent = SEP.join(parts[:i])
            if parent in self.layers:
                return replace(self.layers[parent], label="")
        return Layer()

    def layer_tree(self) -> tuple[LayerNode, ...]:
        """The drawing's content by layer, bottom to top, for the outputs that write layers;
        empty when everything is on layer "0".

        Layers stack in the order of ``layers``, with layer "0" (unless declared) first, then
        standard layers used but not declared, in their standard order, then any others in the
        order they first appear. Among sublayers, annotation sublayers ("labels", "dimensions",
        "notes") come last, so a part's annotations sit over it and its other sublayers.
        Content keeps its order within a layer. A group whose parts are on several layers is
        written once in each, with its transform and meta; a placed component (``Use``) sits
        whole on its own layer, or the layer it inherits."""
        parts: dict[str, list] = {}
        for name, it in _split(self, self.items, "0"):
            parts.setdefault(name, []).append(it)
        if set(parts) <= {"0"}:
            return ()
        for name in [*parts, *self.layers]:
            check_layer_name(name)

        def used(name: str) -> bool:
            return any(n == name or n.startswith(name + SEP) for n in parts)

        order = ["0"] if "0" in parts and "0" not in self.layers else []
        order += [n for n in self.layers if used(n)]
        order += [n for n in STANDARD_LAYERS if used(n) and n not in order]
        order += [n for n in parts if n not in order]
        nodes: dict[str, dict] = {}
        top: list[str] = []
        for name in order:
            chain = name.split(SEP)
            for i in range(1, len(chain) + 1):
                path = SEP.join(chain[:i])
                if path in nodes:
                    continue
                nodes[path] = {"subs": []}
                (nodes[SEP.join(chain[: i - 1])]["subs"] if i > 1 else top).append(path)

        def last(path: str) -> int:  # annotations above the parts they annotate, in kind order
            kind = path.rsplit(SEP, 1)[-1]
            return ANNOTATIONS.index(kind) + 1 if kind in ANNOTATIONS else 0

        def freeze(path: str) -> LayerNode:
            subs = tuple(freeze(p) for p in sorted(nodes[path]["subs"], key=last))
            return LayerNode(path, self.layer(path), tuple(parts.get(path, ())), subs)

        return tuple(freeze(p) for p in top)

    def walk(self) -> Iterator[tuple[object, Transform, str]]:
        """Every shape with its transform to the drawing and its layer, components expanded."""
        yield from walk(self.items, drawing=self)

    def bounds(self) -> tuple[float, float, float, float] | None:
        """The content's extent (x0, y0, x1, y1), or None when empty."""
        boxes = [b for it, t, _ in self.walk() if (b := shape_bounds(it, t, self.font))]
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip

    def fit(self, margin: float = 0.0) -> Drawing:
        """Frame the content with ``margin`` around it."""
        b = self.bounds()
        if b:
            self.view = (b[0] - margin, b[1] - margin, b[2] - b[0] + 2 * margin,
                         b[3] - b[1] + 2 * margin)  # fmt: skip
        return self


def walk(items, transform: Transform = IDENTITY, layer: str = "0", drawing: Drawing | None = None):
    """Every shape in ``items`` with its transform and layer (by ``drawing.layer_of`` when a
    drawing is given, which knows its styles' layers)."""
    d = drawing or Drawing()
    for it in items:
        if isinstance(it, Group):
            yield from walk(it.items, transform @ it.transform, d.layer_of(it, layer), drawing)
        elif isinstance(it, Use):
            inner = it.component.items
            yield from walk(inner, transform @ it.transform, d.layer_of(it, layer), drawing)
        else:
            yield it, transform, d.layer_of(it, layer)


def _split(d: Drawing, items, inherited: str) -> Iterator[tuple[str, object]]:
    """(layer, item) for each item, groups cut into one copy for each layer they reach."""
    for it in items:
        if isinstance(it, Group):
            here = d.layer_of(it, inherited)
            byname: dict[str, list] = {}
            for name, sub in _split(d, it.items, here):
                byname.setdefault(name, []).append(sub)
            if not byname:
                yield here, it
            for name, subs in byname.items():
                yield name, replace(it, items=tuple(subs))
        else:
            yield d.layer_of(it, inherited), it


# --- derived geometry, shared by the outputs ---------------------------------------------------


def arrowheads(it: Line, size: float) -> list[tuple[tuple[float, float], ...]]:
    """Filled triangles at a line's ends, ``size`` long."""
    heads = []
    length = math.hypot(it.x2 - it.x1, it.y2 - it.y1)
    if not it.arrow or length == 0:
        return heads
    ux, uy = (it.x2 - it.x1) / length, (it.y2 - it.y1) / length
    for end in ("start", "end"):
        if it.arrow not in (end, "both"):
            continue
        tip, d = ((it.x1, it.y1), -1) if end == "start" else ((it.x2, it.y2), 1)
        bx, by = tip[0] - d * ux * size, tip[1] - d * uy * size
        px, py = -uy * size / 3, ux * size / 3
        heads.append((tip, (bx + px, by + py), (bx - px, by - py)))
    return heads


def arc_points(it: Arc, steps_per_turn: int = 72) -> list[tuple[float, float]]:
    n = max(2, math.ceil(steps_per_turn * it.sweep / 360))
    return [it.point(it.start + it.sweep * i / n) for i in range(n + 1)]


def _clip(a: float, b: float, cuts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Parts of the interval [a, b] outside every cut interval."""
    parts = [(a, b)]
    for lo, hi in cuts:
        nxt = []
        for p, q in parts:
            if hi <= p or lo >= q:
                nxt.append((p, q))
                continue
            if lo > p:
                nxt.append((p, lo))
            if hi < q:
                nxt.append((hi, q))
        parts = nxt
    return [(p, q) for p, q in parts if q - p > 1e-6]


def earth_strokes(e: Earth) -> list[tuple[float, float, float, float]]:
    """The EARTH pattern as line segments, clipped to the area and around the holes."""
    t = e.tile
    gap = t / 4
    segs = []
    nx, ny = math.ceil(e.w / t), math.ceil(e.h / t)
    for i in range(nx):
        for j in range(ny):
            x0, y0 = e.x + i * t, e.y + j * t
            for k in (1, 2, 3):
                if (i + j) % 2 == 0:  # three horizontal strokes
                    y = y0 + k * gap
                    if y >= e.y + e.h:
                        continue
                    a, b = x0 + gap * 0.5, min(x0 + t - gap * 0.5, e.x + e.w)
                    cuts = [(hx, hx + hw) for hx, hy, hw, hh in e.holes if hy <= y <= hy + hh]
                    segs += [(p, y, q, y) for p, q in _clip(a, b, cuts)]
                else:  # three vertical strokes
                    x = x0 + k * gap
                    if x >= e.x + e.w:
                        continue
                    a, b = y0 + gap * 0.5, min(y0 + t - gap * 0.5, e.y + e.h)
                    cuts = [(hy, hy + hh) for hx, hy, hw, hh in e.holes if hx <= x <= hx + hw]
                    segs += [(x, p, x, q) for p, q in _clip(a, b, cuts)]
    return segs


def earth_pieces(e: Earth) -> list[tuple[float, float, float, float]]:
    """The earth rectangle cut into rectangles that leave out its holes (bands above and below
    each hole, and pieces either side of it)."""
    pieces = [(e.x, e.y, e.w, e.h)]
    for hx, hy, hw, hh in e.holes:
        nxt = []
        for x, y, w, h in pieces:
            if hx >= x + w or hx + hw <= x or hy >= y + h or hy + hh <= y:
                nxt.append((x, y, w, h))
                continue
            top, bottom = max(y, hy), min(y + h, hy + hh)
            right = min(hx + hw, x + w)
            nxt += [(x, y, w, top - y), (x, bottom, w, y + h - bottom),
                    (x, top, max(hx, x) - x, bottom - top),
                    (right, top, x + w - right, bottom - top)]  # fmt: skip
        pieces = [pc for pc in nxt if pc[2] > 1e-6 and pc[3] > 1e-6]
    return pieces


def dim_geometry(d: Dim, font: float):
    """Dimension line, extension lines, tick marks and text position (x, y, rotation); the
    dimension's own ``size`` replaces ``font``."""
    font = d.size or font
    s = 1.0 if d.offset >= 0 else -1.0
    if d.vertical:
        x = d.x1 + d.offset
        line = (x, d.y1, x, d.y2)
        ext = [(d.x1, d.y1, x + font * 0.3 * s, d.y1), (d.x2, d.y2, x + font * 0.3 * s, d.y2)]
        ticks = [(x - font * 0.25, y - font * 0.25, x + font * 0.25, y + font * 0.25)
                 for y in (d.y1, d.y2)]  # fmt: skip
        text = (x + s * font * 0.75, (d.y1 + d.y2) / 2, 90.0)
    else:
        y = d.y1 - d.offset
        line = (d.x1, y, d.x2, y)
        ext = [(d.x1, d.y1, d.x1, y - font * 0.3 * s), (d.x2, d.y2, d.x2, y - font * 0.3 * s)]
        ticks = [(x - font * 0.25, y + font * 0.25, x + font * 0.25, y - font * 0.25)
                 for x in (d.x1, d.x2)]  # fmt: skip
        text = ((d.x1 + d.x2) / 2, y - s * font * 0.75, 0.0)
    return line, ext, ticks, text


def rect_points(it: Rect, steps: int = 8) -> list[tuple[float, float]]:
    """The outline of a rectangle, its corners rounded to ``rx`` with ``steps`` per corner."""
    r = min(it.rx, it.w / 2, it.h / 2)
    x0, y0, x1, y1 = it.x, it.y, it.x + it.w, it.y + it.h
    if r <= 0:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, 0), (x0 + r, y0 + r, 90), (x0 + r, y1 - r, 180),
                       (x1 - r, y1 - r, 270)):  # fmt: skip
        for i in range(steps + 1):
            t = math.radians(a0 + 90 * i / steps)
            pts.append((cx + r * math.cos(t), cy - r * math.sin(t)))
    return pts


def text_box(it: Text) -> list[tuple[float, float]]:
    """The corners of the box a ``Text`` takes: its widest line across, and from the top of
    the capitals on its first line to below the descenders of its last."""
    from .text import CAP_HEIGHT, DESCENT, baselines, text_width

    w = text_width(it.text, it.size)
    x0 = {"start": 0.0, "middle": -w / 2, "end": -w}[it.anchor]
    rows = baselines(it.text, it.size, it.valign, it.line_spacing)
    top, bottom = rows[0][1] - it.size * CAP_HEIGHT, rows[-1][1] + it.size * DESCENT
    rot = Transform.rotate(it.rotate)
    return [
        (it.x + px, it.y + py)
        for px, py in (rot.vector(x, y) for x in (x0, x0 + w) for y in (top, bottom))
    ]


def outline(it, font: float) -> list[tuple[float, float]]:
    """Points that bound a shape in its own coordinates (circles as their bounding square)."""
    if isinstance(it, (Rect,)):
        return [(it.x, it.y), (it.x + it.w, it.y + it.h), (it.x + it.w, it.y), (it.x, it.y + it.h)]
    if isinstance(it, (Circle, Ring)):
        r = it.r if isinstance(it, Circle) else it.r_outer
        return [(it.cx + dx * r, it.cy + dy * r) for dx in (-1, 1) for dy in (-1, 1)]
    if isinstance(it, (Polygon, Polyline)):
        return list(it.points)
    if isinstance(it, Arc):
        return arc_points(it)
    if isinstance(it, Line):
        return [(it.x1, it.y1), (it.x2, it.y2)]
    if isinstance(it, Text):
        return text_box(it)
    if isinstance(it, Dim):
        line, ext, ticks, (tx, ty, _rot) = dim_geometry(it, font)
        pts = [(s[0], s[1]) for s in (line, *ext, *ticks)]
        pts += [(s[2], s[3]) for s in (line, *ext, *ticks)]
        half = font * 0.6
        return pts + [(tx - half, ty - half), (tx + half, ty + half)]
    if isinstance(it, Earth):
        return [(it.x, it.y), (it.x + it.w, it.y + it.h)]
    return []


def shape_bounds(it, t: Transform, font: float) -> tuple[float, float, float, float] | None:
    pts = [t.apply(x, y) for x, y in outline(it, font)]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# --- hatches -------------------------------------------------------------------------------------

MAX_HATCH_STROKES = 200_000  # in one shape: past it the scale is surely wrong for the drawing
# The AutoCAD Color Index's standard colors, for a hatch that names one; others take the line's.
ACI = {1: "#ff0000", 2: "#ffff00", 3: "#00ff00", 4: "#00ffff", 5: "#0000ff", 6: "#ff00ff",
       7: INK, 8: "#808080", 9: "#c0c0c0"}  # fmt: skip


@functools.cache
def _hatches() -> dict[str, tuple]:
    from ..data import rows

    return {r["name"]: tuple((float(f["angle"]), tuple(f["base"]), tuple(f["offset"]),
                              tuple(float(v) for v in f["dashes"])) for f in r["lines"])
            for r in rows("hatches", "hatch")}  # fmt: skip


def hatches() -> tuple[str, ...]:
    """The names of the hatch patterns every output draws (``SOLID`` and those in
    ``data/hatches.toml``); DXF also takes any other name a CAD program knows.

    >>> hatches()[:3]
    ('SOLID', 'ANSI31', 'ANSI32')
    """
    return ("SOLID", *_hatches())


def hatch_outline(it) -> list[tuple[float, float]]:
    """The closed outline a hatch fills, for the shapes that take one."""
    if isinstance(it, Rect):
        return rect_points(it)
    if isinstance(it, Circle):
        return [(it.cx + it.r * math.cos(2 * math.pi * i / 72),
                 it.cy + it.r * math.sin(2 * math.pi * i / 72)) for i in range(72)]  # fmt: skip
    if isinstance(it, Polygon):
        return list(it.points)
    return []


def hatch_segments(points, h: Hatch, units: str = "mm",
                   dot: float = 0.1) -> list[tuple[float, float, float, float]]:  # fmt: skip
    """The strokes of hatch ``h`` across the closed outline ``points`` (drawing coordinates,
    y down), cut to it: each (x1, y1, x2, y2). Inside is by the even-odd rule. A pattern's dots
    are strokes ``dot`` long. ``SOLID``, and a name not in ``hatches()``, give none: the fill
    draws a solid hatch, and only DXF knows other patterns.

    The pattern is AutoCAD's metric definition at ``h.scale`` (millimeters, so a drawing in
    inches takes it at 1/25.4) turned by ``h.angle``, counter-clockwise as seen on the page,
    with its origin at the drawing's: as in DXF, so the outputs line up.

    >>> square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    >>> len(hatch_segments(square, Hatch("ANSI31")))  # 45° lines 3.175 mm apart
    5

    Raises
    ------
    ValueError
        The pattern would take more than ``MAX_HATCH_STROKES`` strokes in this outline.
    """
    families = _hatches().get(h.pattern.upper())
    if not families or len(points) < 3 or h.scale <= 0:
        return []
    k = h.scale / (25.4 if units == "in" else 1.0)
    turn = math.radians(h.angle)
    cos_t, sin_t = math.cos(turn), math.sin(turn)

    def rotated(x: float, y: float) -> tuple[float, float]:  # y up, then down for the page
        return k * (x * cos_t - y * sin_t), -k * (x * sin_t + y * cos_t)

    edges = list(zip(points, [*points[1:], points[0]], strict=True))
    out: list[tuple[float, float, float, float]] = []
    for angle, base, offset, dashes in families:
        a = math.radians(angle + h.angle)
        ux, uy = math.cos(a), -math.sin(a)  # along the lines, on the page
        nx, ny = -uy, ux
        bx, by = rotated(*base)
        ox, oy = rotated(*offset)
        gap = ox * nx + oy * ny  # between lines, across them
        if abs(gap) < 1e-12:
            continue
        across = [(x - bx) * nx + (y - by) * ny for x, y in points]
        first, last = sorted((min(across) / gap, max(across) / gap))
        lengths = [abs(v) * k for v in dashes]
        period = sum(lengths)
        for i in range(math.ceil(first), math.floor(last) + 1):
            qx, qy = bx + i * ox, by + i * oy
            hits = []
            for (x1, y1), (x2, y2) in edges:
                d1 = (x1 - qx) * nx + (y1 - qy) * ny
                d2 = (x2 - qx) * nx + (y2 - qy) * ny
                if (d1 > 0) != (d2 > 0):
                    t1 = (x1 - qx) * ux + (y1 - qy) * uy
                    t2 = (x2 - qx) * ux + (y2 - qy) * uy
                    hits.append(t1 + (t2 - t1) * d1 / (d1 - d2))
            hits.sort()
            for t0, t1 in zip(hits[::2], hits[1::2], strict=False):
                for p, q in _dashed(t0, t1, dashes, lengths, period, dot):
                    out.append((qx + p * ux, qy + p * uy, qx + q * ux, qy + q * uy))
            if len(out) > MAX_HATCH_STROKES:
                raise ValueError(f"Hatch {h.pattern} at scale {h.scale:g} takes over "
                                 f"{MAX_HATCH_STROKES:,} strokes in one shape; raise its "
                                 "scale.")  # fmt: skip
    return out


def _dashed(t0: float, t1: float, dashes, lengths, period: float, dot: float):
    """The drawn parts of [t0, t1] along a line whose dash pattern starts at 0."""
    if not dashes or period <= 0:
        yield t0, t1
        return
    pos = math.floor(t0 / period) * period
    while pos < t1:
        for raw, length in zip(dashes, lengths, strict=True):
            if raw > 0 and pos + length > t0 and pos < t1:
                yield max(pos, t0), min(pos + length, t1)
            elif raw == 0 and t0 <= pos <= t1:
                yield pos, min(pos + dot, t1)
            pos += length
            if pos >= t1:
                return


def hatch_look(drawing: Drawing, s: Style) -> tuple[str, float]:
    """The color and line width of a hatch's strokes: the hatch's AutoCAD color if it is one of
    the standard nine, else the outline's color, else ink; half the drawing's line width."""
    h = s.hatch
    color = ACI.get(h.color) if h is not None and h.color is not None else None
    return color or s.stroke or INK, drawing.stroke * 0.5
