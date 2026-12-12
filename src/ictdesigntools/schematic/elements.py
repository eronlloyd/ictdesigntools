"""Schematic elements: what a ``Schematic`` places, and how each is placed.

An element is drawn in its own coordinates and placed by the schematic: from where the last
element ended, or from a point given with ``at``, in a direction. Its chaining methods each
return the element, so a placement reads as one line:

>>> from ictdesigntools.schematic import Line
>>> Line().down().length(20).label("400 A")  # doctest: +ELLIPSIS
<Line ...>

There are two kinds. A **two-terminal** element (``Line``, ``Arrow``, ``Gap`` and the symbols
built on ``Element2Term``) runs from its ``start`` to its ``end`` anchor and turns to face its
direction; ``length``, ``to``, ``tox`` and ``toy`` set how far it reaches. A **block**
(``Box``, ``Dot``, ``Label``) keeps its text upright: its direction picks the side it is
entered from and the side the chain leaves from (a ``Box`` placed going down is entered at its
``north`` anchor and left from its ``south``).

Once placed, an element's anchors are points on the drawing, read as attributes
(``box.east``, ``line.end``) or from ``anchors``, and given to the next element's ``at``.

Elements carry data (``id``, ``data``) for labels and for ``Meta`` on interactive pages, but
check nothing: checks stay with the models a schematic is drawn from.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace

from ..draw.drawing import annotation, shape_bounds, walk
from ..draw.shapes import Circle, Group, Meta, Rect, Text
from ..draw.shapes import Line as LineShape
from ..draw.text import text_width
from ..draw.transform import IDENTITY, Transform
from ..errors import ICTDesignError

Point = tuple[float, float]

DIRECTIONS = {"right": 0.0, "up": 90.0, "left": 180.0, "down": 270.0}
LOCS = ("top", "bottom", "left", "right", "center")

# The anchor a block is entered at and the one the chain leaves from, by direction.
_BLOCK_ENDS = {0: ("west", "east"), 1: ("south", "north"), 2: ("east", "west"),
               3: ("north", "south")}  # fmt: skip


class SchematicError(ICTDesignError):
    """An element placed or read in a way the schematic cannot draw."""


@dataclass(frozen=True, slots=True)
class Context:
    """What an element needs from its schematic to draw itself: the default length of a
    two-terminal element and the text size, in millimeters, and the symbol look, ``"ieee"``
    or ``"iec"`` (see ``Schematic``)."""

    unit_mm: float = 10.0
    font_mm: float = 2.5
    gap_mm: float = 1.5  # between an element and its labels
    symbols: str = "ieee"


@dataclass(frozen=True, slots=True)
class Placed:
    """An element as placed: its shapes (as one group), its labels and its anchors, all in
    drawing coordinates, and the point the chain continues from."""

    group: Group
    labels: tuple[Text, ...]
    anchors: dict[str, Point]
    exit: Point
    theta: float


def _norm(theta: float) -> float:
    return theta % 360.0


def _quadrant(theta: float) -> int:
    """0 right, 1 up, 2 left, 3 down: the nearest of the four directions."""
    return round(_norm(theta) / 90.0) % 4


class Element:
    """The base of every schematic element.

    A subclass draws itself in ``local(ctx, length_mm)``, returning its shapes and its anchors
    in its own coordinates, and says whether it ``rotates`` to face its direction
    (two-terminal elements) or stays upright (blocks), and whether the chain ``moves`` on
    from it.

    Parameters
    ----------
    label : str, optional
        A label to place by the element, where ``label()`` would put it by default.
    device : str, optional
        Its device function number as IEEE C37.2 gives them (``"52"`` for an AC circuit
        breaker, ``"50/51G"`` for several functions), drawn on the side opposite its label
        and listed in a legend.
    ident : str or identifier, optional
        Its ANSI/TIA-606 identifier, for elements that have one (a room's ``Space``, a
        cabinet's ``Rack``, a panel's ``Panel``, a link's ``Cable``, from
        ``ictdesigntools.identifiers``), or its text, which is parsed and so checked. It is
        written to the element's ``Meta``, and a block with no text of its own shows it.
    id : str, optional
        An id unique in the schematic, written to the element's ``Meta``.
    layer : str, optional
        The layer the element's shapes are on; empty gives its ``default_layer``. Its labels
        go on that layer's ``labels`` sublayer.
    **data
        Values carried into the element's ``Meta`` (a rating, a port count), for labels and
        interactive pages.
    """

    kind = "element"
    default_layer = "equipment"
    rotates = True
    moves = True
    ends: tuple[str, str] | None = None  # entry and exit anchors, whatever the direction
    obstacle = False  # routes keep out of it (``Schematic.route``)
    legend_text = ""  # what it means, in a legend; empty leaves it out
    ident_type: type | None = None  # its TIA-606 identifier's class, if it takes one

    def __init__(self, label: str = "", *, device: str = "", ident: object = None, id: str = "",
                 layer: str = "", **data: object):  # fmt: skip
        self.ident = self._parse_ident(ident) if ident is not None else None
        if self.ident is not None:
            data["ident"] = str(self.ident)
        if device:
            from .power import device_functions

            device_functions(device)  # a SchematicError for an unknown number
            data["device"] = device
        self.id = id
        self.device = device
        self.data = dict(data)
        self._layer = layer
        self._theta: float | None = None
        self._at: Point | None = None
        self._anchor: str | None = None
        self._to: Point | None = None
        self._tox: float | None = None
        self._toy: float | None = None
        self._length_mm: float | None = None
        self._drop: str | None = None
        self._hold = False
        self._main = False
        self._labels: list[tuple[str, str | None, float]] = []
        self.placed: Placed | None = None
        if label:
            self.label(label)

    def __repr__(self) -> str:
        where = f" at {self.anchors['start']}" if self.placed else ""
        return f"<{type(self).__name__}{where} {id(self):#x}>"

    # --- what a subclass draws -------------------------------------------------------------

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        """The element's shapes and anchors in its own coordinates. ``length_mm`` is how far a
        two-terminal element reaches, from ``start`` at (0, 0) to ``end`` at (length, 0)."""
        return [], {"start": (0.0, 0.0), "end": (length_mm, 0.0), "center": (length_mm / 2, 0)}

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        """Text drawn upright with the element (a box's name), in drawing coordinates."""
        return []

    def _parse_ident(self, ident: object) -> object:
        kind = self.ident_type
        if kind is None:
            raise SchematicError(f"A {type(self).__name__} takes no TIA-606 identifier.")
        if isinstance(ident, kind):
            return ident
        if not isinstance(ident, str):
            raise SchematicError(f"ident is a {kind.__name__} or its text, not {ident!r}.")
        try:
            return kind.parse(ident)
        except ValueError as exc:
            raise SchematicError(f"{type(self).__name__} ident: {exc}") from None

    def rating_text(self) -> str:
        """Its ratings in words, from the values it was given (``Breaker(trip_a=600)``), drawn
        as a label after any others; empty when it has none."""
        return ""

    def legend(self) -> tuple[str, Element] | None:
        """Its row in a legend: what it means and a fresh, unplaced sample of it to draw, or
        ``None`` to leave it out. Elements whose look depends on an option (a breaker's
        draw-out, a link's media) describe that look."""
        if not self.legend_text:
            return None
        return self.legend_text, type(self)()

    # --- chaining ---------------------------------------------------------------------------

    def theta(self, degrees: float) -> Element:
        """Point the element ``degrees`` counter-clockwise from right, as on the page."""
        self._theta = float(degrees)
        return self

    def right(self) -> Element:
        """Point the element right."""
        return self.theta(0)

    def up(self) -> Element:
        """Point the element up."""
        return self.theta(90)

    def left(self) -> Element:
        """Point the element left."""
        return self.theta(180)

    def down(self) -> Element:
        """Point the element down."""
        return self.theta(270)

    def at(self, point: Point, dx_mm: float = 0.0, dy_mm: float = 0.0) -> Element:
        """Start the element at ``point`` (an anchor of a placed element), moved by
        ``dx_mm`` and ``dy_mm``, instead of where the last element ended."""
        self._at = (float(point[0]) + dx_mm, float(point[1]) + dy_mm)
        return self

    def anchor(self, name: str) -> Element:
        """Put this element's anchor ``name`` at the start point, instead of ``start`` (or,
        for a block, the side it is entered from)."""
        self._anchor = name
        return self

    def to(self, point: Point) -> Element:
        """Run a two-terminal element from its start to ``point``, whatever its direction."""
        self._to = (float(point[0]), float(point[1]))
        return self

    def tox(self, x: float | Point) -> Element:
        """Run a two-terminal element in its direction until it reaches ``x`` (a number, or
        the x of a point)."""
        self._tox = float(x[0]) if isinstance(x, tuple) else float(x)
        return self

    def toy(self, y: float | Point) -> Element:
        """Run a two-terminal element in its direction until it reaches ``y`` (a number, or
        the y of a point)."""
        self._toy = float(y[1]) if isinstance(y, tuple) else float(y)
        return self

    def length(self, length_mm: float) -> Element:
        """Make a two-terminal element ``length_mm`` long instead of the schematic's unit."""
        if length_mm <= 0:
            raise SchematicError(f"length must be positive, not {length_mm}.")
        self._length_mm = float(length_mm)
        return self

    def drop(self, name: str) -> Element:
        """Continue the chain from anchor ``name`` instead of ``end`` (or a block's far
        side)."""
        self._drop = name
        return self

    def hold(self) -> Element:
        """Leave the chain where it was before this element."""
        self._hold = True
        return self

    def label(self, text: str, loc: str | None = None, ofst_mm: float = 0.0) -> Element:
        """Label the element. ``loc`` is ``"top"``, ``"bottom"``, ``"left"``, ``"right"`` or
        ``"center"``, on the page whatever the element's direction; by default a label goes
        above an element placed going across the page and to the right of one placed going up
        or down, so it keeps clear of the chain. ``ofst_mm`` moves it further out. A newline
        starts another line; several labels at one place stack outward."""
        if loc is not None and loc not in LOCS:
            raise SchematicError(f"No label place {loc!r}; use one of {', '.join(LOCS)}.")
        self._labels.append((text, loc, ofst_mm))
        return self

    def main(self) -> Element:
        """Draw the element's lines heavier, at the schematic's ``main_mm``: the main path of
        a single line (the service, the bus, the feeders to the UPS) against its branches.
        A symbol on the line keeps its own weight; only the line through it is heavier."""
        self._main = True
        return self

    def layer(self, name: str) -> Element:
        """Put the element on layer ``name`` (its labels go on ``name/labels``)."""
        self._layer = name
        return self

    # --- once placed ------------------------------------------------------------------------

    @property
    def layer_name(self) -> str:
        """The layer the element's shapes are on."""
        return self._layer or self.default_layer

    @property
    def anchors(self) -> dict[str, Point]:
        """The element's anchors, in drawing coordinates, once it is placed."""
        if self.placed is None:
            raise SchematicError(f"{type(self).__name__} is not placed yet; add it first.")
        return self.placed.anchors

    def __getattr__(self, name: str) -> Point:
        if name.startswith("_") or name == "placed":
            raise AttributeError(name)
        anchors = self.anchors
        if name in anchors:
            return anchors[name]
        raise AttributeError(f"{type(self).__name__} has no anchor {name!r}; it has "
                             f"{', '.join(anchors)}.")  # fmt: skip

    def place(self, ctx: Context, here: Point, theta: float) -> Placed:
        """Place the element from ``here`` going ``theta``, unless it was told otherwise, and
        remember where it went. A ``Schematic`` calls this as elements are added."""
        if self.placed is not None:
            raise SchematicError(f"This {type(self).__name__} is already placed; make another.")
        start = self._at if self._at is not None else here
        theta = self._theta if self._theta is not None else theta
        length_mm = self._length_mm if self._length_mm is not None else ctx.unit_mm
        if self.rotates:
            theta, length_mm = self._reach(start, theta, length_mm)
        elif self._to is not None or self._tox is not None or self._toy is not None:
            raise SchematicError(f"A {type(self).__name__} has its own size; to, tox and toy "
                                 "are for two-terminal elements.")  # fmt: skip
        shapes, local = self.local(ctx, length_mm)
        if self.ends:
            entry, leave = self.ends
        else:
            entry, leave = ("start", "end") if self.rotates else _BLOCK_ENDS[_quadrant(theta)]
        if not self.moves:
            leave = entry
        anchor = self._anchor or entry
        self._check(anchor, local)
        turn = Transform.rotate(theta) if self.rotates else IDENTITY
        ax, ay = turn.apply(*local[anchor])
        t = Transform.translate(start[0] - ax, start[1] - ay) @ turn
        anchors = {name: _round(t.apply(*p)) for name, p in local.items()}
        exit_name = self._drop or leave
        self._check(exit_name, local)
        exit_ = here if self._hold else anchors[exit_name]
        meta = Meta.of(self.id, self.kind, **self.data) if (self.id or self.data) else Meta()
        if self._main:
            shapes = [replace(s, style="main") if getattr(s, "style", "") == "wire" else s
                      for s in shapes]  # fmt: skip
        group = Group(tuple(shapes), t, layer=self.layer_name, meta=meta)
        texts = self.text_items(ctx, anchors)
        bounds = self._bounds(group, texts, ctx, anchors)
        extra = []
        if rating := self.rating_text():
            extra.append((rating, None, 0.0))
        if self.device:
            extra.append((self.device, _OPPOSITE[self._default_loc(theta)], 0.0))
        labels = tuple(texts) + tuple(self._label_texts(ctx, bounds, theta, extra))
        self.placed = Placed(group, labels, anchors, exit_, theta)
        return self.placed

    # --- helpers ----------------------------------------------------------------------------

    def _reach(self, start: Point, theta: float, length_mm: float) -> tuple[float, float]:
        """Direction and length after ``to``, ``tox`` or ``toy``."""
        if self._to is not None:
            dx, dy = self._to[0] - start[0], self._to[1] - start[1]
            if math.hypot(dx, dy) < 1e-9:
                raise SchematicError("to() names the start point; give a point elsewhere.")
            return math.degrees(math.atan2(-dy, dx)), math.hypot(dx, dy)
        for target, along, axis in ((self._tox, math.cos, 0), (self._toy, math.sin, 1)):
            if target is None:
                continue
            step = along(math.radians(theta)) * (1 if axis == 0 else -1)
            if abs(step) < 1e-9:
                name = "tox" if axis == 0 else "toy"
                raise SchematicError(f"{name}() cannot be reached going {theta:g}°; turn the "
                                     "element first.")  # fmt: skip
            reach = (target - start[axis]) / step
            if abs(reach) < 1e-9:
                raise SchematicError("The element would have no length; it starts at its target.")
            return (theta, reach) if reach > 0 else (theta + 180.0, -reach)
        return theta, length_mm

    def _check(self, name: str, local: dict[str, Point]) -> None:
        if name not in local:
            raise SchematicError(f"{type(self).__name__} has no anchor {name!r}; it has "
                                 f"{', '.join(local)}.")  # fmt: skip

    def _bounds(self, group: Group, texts: Iterable[Text], ctx: Context,
                anchors: dict[str, Point]) -> tuple[float, float, float, float]:  # fmt: skip
        shapes = walk(group.items, group.transform)  # into a symbol's own group too
        boxes = [b for it, tr, _ in shapes if (b := shape_bounds(it, tr, ctx.font_mm))]
        boxes += [b for it in texts if (b := shape_bounds(it, IDENTITY, ctx.font_mm))]
        boxes += [(x, y, x, y) for x, y in anchors.values()]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip

    def _default_loc(self, theta: float) -> str:
        return "top" if _quadrant(theta) in (0, 2) else "right"

    def _label_texts(self, ctx: Context, bounds, theta: float, extra=()) -> list[Text]:
        x0, y0, x1, y1 = bounds
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        size, gap = ctx.font_mm, ctx.gap_mm
        pitch = size * 1.2
        out: list[Text] = []
        used: dict[str, float] = {}  # how far out each place is filled
        layer = self._label_layer()
        for text, loc, ofst in [*self._labels, *extra]:
            loc = loc or self._default_loc(theta)
            lines = text.split("\n")
            block = pitch * (len(lines) - 1) + size
            out_mm = used.get(loc, 0.0) + ofst
            if loc == "top":
                first = y0 - gap - out_mm - block + size / 2
                pos = [(cx, first + i * pitch, "middle") for i in range(len(lines))]
                used[loc] = out_mm + block + gap
            elif loc == "bottom":
                first = y1 + gap + out_mm + size / 2
                pos = [(cx, first + i * pitch, "middle") for i in range(len(lines))]
                used[loc] = out_mm + block + gap
            elif loc in ("left", "right"):
                first = cy - block / 2 + size / 2
                x = x0 - gap - out_mm if loc == "left" else x1 + gap + out_mm
                anchor = "end" if loc == "left" else "start"
                pos = [(x, first + i * pitch, anchor) for i in range(len(lines))]
                width = max(text_width(s, size) for s in lines)
                used[loc] = out_mm + width + gap
            else:  # center
                first = cy - block / 2 + size / 2
                pos = [(cx, first + i * pitch, "middle") for i in range(len(lines))]
            for (x, y, anchor), s in zip(pos, lines, strict=True):
                out.append(Text(_r(x), _r(y), s, size, anchor=anchor, layer=layer, style="label"))
        return out

    def _label_layer(self) -> str:
        return annotation(self.layer_name)


_OPPOSITE = {"top": "bottom", "bottom": "top", "left": "right", "right": "left",
             "center": "center"}  # fmt: skip


def _r(v: float) -> float:
    """Rounded to a micrometer, so turned points come out clean (0.0, not 6e-16)."""
    return round(v, 6) + 0.0


def _half_up(v: float) -> float:
    """Up to the next half millimeter, so fitted boxes have tidy sizes."""
    return math.ceil(v * 2 - 1e-9) / 2


def _round(p: Point) -> Point:
    return _r(p[0]), _r(p[1])


class Element2Term(Element):
    """A two-terminal element: leads from ``start`` to a symbol and on to ``end``.

    Subclasses draw the symbol in ``symbol(ctx)``, centered on (0, 0) along the x axis, and
    give its width in ``symbol_mm``; the leads stretch to fill the element's length. They can
    add anchors of their own in ``symbol_anchors``, relative to the symbol's center.
    """

    kind = "element"
    default_layer = "cabling"
    symbol_mm = 0.0
    drawn = True  # False: an empty stretch (``Gap``)
    arrow = ""  # "", "start", "end" or "both"

    def symbol(self, ctx: Context) -> list:
        """The symbol's shapes, centered on (0, 0), running along the x axis."""
        return []

    def symbol_anchors(self, ctx: Context) -> dict[str, Point]:
        """Anchors of the symbol, relative to its center."""
        return {}

    def symbol_width(self, ctx: Context) -> float:
        """The symbol's width along the line: ``symbol_mm`` unless the look changes it."""
        return self.symbol_mm

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w = min(self.symbol_width(ctx), length_mm)
        a, b = (length_mm - w) / 2, (length_mm + w) / 2
        shapes = []
        if w > 0:
            shapes += [LineShape(0, 0, a, 0, style="wire"), LineShape(b, 0, length_mm, 0,
                                                                     style="wire")]  # fmt: skip
            mid = Transform.translate(length_mm / 2, 0)
            shapes.append(Group(tuple(self.symbol(ctx)), mid))
        elif self.drawn:
            shapes.append(LineShape(0, 0, length_mm, 0, style="wire", arrow=self.arrow))
        anchors = {"start": (0.0, 0.0), "end": (length_mm, 0.0), "center": (length_mm / 2, 0.0)}
        for name, (x, y) in self.symbol_anchors(ctx).items():
            anchors[name] = (length_mm / 2 + x, y)
        return shapes, anchors


class Line(Element2Term):
    """A connection: a straight line from ``start`` to ``end``.

    >>> from ictdesigntools.schematic import Line, Schematic
    >>> d = Schematic()
    >>> d.add(Line().right().length(20)).end
    (20.0, 0.0)
    """

    kind = "line"


class Arrow(Element2Term):
    """A line with an arrowhead at its ``end`` (or at both ends with ``double=True``): a
    feed, a signal or a direction of flow."""

    kind = "arrow"

    def __init__(self, label: str = "", *, double: bool = False, **kw):
        super().__init__(label, **kw)
        self.arrow = "both" if double else "end"


class Gap(Element2Term):
    """An empty stretch: moves the chain on without drawing, and can still carry a label."""

    kind = "gap"
    drawn = False


class Box(Element):
    """A rectangle with text inside: a cabinet, a room, a piece of equipment, or any block.

    Its size fits its text, rounded up to half a millimeter, unless ``w_mm`` and ``h_mm`` say
    otherwise. Anchors: ``center``, the sides ``north``, ``south``, ``east`` and ``west``, and
    the corners ``ne``, ``nw``, ``se`` and ``sw``.

    Parameters
    ----------
    text : str, optional
        The text inside the box; a newline starts another line.
    w_mm, h_mm : float, optional
        The box's width and height; by default, enough for the text with ``pad_mm`` around it.
    pad_mm : float, optional
        Space between the text and the box's sides.
    rx_mm : float, optional
        Radius of rounded corners.
    label, id, layer, **data
        As for ``Element``.
    """

    kind = "box"
    default_layer = "equipment"
    rotates = False
    obstacle = True

    def __init__(self, text: str = "", w_mm: float | None = None, h_mm: float | None = None, *,
                 pad_mm: float = 2.0, rx_mm: float = 0.0, label: str = "", id: str = "",
                 layer: str = "", **data: object):  # fmt: skip
        super().__init__(label, id=id, layer=layer, **data)
        self.text = text or (str(self.ident) if self.ident is not None else "")
        self.w_mm, self.h_mm, self.pad_mm, self.rx_mm = w_mm, h_mm, pad_mm, rx_mm

    def size(self, ctx: Context) -> tuple[float, float]:
        """The box's width and height in millimeters."""
        lines = self.text.split("\n") if self.text else []
        text_w = max((text_width(s, ctx.font_mm) for s in lines), default=0.0)
        text_h = ctx.font_mm * (1.2 * (len(lines) - 1) + 1) if lines else 0.0
        fit_w = max(ctx.unit_mm, _half_up(text_w + 2 * self.pad_mm))
        fit_h = max(ctx.unit_mm * 0.6, _half_up(text_h + 2 * self.pad_mm))
        w = self.w_mm if self.w_mm is not None else fit_w
        h = self.h_mm if self.h_mm is not None else fit_h
        return _r(w), _r(h)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        shapes = [Rect(0, 0, w, h, rx=self.rx_mm, style="box")]
        anchors = {
            "center": (w / 2, h / 2), "north": (w / 2, 0.0), "south": (w / 2, h),
            "east": (w, h / 2), "west": (0.0, h / 2), "nw": (0.0, 0.0), "ne": (w, 0.0),
            "sw": (0.0, h), "se": (w, h),
        }  # fmt: skip
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        if not self.text:
            return []
        lines = self.text.split("\n")
        cx, cy = anchors["center"]
        pitch = ctx.font_mm * 1.2
        first = cy - pitch * (len(lines) - 1) / 2
        layer = self._label_layer()
        return [Text(_r(cx), _r(first + i * pitch), s, ctx.font_mm, layer=layer, style="text")
                for i, s in enumerate(lines)]  # fmt: skip


class Dot(Element):
    """A junction: a filled dot where connections meet, or an open circle (``open=True``) for
    a terminal. It does not move the chain. Anchors: ``center``, ``start`` and ``end``, all
    the same point."""

    kind = "dot"
    default_layer = "cabling"
    rotates = False
    moves = False

    def __init__(self, label: str = "", *, open: bool = False, r_mm: float = 0.6, **kw):
        super().__init__(label, **kw)
        self.open, self.r_mm = open, r_mm

    def legend(self) -> tuple[str, Element] | None:
        return ("Terminal" if self.open else "Junction"), Dot(open=self.open)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        style = "terminal" if self.open else "dot"
        p = (0.0, 0.0)
        return [Circle(0, 0, self.r_mm, style=style)], {
            "center": p,
            "start": p,
            "end": p,
        } | dict.fromkeys(("north", "south", "east", "west"), p)


class Label(Element):
    """Text on its own, at a point: a note, a title over a group, a name on a line. It does
    not move the chain. ``align`` is ``"start"``, ``"middle"`` or ``"end"``; ``style`` names
    its look (``"check"`` for a problem, in red)."""

    kind = "label"
    default_layer = "labels"
    rotates = False
    moves = False

    def __init__(self, text: str, *, align: str = "middle", size_mm: float | None = None,
                 style: str = "label", **kw):  # fmt: skip
        if align not in ("start", "middle", "end"):
            raise SchematicError(f"align must be start, middle or end, not {align!r}.")
        super().__init__("", **kw)
        self.text, self.align, self.size_mm, self.style = text, align, size_mm, style

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        p = (0.0, 0.0)
        return [], {"center": p, "start": p, "end": p} | dict.fromkeys(
            ("north", "south", "east", "west"), p
        )

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        size = self.size_mm or ctx.font_mm
        lines = self.text.split("\n")
        x, y = anchors["center"]
        first = y - size * 1.2 * (len(lines) - 1) / 2
        layer = self._label_layer()
        return [
            Text(_r(x), _r(first + i * size * 1.2), s, size, anchor=self.align, layer=layer,
                 style=self.style)
            for i, s in enumerate(lines)
        ]  # fmt: skip

    def _label_layer(self) -> str:
        return self.layer_name
