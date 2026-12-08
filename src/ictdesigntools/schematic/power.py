"""Power symbols for single line diagrams: from the utility and the generator to each
cabinet's PDUs.

The symbols follow the single line conventions of IEEE 315 (ANSI Y32.2), drawn plainly so
they read at 2.5 mm text on a sheet:

* Two-terminal symbols, which turn to face their direction and stretch their leads to the
  element's length: ``Breaker`` (an arc over a gap), ``Fuse``, ``Disconnect`` (an open
  blade), ``Transformer`` (two overlapping windings) and ``Battery``.
* Sources, drawn as circles: ``Utility`` (a sine wave) and ``Generator`` ("G").
* Equipment, drawn as blocks that keep their text upright: ``TransferSwitch``, ``UPS`` (a
  rectifier and an inverter), ``Panelboard`` (a bus with ``tap1`` … ``tapN`` anchors along its
  bottom) and ``RackPDU``. Cabinets are ``schematic.telecom.Cabinet``.
* ``Ground``: the earth symbol, hung below a point.

Power symbols go on the *power* layer. Like every element they carry
ratings as data for labels and ``Meta``, and check nothing: whether a breaker suits its load
is for the models (``copper.poe``, ``spaces.racks``) to say.

>>> from ictdesigntools.schematic import Schematic
>>> from ictdesigntools.schematic.power import Breaker, Panelboard, RackPDU
>>> d = Schematic()
>>> d += (pp := Panelboard("PP-2A", taps=2)).down()
>>> d += Breaker().at(pp.tap2).down().label("30 A")
>>> d += (pdu := RackPDU("PDU-A02-A"))
>>> pdu.north == (pp.tap2[0], pp.tap2[1] + 10)
True
"""

import math

from ..draw.shapes import Arc, Circle, Polyline, Rect, Text
from ..draw.shapes import Line as LineShape
from .elements import Box, Context, Element, Element2Term, Point, SchematicError, _half_up, _r

__all__ = [
    # two-terminal symbols
    "Breaker", "Fuse", "Disconnect", "Transformer", "Battery",
    # sources
    "Utility", "Generator",
    # equipment
    "TransferSwitch", "UPS", "Panelboard", "RackPDU",
    # earth
    "Ground",
]  # fmt: skip


def _w(x1: float, y1: float, x2: float, y2: float, **kw) -> LineShape:
    return LineShape(x1, y1, x2, y2, style="wire", **kw)


# --- two-terminal symbols ---------------------------------------------------------------------


class Breaker(Element2Term):
    """A circuit breaker: an arc bridging a gap in the line (IEEE 315's low-voltage breaker
    in single line form). ``drawout=True`` adds the chevrons of a draw-out breaker."""

    kind = "breaker"
    legend_text = "Circuit breaker"
    default_layer = "power"
    symbol_mm = 4.0

    def __init__(self, label: str = "", *, drawout: bool = False, **kw):
        super().__init__(label, **kw)
        self.drawout = drawout
        if drawout:
            self.symbol_mm = 8.0

    def legend(self) -> tuple[str, Element] | None:
        text = "Circuit breaker, draw-out" if self.drawout else self.legend_text
        return text, Breaker(drawout=self.drawout)

    def symbol(self, ctx: Context) -> list:
        shapes: list = [Arc(0, 0, 2.0, 0, 180, style="wire")]
        if self.drawout:  # chevrons pointing in, at either side
            shapes += [_w(-2.0, 0, -4.0, 0)]
            shapes += [Polyline(((-4.0, -1.0), (-3.0, 0.0), (-4.0, 1.0)), style="wire"),
                       Polyline(((4.0, -1.0), (3.0, 0.0), (4.0, 1.0)), style="wire"),
                       _w(2.0, 0, 4.0, 0)]  # fmt: skip
        return shapes


class Fuse(Element2Term):
    """A fuse: a rectangle with the line running through it."""

    kind = "fuse"
    legend_text = "Fuse"
    default_layer = "power"
    symbol_mm = 5.0

    def symbol(self, ctx: Context) -> list:
        return [Rect(-2.5, -1.0, 5.0, 2.0, style="box"), _w(-2.5, 0, 2.5, 0)]


class Disconnect(Element2Term):
    """A disconnect switch: an open blade from one contact toward the other. ``closed=True``
    draws it closed."""

    kind = "disconnect"
    legend_text = "Disconnect switch"
    default_layer = "power"
    symbol_mm = 5.0

    def __init__(self, label: str = "", *, closed: bool = False, **kw):
        super().__init__(label, **kw)
        self.closed = closed

    def symbol(self, ctx: Context) -> list:
        tip = (2.5, 0.0) if self.closed else (2.0, -2.2)
        return [_w(-2.5, 0, *tip), Circle(-2.5, 0, 0.45, style="terminal"),
                Circle(2.5, 0, 0.45, style="terminal")]  # fmt: skip


class Transformer(Element2Term):
    """A transformer: two overlapping circles, one per winding. Anchors ``primary`` and
    ``secondary`` are the windings' centers."""

    kind = "transformer"
    legend_text = "Transformer"
    default_layer = "power"
    r_mm = 2.5
    symbol_mm = 2 * r_mm + 2 * 0.7 * r_mm

    def symbol(self, ctx: Context) -> list:
        c = 0.7 * self.r_mm
        return [Circle(-c, 0, self.r_mm, style="winding"), Circle(c, 0, self.r_mm,
                                                                    style="winding")]  # fmt: skip

    def symbol_anchors(self, ctx: Context) -> dict[str, Point]:
        c = 0.7 * self.r_mm
        return {"primary": (-c, 0.0), "secondary": (c, 0.0)}


class Battery(Element2Term):
    """A battery: a long plate (positive, toward ``start``) and a short one."""

    kind = "battery"
    legend_text = "Battery"
    default_layer = "power"
    symbol_mm = 1.4

    def symbol(self, ctx: Context) -> list:
        return [_w(-0.7, -2.5, -0.7, 2.5), _w(0.7, -1.2, 0.7, 1.2, width=0.7)]


# --- sources --------------------------------------------------------------------------------------


class _Round(Element):
    """A source drawn as a circle, upright, with anchors on its four sides."""

    kind = "source"
    default_layer = "power"
    rotates = False
    obstacle = True

    def __init__(self, label: str = "", *, r_mm: float = 4.5, **kw):
        super().__init__(label, **kw)
        self.r_mm = r_mm

    def glyph(self, ctx: Context) -> list:
        return []

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        r = self.r_mm
        anchors = {"center": (0.0, 0.0), "north": (0.0, -r), "south": (0.0, r),
                   "east": (r, 0.0), "west": (-r, 0.0)}  # fmt: skip
        return [Circle(0, 0, r, style="box"), *self.glyph(ctx)], anchors


class Utility(_Round):
    """The utility service: a circle with a sine wave, for an AC source."""

    kind = "utility"
    legend_text = "Utility source"

    def glyph(self, ctx: Context) -> list:
        a, h = self.r_mm * 0.6, self.r_mm * 0.3
        pts = tuple((_r(-a + 2 * a * i / 24), _r(-h * math.sin(2 * math.pi * i / 24)))
                    for i in range(25))  # fmt: skip
        return [Polyline(pts, style="wire")]


class Generator(_Round):
    """A generator: a circle with a "G"."""

    kind = "generator"
    legend_text = "Generator"

    def glyph(self, ctx: Context) -> list:
        return [Text(0, 0, "G", self.r_mm * 0.9, style="text")]


# --- equipment ------------------------------------------------------------------------------------


class TransferSwitch(Box):
    """A transfer switch: a box with ``normal`` and ``alternate`` source anchors and a ``load``
    anchor. ``normal`` is its top, ``alternate`` its left side, ``load`` its bottom; give
    ``alternate="east"`` to take the alternate source on the right."""

    kind = "transfer-switch"
    legend_text = "Transfer switch"
    default_layer = "power"

    def __init__(self, text: str = "ATS", *, alternate: str = "west", **kw):
        if alternate not in ("west", "east"):
            raise SchematicError(f"alternate is west or east, not {alternate!r}.")
        super().__init__(text, **kw)
        self.alternate_side = alternate

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        anchors |= {"normal": anchors["north"], "alternate": anchors[self.alternate_side],
                    "load": anchors["south"]}  # fmt: skip
        return shapes, anchors


class UPS(Box):
    """An uninterruptible power supply: a rectifier and an inverter, each a square with a
    diagonal, AC (~) and DC (=) on either side of it. Its name goes beside it, as a label;
    ``battery=True`` draws the battery hung from the DC link, with an anchor ``battery``:
    for a UPS placed across the page, as the link is where a chain going down leaves it."""

    kind = "ups"
    legend_text = "Uninterruptible power supply (UPS)"
    default_layer = "power"

    def __init__(self, label: str = "", *, battery: bool = False, **kw):
        super().__init__("", label=label, **kw)
        self.with_battery = battery

    def size(self, ctx: Context) -> tuple[float, float]:
        s = self.h_mm or ctx.unit_mm
        return _r(self.w_mm or 2 * s), _r(s)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        s = w / 2
        g = ctx.font_mm * 1.1
        shapes: list = []
        for x0, top, bottom in ((0.0, "~", "="), (s, "=", "~")):
            shapes += [Rect(x0, 0, s, h, style="box"), _w(x0, h, x0 + s, 0)]
            shapes += [Text(_r(x0 + s * 0.28), _r(h * 0.3), top, g, style="text"),
                       Text(_r(x0 + s * 0.72), _r(h * 0.72), bottom, g, style="text")]  # fmt: skip
        anchors = {
            "center": (w / 2, h / 2), "north": (w / 2, 0.0), "south": (w / 2, h),
            "east": (w, h / 2), "west": (0.0, h / 2), "nw": (0.0, 0.0), "ne": (w, 0.0),
            "sw": (0.0, h), "se": (w, h), "input": (0.0, h / 2), "output": (w, h / 2),
        }  # fmt: skip
        if self.with_battery:
            y = h + 4.0
            shapes += [_w(s, h, s, y), _w(s - 2.5, y, s + 2.5, y),
                       _w(s - 1.2, y + 1.4, s + 1.2, y + 1.4, width=0.7)]  # fmt: skip
            anchors["battery"] = (s, y + 1.4)
        return shapes, anchors


class Panelboard(Box):
    """A panelboard or switchboard: its name over a bus bar, with ``taps`` anchors along the
    bottom (``tap1`` … ``tapN``, left to right) for its branch circuits. By default it is wide
    enough for a tap every two units."""

    kind = "panelboard"
    legend_text = "Panelboard or switchboard"
    default_layer = "power"

    def __init__(self, text: str = "", taps: int = 1, **kw):
        if taps < 1:
            raise SchematicError("A panelboard needs at least one tap.")
        super().__init__(text, **kw)
        self.taps = taps

    def legend(self) -> tuple[str, Element] | None:
        return self.legend_text, Panelboard(w_mm=14.0)

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        if self.w_mm is None:
            w = max(w, 2 * ctx.unit_mm * self.taps)
        if self.h_mm is None:
            h = _half_up(h + 1.5)
        return _r(w), _r(h)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        w, h = self.size(ctx)
        shapes.append(_w(1.5, h - 1.5, w - 1.5, h - 1.5, width=0.9))
        for i in range(self.taps):
            anchors[f"tap{i + 1}"] = (_r(w * (i + 0.5) / self.taps), h)
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        return [Text(t.x, _r(t.y - 0.75), t.text, t.size, layer=t.layer, style=t.style)
                for t in super().text_items(ctx, anchors)]  # fmt: skip


class RackPDU(Box):
    """A rack PDU: a box with its name and a row of ``outlets`` (drawn, not counted)."""

    kind = "rack-pdu"
    legend_text = "Rack power distribution unit (PDU)"
    default_layer = "power"

    def __init__(self, text: str = "", *, outlets: int = 6, **kw):
        super().__init__(text, **kw)
        self.outlets = outlets

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        n = self.outlets
        w = max(w, _half_up(n * 2.0 + 2.0)) if self.w_mm is None else w
        return w, (h if self.h_mm is not None else _half_up(h + 2.0))

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        w, h = self.size(ctx)
        n = self.outlets
        x0 = w / 2 - (n * 2.0 - 1.0) / 2
        shapes += [Rect(_r(x0 + 2.0 * i), h - 2.2, 1.0, 1.0, style="outlet") for i in range(n)]
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        return [Text(t.x, _r(t.y - 1.0), t.text, t.size, layer=t.layer, style=t.style)
                for t in super().text_items(ctx, anchors)]  # fmt: skip


# --- earth ----------------------------------------------------------------------------------------


class Ground(Element):
    """The earth symbol: a short lead down from a point and three bars, always hung below
    it whatever the chain's direction. It does not move the chain."""

    kind = "ground"
    legend_text = "Ground"
    default_layer = "power"
    rotates = False
    moves = False

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        lead = 2.5
        bars = [_w(-2.5 + i, lead + 0.9 * i, 2.5 - i, lead + 0.9 * i) for i in range(3)]
        p = (0.0, 0.0)
        anchors = {"start": p, "center": p} | dict.fromkeys(("north", "south", "east", "west"), p)
        return [_w(0, 0, 0, lead), *bars], anchors
