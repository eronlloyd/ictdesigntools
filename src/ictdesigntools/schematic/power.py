"""Power symbols for single line diagrams: from the utility and the generator to each
cabinet's PDUs.

The symbols follow the single line conventions of IEEE 315 (ANSI Y32.2), drawn plainly so
they read at 2.5 mm text on a sheet. ``Schematic(symbols="iec")`` draws IEC 60617's forms
where the two differ: a breaker as a switch with a cross, a disconnect as a disconnector, a
switch with a bar. The IEC forms come from public descriptions, not the standard, and need
validation (#161):

* Two-terminal symbols, which turn to face their direction and stretch their leads to the
  element's length: ``Breaker`` (an arc over a gap), ``Fuse``, ``Disconnect`` (an open
  blade), ``Transformer`` (two overlapping windings) and ``Battery``, and ``Feeder``, a
  plain line labeled with its conductors, raceway and length.
* Sources, drawn as circles: ``Utility`` (a sine wave) and ``Generator`` ("G").
* Equipment, drawn as blocks that keep their text upright: ``TransferSwitch``, ``UPS`` (a
  rectifier and an inverter), ``Panelboard`` (a bus with ``tap1`` … ``tapN`` anchors along its
  bottom) and ``RackPDU``. Cabinets are ``schematic.telecom.Cabinet``.
* ``Ground``: the earth symbol, hung below a point.

Power symbols go on the *power* layer. Each takes the ratings a single line shows as keywords
(``Breaker(trip_a=600, frame_a=800, poles=3, aic_ka=65)``): they go into its ``Meta`` and are
drawn as a label in the usual form. ``device`` gives the IEEE C37.2 device function number,
drawn on the other side and listed in a legend; ``device_functions`` names them. Elements
check nothing: whether a breaker suits its load is for the models (``copper.poe``,
``spaces.racks``) to say.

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
import re

from ..draw.shapes import Arc, Circle, Polyline, Rect, Text
from ..draw.shapes import Line as LineShape
from .elements import Box, Context, Element, Element2Term, Point, SchematicError, _half_up, _r

__all__ = [
    # two-terminal symbols
    "Breaker", "Fuse", "Disconnect", "Transformer", "Battery", "Feeder",
    # sources
    "Utility", "Generator",
    # equipment
    "TransferSwitch", "UPS", "Panelboard", "RackPDU",
    # earth
    "Ground",
    # device function numbers
    "device_functions",
]  # fmt: skip


def device_functions(device: str) -> list[tuple[str, str]]:
    """Each function of a device number as drawings write them (``"52"``, ``"50/51G"``,
    ``"52-1"``), with the name IEEE C37.2 gives its number.

    >>> device_functions("50/51G")
    [('50', 'Instantaneous overcurrent relay'), ('51G', 'AC time overcurrent relay')]

    Raises
    ------
    SchematicError
        For a number the library's table doesn't hold (``data/device_numbers.toml``).
    """
    from ..data import rows

    names = {row["number"]: row["name"] for row in rows("device_numbers", "device")}
    out = []
    for part in device.split("/"):
        m = re.fullmatch(r"(\d+)([A-Z]*)(-\d+)?", part.strip())
        if not m or int(m[1]) not in names:
            raise SchematicError(f"No IEEE C37.2 device number {part!r} in the table; it has "
                                 f"{', '.join(str(n) for n in sorted(names))}.")  # fmt: skip
        out.append((part.strip(), names[int(m[1])]))
    return out


def _num(v: object) -> str:
    """A rating as drawn: 600 not 600.0."""
    return f"{v:g}" if isinstance(v, float) else str(v)


def _lines(*lines: str) -> str:
    return "\n".join(s for s in lines if s)


def _join(*parts: str) -> str:
    return ", ".join(p for p in parts if p)


def _w(x1: float, y1: float, x2: float, y2: float, **kw) -> LineShape:
    return LineShape(x1, y1, x2, y2, style="wire", **kw)


def _blade(half: float, *, closed: bool = False) -> list:
    """IEC 60617's make contact in single line form: a blade hinged at ``-half``, open toward
    the fixed contact at ``+half``, which the caller marks with its function symbol."""
    tip = (half, 0.0) if closed else (half - 0.5, -0.45 * 2 * half)
    return [_w(-half, 0, *tip)]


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

    def symbol_width(self, ctx: Context) -> float:
        if ctx.symbols == "iec":
            return 10.0 if self.drawout else 5.0
        return self.symbol_mm

    def symbol(self, ctx: Context) -> list:
        if ctx.symbols == "iec":  # a switch with a cross on its fixed contact
            half = 2.5
            shapes = [*_blade(half), _w(half - 0.6, -0.6, half + 0.6, 0.6),
                      _w(half - 0.6, 0.6, half + 0.6, -0.6)]  # fmt: skip
        else:
            half = 2.0
            shapes = [Arc(0, 0, half, 0, 180, style="wire")]
        if self.drawout:  # chevrons pointing in, at either side
            out = 5.0 if ctx.symbols == "iec" else half + 2.0
            for side in (-1, 1):
                x = side * out
                chevron = Polyline(((x, -1.0), (x - side, 0.0), (x, 1.0)), style="wire")
                shapes += [_w(side * half, 0, x, 0), chevron]
        return shapes

    def rating_text(self) -> str:
        d = self.data
        trip = f"{_num(d['trip_a'])}AT" if "trip_a" in d else ""
        frame = f"{_num(d['frame_a'])}AF" if "frame_a" in d else ""
        poles = f"{_num(d['poles'])}P" if "poles" in d else ""
        aic = f"{_num(d['aic_ka'])} kAIC" if "aic_ka" in d else ""
        return _lines(" ".join(p for p in ("/".join(p for p in (trip, frame) if p), poles) if p),
                      aic)  # fmt: skip


class Fuse(Element2Term):
    """A fuse: a rectangle with the line running through it."""

    kind = "fuse"
    legend_text = "Fuse"
    default_layer = "power"
    symbol_mm = 5.0

    def symbol(self, ctx: Context) -> list:
        return [Rect(-2.5, -1.0, 5.0, 2.0, style="box"), _w(-2.5, 0, 2.5, 0)]

    def rating_text(self) -> str:
        d = self.data
        amps = f"{_num(d['amps_a'])} A" if "amps_a" in d else ""
        return _lines(amps, f"{_num(d['aic_ka'])} kAIC" if "aic_ka" in d else "")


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
        if ctx.symbols == "iec":  # a disconnector: a switch with a bar on its fixed contact
            return [*_blade(2.5, closed=self.closed), _w(2.5, -0.9, 2.5, 0.9)]
        tip = (2.5, 0.0) if self.closed else (2.0, -2.2)
        return [_w(-2.5, 0, *tip), Circle(-2.5, 0, 0.45, style="terminal"),
                Circle(2.5, 0, 0.45, style="terminal")]  # fmt: skip

    def rating_text(self) -> str:
        d = self.data
        amps = f"{_num(d['amps_a'])} A" if "amps_a" in d else ""
        poles = f"{_num(d['poles'])}P" if "poles" in d else ""
        return " ".join(p for p in (amps, poles) if p)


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

    def rating_text(self) -> str:
        d = self.data
        kva = f"{_num(d['kva'])} kVA" if "kva" in d else ""
        volts = "–".join(str(d[k]) for k in ("primary", "secondary") if k in d)
        z = f"Z {_num(d['z_pct'])}%" if "z_pct" in d else ""
        return _lines(kva, f"{volts} V" if volts else "", z)


class Battery(Element2Term):
    """A battery: a long plate (positive, toward ``start``) and a short one."""

    kind = "battery"
    legend_text = "Battery"
    default_layer = "power"
    symbol_mm = 1.4

    def symbol(self, ctx: Context) -> list:
        return [_w(-0.7, -2.5, -0.7, 2.5), _w(0.7, -1.2, 0.7, 1.2, width=0.7)]

    def rating_text(self) -> str:
        d = self.data
        return f"{_num(d['minutes'])} min" if "minutes" in d else ""


class Feeder(Element2Term):
    """A feeder: a plain line on the *power* layer, labeled with its conductors (``conductors``,
    as the drawings write them: ``"4#500 kcmil, 1#1/0 G"``), its raceway (``conduit``) and its
    length (``length_m``).

    >>> f = Feeder(conductors="4#4/0, 1#4 G", conduit='2" C', length_m=45)
    >>> f.rating_text()
    '4#4/0, 1#4 G\n2" C, 45 m'
    """

    kind = "feeder"
    default_layer = "power"

    def rating_text(self) -> str:
        d = self.data
        run = _join(str(d.get("conduit", "")), f"{_num(d['length_m'])} m" if "length_m" in d
                    else "")  # fmt: skip
        return _lines(str(d.get("conductors", "")), run)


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

    def rating_text(self) -> str:
        d = self.data
        return _lines(str(d.get("volts", "")),
                      f"{_num(d['fault_ka'])} kA available" if "fault_ka" in d else "")  # fmt: skip


class Generator(_Round):
    """A generator: a circle with a "G"."""

    kind = "generator"
    legend_text = "Generator"

    def glyph(self, ctx: Context) -> list:
        return [Text(0, 0, "G", self.r_mm * 0.9, style="text")]

    def rating_text(self) -> str:
        d = self.data
        return _join(f"{_num(d['kw'])} kW" if "kw" in d else "", str(d.get("volts", "")))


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

    def rating_text(self) -> str:
        d = self.data
        amps = f"{_num(d['amps_a'])} A" if "amps_a" in d else ""
        poles = f"{_num(d['poles'])}P" if "poles" in d else ""
        return " ".join(p for p in (amps, poles) if p)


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

    def rating_text(self) -> str:
        d = self.data
        size = " / ".join(f"{_num(d[k])} {u}" for k, u in (("kva", "kVA"), ("kw", "kW"))
                          if k in d)  # fmt: skip
        return _join(size, str(d.get("redundancy", "")))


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
        self.text = _lines(text, self.ratings())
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
        shapes.append(_w(1.5, h - 1.5, w - 1.5, h - 1.5, width=1.0))
        for i in range(self.taps):
            anchors[f"tap{i + 1}"] = (_r(w * (i + 0.5) / self.taps), h)
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        return [Text(t.x, _r(t.y - 0.75), t.text, t.size, layer=t.layer, style=t.style)
                for t in super().text_items(ctx, anchors)]  # fmt: skip

    def ratings(self) -> str:
        """Its ratings in words, drawn inside it under its name, clear of its neighbors."""
        d = self.data
        bus = f"{_num(d['bus_a'])} A bus" if "bus_a" in d else ""
        sccr = f"{_num(d['sccr_ka'])} kA SCCR" if "sccr_ka" in d else ""
        return _join(str(d.get("volts", "")), bus, sccr)


class RackPDU(Box):
    """A rack PDU: a box with its name and a row of ``outlets`` (drawn, not counted)."""

    kind = "rack-pdu"
    legend_text = "Rack power distribution unit (PDU)"
    default_layer = "power"

    def __init__(self, text: str = "", *, outlets: int = 6, **kw):
        super().__init__(text, **kw)
        self.text = _lines(text, self.ratings())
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

    def ratings(self) -> str:
        """Its ratings in words, drawn inside it under its name, clear of its neighbors."""
        d = self.data
        return _join(str(d.get("volts", "")), f"{_num(d['amps_a'])} A" if "amps_a" in d else "")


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
