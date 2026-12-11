"""What a drawing is made of: shapes, groups, and components placed with ``Use``.

Coordinates are drawing units (millimeters unless the drawing says otherwise), x to the right
and y down from the top-left, as in SVG. Each shape's look comes from its named ``style`` in the
drawing, overridden by any of ``fill``, ``stroke``, ``width`` and ``dash`` set on the shape.
"""

import math
from dataclasses import dataclass

from .transform import IDENTITY, Transform


@dataclass(frozen=True, slots=True)
class Meta:
    """What a part is, for interactive pages and cross-references: an ``id`` unique in the
    drawing, a ``kind`` (``"port"``, ``"conduit"``, …) and string ``data``. The SVG output
    writes them as ``data-id``, ``data-kind`` and ``data-<key>`` attributes."""

    id: str = ""
    kind: str = ""
    data: tuple[tuple[str, str], ...] = ()

    @staticmethod
    def of(id: str = "", kind: str = "", **data: object) -> Meta:
        return Meta(id, kind, tuple((k, str(v)) for k, v in data.items()))

    def __bool__(self) -> bool:
        return bool(self.id or self.kind or self.data)


@dataclass(frozen=True, slots=True)
class Hatch:
    """How a closed shape (a ``Rect``, ``Circle`` or ``Polygon``) is hatched: ``"SOLID"`` or a
    named pattern such as ``"ANSI31"``, ``"AR-CONC"`` or ``"EARTH"``, at ``scale`` (1 is
    AutoCAD's metric size, in millimeters) and turned by ``angle`` degrees, with an AutoCAD
    color index (None: the layer's color in CAD, the outline's elsewhere).

    DXF writes a native, editable HATCH. SVG, PDF and PNG draw the patterns
    ``draw.hatches()`` lists as strokes over the shape's fill, lined up with the DXF; a solid
    hatch is the fill there."""

    pattern: str = "SOLID"
    scale: float = 1.0
    color: int | None = None
    angle: float = 0.0
    outline: bool = False  # also draw the boundary, e.g. so CAD can snap to a bar's center


@dataclass(frozen=True, slots=True)
class Style:
    """A named look. ``None`` leaves a value to the next style down (the drawing's, then the
    built-in default); colors are CSS hex strings. ``layer`` puts the shapes drawn in this style
    on a layer, as a CAD layer carries a look: a shape's own ``layer`` comes first, then its
    style's, then its group's (see ``Drawing.layer_of``).

    ``linetype`` draws a line in a named line type, by its AutoCAD name (``"DASHED"``,
    ``"CENTER"``, ``"PHANTOM"``, …; ``draw.linetypes()`` lists them) and to ISO 128-2
    proportions: its dashes and gaps are multiples of the line's width, so a thicker line has
    longer dashes, as on a drawing to standard. It wins over ``dash``, which draws the library's
    own short dash, scaled by the drawing's ``stroke``."""

    fill: str | None = None
    stroke: str | None = None
    width: float | None = None  # stroke width, drawing units; None: the drawing's stroke
    dash: bool | None = None
    color: str | None = None  # text color
    hatch: Hatch | None = None  # CAD fill for closed shapes
    cad_color: bool | None = None  # carry the stroke color into CAD as a true color
    opacity: float | None = None  # of the fill, 0 to 1; SVG and PDF (CAD fills stay opaque)
    layer: str | None = None  # the layer of shapes in this style that name none of their own
    linetype: str | None = None  # a named line type ("CENTER"); see ``draw.linetypes()``

    def over(self, base: Style) -> Style:
        """This style with ``base`` filling what it leaves unset."""
        pairs = zip(_fields(self), _fields(base), strict=True)
        return Style(*(mine if mine is not None else theirs for mine, theirs in pairs))


def _fields(s: Style) -> tuple:
    return (s.fill, s.stroke, s.width, s.dash, s.color, s.hatch, s.cad_color, s.opacity, s.layer,
            s.linetype)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Rect:
    x: float
    y: float
    w: float
    h: float
    fill: str | None = None
    stroke: str | None = None
    width: float | None = None
    rx: float = 0.0
    layer: str = "0"
    title: str = ""
    style: str = ""
    dash: bool | None = None
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Circle:
    cx: float
    cy: float
    r: float
    fill: str | None = None
    stroke: str | None = None
    width: float | None = None
    layer: str = "0"
    title: str = ""
    style: str = ""
    dash: bool | None = None
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Ring:
    """A tube wall between two radii, with its bore filled: a conduit, duct or tube in
    section. ``edge`` outlines both radii so a light wall still shows; ``cad_color`` carries
    the wall color into CAD."""

    cx: float
    cy: float
    r_outer: float
    r_inner: float
    color: str
    bore: str = "#fcfcfb"
    layer: str = "0"
    title: str = ""
    edge: str | None = None
    cad_color: bool = False
    meta: Meta = Meta()
    style: str = ""  # only names a CSS class (``to_svg(classes=True)``); colors are above


@dataclass(frozen=True, slots=True)
class Polygon:
    """A closed outline through ``points``."""

    points: tuple[tuple[float, float], ...]
    fill: str | None = None
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    title: str = ""
    style: str = ""
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Polyline:
    """An open path through ``points``, e.g. a cable's route or a leader."""

    points: tuple[tuple[float, float], ...]
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    title: str = ""
    style: str = ""
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Arc:
    """Part of a circle from ``start`` to ``end`` degrees, counter-clockwise as seen on the
    page, with 0 pointing right."""

    cx: float
    cy: float
    r: float
    start: float
    end: float
    stroke: str | None = None
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    style: str = ""
    meta: Meta = Meta()

    def point(self, degrees: float) -> tuple[float, float]:
        t = math.radians(degrees)
        return self.cx + self.r * math.cos(t), self.cy - self.r * math.sin(t)

    @property
    def sweep(self) -> float:
        return (self.end - self.start) % 360 or 360.0


@dataclass(frozen=True, slots=True)
class Line:
    x1: float
    y1: float
    x2: float
    y2: float
    color: str | None = None  # the stroke
    width: float | None = None
    dash: bool | None = None
    layer: str = "0"
    arrow: str = ""  # "", "start", "end" or "both"
    style: str = ""
    meta: Meta = Meta()


@dataclass(frozen=True, slots=True)
class Text:
    """Text set in DejaVu Sans (``draw.text``). A newline starts a new line, ``line_spacing``
    times ``size`` below. ``anchor`` places the lines across from ``x``; ``valign`` places
    them up and down from ``y``: by the top of the capitals on the first line (``top``), the
    middle of the text from there to the last baseline (``middle``), the last baseline
    (``bottom``) or the first baseline (``baseline``)."""

    x: float
    y: float
    text: str
    size: float  # drawing units, the em height
    color: str | None = None
    anchor: str = "middle"  # start, middle, end
    rotate: float = 0.0  # degrees, counter-clockwise as read on the page
    layer: str = "0"
    style: str = ""
    meta: Meta = Meta()
    valign: str = "middle"  # top, middle, bottom, baseline
    line_spacing: float = 1.2  # baseline to baseline, in multiples of size


@dataclass(frozen=True, slots=True)
class Dim:
    """A linear dimension between two points, drawn offset to one side. Its text size is the
    drawing's ``font``."""

    x1: float
    y1: float
    x2: float
    y2: float
    text: str
    offset: float  # positive is up (horizontal) or right (vertical)
    vertical: bool = False
    layer: str = "DIM"


@dataclass(frozen=True, slots=True)
class Earth:
    """Soil in the CAD "EARTH" style over a rectangle, leaving out the holes (rectangles):
    alternating tiles of three horizontal and three vertical strokes. In DXF it is a native
    EARTH hatch, so CAD users can edit it."""

    x: float
    y: float
    w: float
    h: float
    holes: tuple[tuple[float, float, float, float], ...] = ()
    tile: float = 25.0
    layer: str = "EARTH"


@dataclass(frozen=True, slots=True)
class Group:
    """Shapes moved, turned or scaled together. ``layer``, when set, is given to children
    left on layer "0".

    ``clip`` (x, y, width, height, in the group's own coordinates) shows only what is inside
    that rectangle, as a cropped view on a sheet does. SVG, PDF and PNG clip the shapes as
    they are, so a shape cut by the edge keeps its title and meta; DXF has no clip, so it
    cuts the geometry there."""

    items: tuple = ()
    transform: Transform = IDENTITY
    title: str = ""
    layer: str = ""
    meta: Meta = Meta()
    clip: tuple[float, float, float, float] | None = None


@dataclass(frozen=True, slots=True)
class Component:
    """A part drawn once, in its own coordinates, and placed many times with ``Use``: a 1U
    panel, a connector, a duct bundle. SVG writes it once in ``<defs>``; DXF makes it a block.
    ``name`` must be unique in the drawing."""

    name: str
    items: tuple = ()
    title: str = ""


@dataclass(frozen=True, slots=True)
class Use:
    """A component placed by ``transform``."""

    component: Component
    transform: Transform = IDENTITY
    title: str = ""
    layer: str = ""
    meta: Meta = Meta()


SHAPES = (Rect, Circle, Ring, Polygon, Polyline, Arc, Line, Text, Dim, Earth)
STYLED = (Rect, Circle, Polygon, Polyline, Arc, Line, Text)


def own_style(it) -> Style:
    """The look set on the shape itself."""
    if isinstance(it, Line):
        return Style(stroke=it.color, width=it.width, dash=it.dash)
    if isinstance(it, Text):
        return Style(color=it.color)
    return Style(fill=getattr(it, "fill", None), stroke=getattr(it, "stroke", None),
                 width=getattr(it, "width", None), dash=getattr(it, "dash", None))  # fmt: skip
