"""Telecom symbols for single line diagrams: rooms, cabinets, panels, switches, carriers,
splice closures, outlets, and links styled by their media.

There is no common standard for telecom single line symbols, so these are the library's own,
kept plain so they read at 2.5 mm text and print in black and white:

* ``Room``: a space drawn as a dashed frame around what it holds, named in its top left
  corner and tinted by its TIA-942 or TIA-569 kind (the kinds and tints of
  ``spaces.floor.SPACE_KINDS``). It goes on the *spaces* layer, under everything else.
* ``Cabinet``: a tall box with its rails drawn inside.
* ``PatchPanel``: a wide box with its name over a row of ports: circles for fiber, squares
  for copper, a long slot for MPO.
* ``Switch``: a box with two opposed arrows, the usual sign of a switch.
* ``Carrier``: a cloud, for a service provider's network.
* ``SpliceClosure``: a capsule, as closures are drawn on outside plant prints.
* ``Outlet``: a triangle, the telecommunications outlet of TIA-606 and BICSI drawings.
* ``Demarc``: the demarcation point, a box with a double outline.
* ``Busbar`` and ``Bond``: the bonding busbars (PBB, SBB, RBB) and conductors (TBB, TBC,
  BBC, RBC) of ANSI/TIA-607, on the *power/bonding* layer; bonds are dashed in green.
  ``BuildingSteel`` (a column in section) and ``BondingGrid`` (a mesh bonding network or
  supplementary bonding grid) are what a room's busbar bonds besides.
* ``Link``: a cable from ``start`` to ``end``, drawn by its NetBox cable type: fiber in its
  TIA-598 jacket color (yellow singlemode, aqua OM3 and OM4 …) with a dark core so it still
  prints, copper as a plain line, coax dashed. ``count`` draws the slash and number for
  several cables in one run.

Rooms, cabinets, patch panels, links and routes take their ANSI/TIA-606 identifier as
``ident`` (a ``Space``, ``Rack``, ``Panel`` or ``Cable`` of ``ictdesigntools.identifiers``, or
its text), and ``Schematic.check_identifiers`` reports what is missing or repeated.

>>> from ictdesigntools.schematic import Schematic
>>> from ictdesigntools.schematic.telecom import Link, PatchPanel, Switch
>>> d = Schematic()
>>> d += (pp := PatchPanel("FP-01", ports=12, media="fiber")).right()
>>> d += Link("smf-os2", count=2).length(20).label("OS2 12f")
>>> d += (sw := Switch("SW-1"))
>>> sw.west == (pp.east[0] + 20, pp.east[1])
True
"""

import math

from ..cabling.splices import jacket
from ..draw.drawing import annotation
from ..draw.shapes import Circle, Polygon, Polyline, Rect, Text
from ..draw.shapes import Line as LineShape
from ..identifiers import Cable, Panel, Rack, Space
from ..spaces.floor import SPACE_KINDS
from .elements import Box, Context, Element, Element2Term, Point, SchematicError, _half_up, _r

__all__ = [
    "Room", "Cabinet", "PatchPanel", "Switch", "Carrier", "SpliceClosure", "Outlet", "Link",
    "Route", "Demarc", "Busbar", "Bond", "BuildingSteel", "BondingGrid", "BUSBARS", "BONDS",
    "MEDIA", "media_name",
    "media_shapes",
]  # fmt: skip

# How a link is drawn, by the NetBox cable types it covers: fiber takes its jacket color.
MEDIA = {
    "fiber": ("smf", "smf-os1", "smf-os2", "mmf", "mmf-om1", "mmf-om2", "mmf-om3", "mmf-om4",
              "mmf-om5"),
    "copper": ("cat3", "cat5", "cat5e", "cat6", "cat6a", "cat7", "cat7a", "cat8"),
    "coax": ("coaxial", "rg-6", "rg-8", "rg-11", "rg-59", "rg-62", "rg-213", "lmr-100",
             "lmr-200", "lmr-400"),
}  # fmt: skip


def media_shapes(points, media: str = "") -> list:
    """The shapes of a cable along ``points`` by its NetBox cable type ``media``: fiber in its
    TIA-598 jacket color around a dark core, coax dashed, copper and anything else plain."""
    pts = tuple((float(x), float(y)) for x, y in points)
    color = jacket(media)
    if color:
        return [Polyline(pts, stroke=color[1], width=1.0, style="jacket"),
                Polyline(pts, width=0.18, style="wire")]  # fmt: skip
    if media in MEDIA["coax"]:
        return [Polyline(pts, dash=True, style="coax")]
    return [Polyline(pts, style="wire")]


def media_name(media: str) -> str:
    """A cable's NetBox type in words, for a legend.

    >>> media_name("smf-os2"), media_name("mmf-om4"), media_name("cat6a"), media_name("rg-6")
    ('Singlemode fiber, OS2', 'Multimode fiber, OM4', 'Category 6A copper', 'Coax, RG-6')
    """
    kind, _, grade = media.partition("-")
    if kind in ("smf", "mmf"):
        name = "Singlemode fiber" if kind == "smf" else "Multimode fiber"
        return f"{name}, {grade.upper()}" if grade else name
    if media in MEDIA["copper"]:
        return f"Category {media[3:].upper()} copper"
    if media in MEDIA["coax"]:
        return "Coax" if media == "coaxial" else f"Coax, {media.upper()}"
    return f"Cable, {media}" if media else "Cable"


def _box_anchors(w: float, h: float) -> dict[str, Point]:
    return {
        "center": (w / 2, h / 2), "north": (w / 2, 0.0), "south": (w / 2, h),
        "east": (w, h / 2), "west": (0.0, h / 2), "nw": (0.0, 0.0), "ne": (w, 0.0),
        "sw": (0.0, h), "se": (w, h),
    }  # fmt: skip


class Room(Box):
    """A room or space: a dashed frame, named in its top left corner, to draw around the
    elements in it. Place it first, at its ``nw`` corner, so it sits under them.

    Parameters
    ----------
    text : str
        Its name ("ER-1", "TR-2").
    w_mm, h_mm : float
        Its size; a room does not fit itself to what it holds.
    kind : str, optional
        A kind from ``spaces.floor.SPACE_KINDS`` ("entrance-room", "mda",
        "telecommunications-room" …): adds the kind's name under the room's and tints the
        room with the kind's color.
    """

    kind = "room"
    ident_type = Space
    default_layer = "spaces"
    moves = False
    obstacle = False  # routes run through rooms

    def __init__(self, text: str, w_mm: float, h_mm: float, *, kind: str = "", **kw):
        if kind and kind not in SPACE_KINDS:
            raise SchematicError(f"No space kind {kind!r}; use one of {', '.join(SPACE_KINDS)}.")
        super().__init__(text, w_mm, h_mm, **kw)
        self.space_kind = kind
        self._caption = True

    def legend(self) -> tuple[str, Element] | None:
        if not self.space_kind:
            return None
        sample = Room("", 10.0, 6.0, kind=self.space_kind)
        sample._caption = False
        return SPACE_KINDS[self.space_kind][1], sample

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        fill = SPACE_KINDS[self.space_kind][2] if self.space_kind else None
        shape = Rect(0, 0, w, h, fill=fill, rx=self.rx_mm, style="room")
        return [shape], _box_anchors(w, h)

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        x, y = anchors["nw"]
        layer = annotation(self.layer_name)
        size = ctx.font_mm
        out = [Text(_r(x + 1.5), _r(y + 1.5 + size / 2), self.text, size, anchor="start",
                    layer=layer, style="text")]  # fmt: skip
        if self.space_kind and self._caption:
            name = SPACE_KINDS[self.space_kind][1]
            out.append(Text(_r(x + 1.5), _r(y + 1.5 + size * 1.6), name, size * 0.8,
                            anchor="start", layer=layer, style="caption"))  # fmt: skip
        return out


class Cabinet(Box):
    """A cabinet or rack: a tall box with its rails drawn inside and its name in the middle."""

    kind = "cabinet"
    ident_type = Rack
    legend_text = "Cabinet or rack"
    default_layer = "equipment"

    def legend(self) -> tuple[str, Element] | None:
        return self.legend_text, Cabinet("", 7.0, 10.0)

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        if self.w_mm is None:
            w = max(w + 2.0, 1.6 * ctx.unit_mm)
        if self.h_mm is None:
            h = max(h, 2.0 * ctx.unit_mm)
        return _r(w), _r(h)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        w, h = self.size(ctx)
        shapes += [LineShape(1.5, 1.0, 1.5, h - 1.0, style="rail"),
                   LineShape(w - 1.5, 1.0, w - 1.5, h - 1.0, style="rail")]  # fmt: skip
        return shapes, anchors


PANEL_MEDIA = ("fiber", "copper", "mpo")


class PatchPanel(Box):
    """A patch panel: its name over a row of ports, up to 24 drawn (a 48-port panel draws 24
    and says 48). ``media`` is ``"fiber"`` (circles), ``"copper"`` (squares) or ``"mpo"``
    (long slots)."""

    kind = "patch-panel"
    ident_type = Panel
    default_layer = "equipment"

    def __init__(self, text: str = "", *, ports: int = 24, media: str = "copper", **kw):
        if media not in PANEL_MEDIA:
            raise SchematicError(f"media is one of {', '.join(PANEL_MEDIA)}, not {media!r}.")
        if ports < 1:
            raise SchematicError("A patch panel needs at least one port.")
        super().__init__(text, **kw)
        self.ports, self.media = ports, media
        self.data.setdefault("ports", ports)
        self.data.setdefault("media", media)

    def legend(self) -> tuple[str, Element] | None:
        name = {"fiber": "fiber", "copper": "copper", "mpo": "MPO"}[self.media]
        return f"Patch panel, {name}", PatchPanel(ports=6, media=self.media)

    def _drawn(self) -> int:
        return min(self.ports, 24)

    def _pitch(self) -> float:
        return 3.0 if self.media == "mpo" else 1.6

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        if self.w_mm is None:
            w = max(w, _half_up(self._drawn() * self._pitch() + 4.0))
        if self.h_mm is None:
            h = _half_up(h + 2.2)
        return _r(w), _r(h)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        w, h = self.size(ctx)
        n, p = self._drawn(), self._pitch()
        x0, y = w / 2 - (n - 1) * p / 2, h - 2.0
        for i in range(n):
            x = _r(x0 + i * p)
            if self.media == "fiber":
                shapes.append(Circle(x, y, 0.5, style="port"))
            elif self.media == "copper":
                shapes.append(Rect(_r(x - 0.5), y - 0.5, 1.0, 1.0, style="port"))
            else:
                shapes.append(Rect(_r(x - 1.1), y - 0.4, 2.2, 0.8, style="port"))
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        texts = super().text_items(ctx, anchors)
        if self.ports > 24 and texts:
            last = texts[-1]
            texts[-1] = Text(last.x, last.y, f"{last.text} ({self.ports})", last.size,
                             layer=last.layer, style=last.style)  # fmt: skip
        return [Text(t.x, _r(t.y - 1.1), t.text, t.size, layer=t.layer, style=t.style)
                for t in texts]  # fmt: skip


class Switch(Box):
    """A network switch: a box with two opposed arrows at its left and its name beside them.
    ``ports`` and ``uplinks``, when given, are carried as data."""

    kind = "switch"
    legend_text = "Network switch"
    default_layer = "equipment"

    def __init__(self, text: str = "", *, ports: int | None = None,
                 uplinks: int | None = None, **kw):  # fmt: skip
        super().__init__(text, **kw)
        for key, value in (("ports", ports), ("uplinks", uplinks)):
            if value is not None:
                self.data.setdefault(key, value)

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        return (_r(w + 8.0) if self.w_mm is None else w), h

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        cy = self.size(ctx)[1] / 2
        shapes += [
            LineShape(2.0, cy - 0.9, 7.0, cy - 0.9, arrow="end", style="wire", width=0.25),
            LineShape(7.0, cy + 0.9, 2.0, cy + 0.9, arrow="end", style="wire", width=0.25),
        ]
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        return [Text(_r(t.x + 4.0), t.y, t.text, t.size, layer=t.layer, style=t.style)
                for t in super().text_items(ctx, anchors)]  # fmt: skip


class Carrier(Box):
    """A carrier or service provider's network: a cloud with the provider's name in it."""

    kind = "carrier"
    legend_text = "Access provider network"
    default_layer = "equipment"

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        return (_r(w * 1.25) if self.w_mm is None else w), (_r(h * 1.5) if self.h_mm is None
                                                             else h)  # fmt: skip

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        a, b = w / 2, h / 2
        pts = []
        steps = 96
        for i in range(steps):
            t = 2 * math.pi * i / steps
            bump = 1 - 0.1 * (1 - abs(math.sin(4 * t)))  # eight scallops
            pts.append((_r(a + a * bump * math.cos(t)), _r(b + b * bump * math.sin(t))))
        return [Polygon(tuple(pts), style="box")], _box_anchors(w, h)


class SpliceClosure(Box):
    """A splice closure: a capsule with its name in it."""

    kind = "splice-closure"
    legend_text = "Splice closure"
    default_layer = "equipment"

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        w = max(w, h * 2)
        return [Rect(0, 0, w, h, rx=h / 2, style="box")], _box_anchors(w, h)

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        return (max(w + h / 2, h * 2) if self.w_mm is None else w), h


class Outlet(Box):
    """A telecommunications outlet: a triangle, point down, with its identifier beside it as
    a label. Its anchors are its sides' and corners'; ``north`` is the middle of its top."""

    kind = "outlet"
    legend_text = "Telecommunications outlet"
    default_layer = "equipment"

    def __init__(self, label: str = "", *, size_mm: float = 4.0, **kw):
        super().__init__("", w_mm=size_mm, h_mm=size_mm * 0.866, label=label, **kw)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        tri = Polygon(((0.0, 0.0), (w, 0.0), (_r(w / 2), h)), style="box")
        anchors = _box_anchors(w, h)
        anchors["east"], anchors["west"] = (_r(w * 0.75), h / 2), (_r(w * 0.25), h / 2)
        return [tri], anchors


class Demarc(Box):
    """The demarcation point, where an access provider's network ends and the owner's begins:
    a box with a double outline, named ``DEMARC`` unless it is given a name."""

    kind = "demarc"
    legend_text = "Demarcation point"
    default_layer = "equipment"

    def __init__(self, text: str = "DEMARC", **kw):
        super().__init__(text, **kw)

    def legend(self) -> tuple[str, Element] | None:
        return self.legend_text, Demarc("D")

    def size(self, ctx: Context) -> tuple[float, float]:
        w, h = super().size(ctx)
        return _r(w + (1.6 if self.w_mm is None else 0.0)), _r(h + (1.6 if self.h_mm is None
                                                                   else 0.0))  # fmt: skip

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        shapes, anchors = super().local(ctx, length_mm)
        w, h = self.size(ctx)
        return [*shapes, Rect(0.8, 0.8, w - 1.6, h - 1.6, style="box")], anchors


BUSBARS = {
    "PBB": "Primary bonding busbar (PBB)",
    "SBB": "Secondary bonding busbar (SBB)",
    "RBB": "Rack bonding busbar (RBB)",
}
BONDS = {
    "TBB": "Telecommunications bonding backbone (TBB)",
    "TBC": "Telecommunications bonding conductor (TBC)",
    "BBC": "Backbone bonding conductor (BBC)",
    "RBC": "Rack bonding conductor (RBC)",
    "": "Bonding conductor",
}


class Busbar(Box):
    """A bonding busbar of ANSI/TIA-607: a long bar with a row of holes, its name above it as
    a label. ``role`` is ``"PBB"`` (the primary bonding busbar, once the TMGB), ``"SBB"`` (a
    secondary bonding busbar, once a TGB) or ``"RBB"`` (a rack's). Its ``tap1`` … ``tapN``
    anchors along the bottom take bonding conductors."""

    kind = "busbar"
    default_layer = "power/bonding"

    def __init__(self, label: str = "", *, role: str = "SBB", taps: int = 3, w_mm: float = 24.0,
                 **kw):  # fmt: skip
        if role not in BUSBARS:
            raise SchematicError(f"role is one of {', '.join(BUSBARS)}, not {role!r}.")
        if taps < 1:
            raise SchematicError("A busbar needs at least one tap.")
        super().__init__("", w_mm=w_mm, h_mm=3.0, label=label or role, **kw)
        self.role, self.taps = role, taps
        self.data.setdefault("role", role)

    def legend(self) -> tuple[str, Element] | None:
        return BUSBARS[self.role], Busbar(role=self.role, w_mm=12.0, taps=1)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        holes = max(2, int(w // 3))
        shapes = [Rect(0, 0, w, h, style="busbar")]
        shapes += [Circle(_r(w * (i + 0.5) / holes), h / 2, 0.5, style="port")
                   for i in range(holes)]  # fmt: skip
        anchors = _box_anchors(w, h)
        for i in range(self.taps):
            anchors[f"tap{i + 1}"] = (_r(w * (i + 0.5) / self.taps), h)
        return shapes, anchors


class Bond(Element2Term):
    """A bonding conductor of ANSI/TIA-607, dashed in green: ``conductor`` is ``"TBB"`` (the
    backbone between busbars), ``"TBC"`` (from the PBB to the service equipment ground),
    ``"BBC"`` (between TBBs on one floor), ``"RBC"`` (a rack to its room's busbar) or
    empty, and ``size`` the conductor as drawings
    write it (``"#3/0 AWG"``). Both are drawn as its rating unless ``rated=False``, for a
    run whose rating is written once elsewhere."""

    kind = "bond"
    default_layer = "power/bonding"

    def __init__(self, conductor: str = "TBB", *, size: str = "", rated: bool = True, **kw):
        if conductor not in BONDS:
            raise SchematicError(f"conductor is one of {', '.join(c for c in BONDS if c)} or "
                                 f"empty, not {conductor!r}.")  # fmt: skip
        super().__init__(**kw)
        self.conductor, self.size, self.rated = conductor, size, rated
        if conductor:
            self.data.setdefault("conductor", conductor)
        if size:
            self.data.setdefault("size", size)

    def legend(self) -> tuple[str, Element] | None:
        return BONDS[self.conductor], Bond(self.conductor)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        L = length_mm
        anchors = {"start": (0.0, 0.0), "end": (L, 0.0), "center": (L / 2, 0.0)}
        return [Polyline(((0.0, 0.0), (L, 0.0)), style="bond")], anchors

    def rating_text(self) -> str:
        return " ".join(p for p in (self.conductor, self.size) if p) if self.rated else ""


class BuildingSteel(Element):
    """Building steel to bond to: a column in section, an I. It does not move the chain;
    its ``north``, ``south``, ``east`` and ``west`` anchors take bonds."""

    kind = "steel"
    legend_text = "Building steel"
    default_layer = "power/bonding"
    rotates = False
    moves = False

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h, t = 4.0, 5.0, 0.8
        shapes = [Rect(-w / 2, -h / 2, w, t, style="steel"),
                  Rect(-t / 2, -h / 2 + t, t, h - 2 * t, style="steel"),
                  Rect(-w / 2, h / 2 - t, w, t, style="steel")]  # fmt: skip
        anchors = {"start": (0.0, 0.0), "center": (0.0, 0.0), "north": (0.0, -h / 2),
                   "south": (0.0, h / 2), "east": (w / 2, 0.0), "west": (-w / 2, 0.0)}  # fmt: skip
        return shapes, anchors


class BondingGrid(Box):
    """A mesh bonding network or supplementary bonding grid (SBG) under a room or data hall:
    a box crossed by a grid of bonding conductors, named in it."""

    kind = "grid"
    legend_text = "Mesh bonding network or SBG"
    default_layer = "power/bonding"

    def __init__(self, text: str = "SBG", w_mm: float = 14.0, h_mm: float = 7.0, **kw):
        super().__init__(text, w_mm, h_mm, **kw)

    def legend(self) -> tuple[str, Element] | None:
        return self.legend_text, BondingGrid("", 10.0, 5.0)

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        w, h = self.size(ctx)
        shapes: list = [Rect(0, 0, w, h, style="box")]
        cols, rows = max(2, int(w // 3)), max(2, int(h // 3))
        shapes += [LineShape(_r(w * i / cols), 0, _r(w * i / cols), h, style="grid")
                   for i in range(1, cols)]  # fmt: skip
        shapes += [LineShape(0, _r(h * j / rows), w, _r(h * j / rows), style="grid")
                   for j in range(1, rows)]  # fmt: skip
        return shapes, _box_anchors(w, h)


class Link(Element2Term):
    """A cable or cord, drawn by its media: ``media`` is a NetBox cable type (``smf-os2``,
    ``mmf-om4``, ``cat6a``, ``rg-6`` …). Fiber is drawn in its TIA-598 jacket color around a
    dark core; copper is a plain line; coax is dashed; an unknown type is a plain line.
    ``count`` greater than one adds the slash and number used for several cables in one run.
    The media and count go into the link's ``Meta``."""

    kind = "link"
    ident_type = Cable
    default_layer = "cabling"

    def __init__(self, media: str = "", *, count: int = 1, label: str = "", **kw):
        if count < 1:
            raise SchematicError("count is the number of cables, at least 1.")
        super().__init__(label, **kw)
        self.media, self.count = media, count
        if media:
            self.data.setdefault("media", media)
        if count > 1:
            self.data.setdefault("count", count)

    def legend(self) -> tuple[str, Element] | None:
        return (media_name(self.media), Link(self.media)) if self.media else None

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        L = length_mm
        shapes = media_shapes(((0.0, 0.0), (L, 0.0)), self.media)
        if self.count > 1:
            m = L / 2
            shapes.append(Polyline(((m - 0.9, 1.4), (m + 0.9, -1.4)), style="wire"))
        anchors = {"start": (0.0, 0.0), "end": (L, 0.0), "center": (L / 2, 0.0)}
        return shapes, anchors

    def text_items(self, ctx: Context, anchors: dict[str, Point]) -> list[Text]:
        if self.count <= 1:
            return []
        x, y = anchors["center"]
        return [Text(_r(x + 1.4), _r(y + 2.2), str(self.count), ctx.font_mm * 0.8,
                     anchor="start", layer=self._label_layer(), style="label")]  # fmt: skip


class Route(Element):
    """A connection along ``points`` in drawing coordinates, as ``Schematic.route`` finds
    them: runs across and up or down around the blocks in the way, drawn by ``media`` as a
    ``Link`` is. Its anchors are ``start``, ``end`` and ``center``, the middle of its longest
    run, where its labels go."""

    kind = "route"
    ident_type = Cable
    default_layer = "cabling"
    rotates = False
    ends = ("start", "end")

    def __init__(self, points, media: str = "", *, label: str = "", **kw):
        pts = [(float(x), float(y)) for x, y in points]
        if len(pts) < 2:
            raise SchematicError("A route needs at least two points.")
        super().__init__(label, **kw)
        self.points, self.media = pts, media
        if media:
            self.data.setdefault("media", media)
        self._run = max(range(len(pts) - 1), key=lambda i: math.dist(pts[i], pts[i + 1]))
        self.at(pts[0])

    def legend(self) -> tuple[str, Element] | None:
        return (media_name(self.media), Link(self.media)) if self.media else None

    def local(self, ctx: Context, length_mm: float) -> tuple[list, dict[str, Point]]:
        x0, y0 = self.points[0]
        rel = [(_r(x - x0), _r(y - y0)) for x, y in self.points]
        (ax, ay), (bx, by) = rel[self._run], rel[self._run + 1]
        anchors = {"start": rel[0], "end": rel[-1], "center": ((ax + bx) / 2, (ay + by) / 2)}
        return media_shapes(rel, self.media), anchors

    def _bounds(self, group, texts, ctx: Context, anchors: dict[str, Point]):
        (ax, ay), (bx, by) = self.points[self._run], self.points[self._run + 1]
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)

    def _default_loc(self, theta: float) -> str:
        (ax, ay), (bx, by) = self.points[self._run], self.points[self._run + 1]
        return "top" if abs(bx - ax) >= abs(by - ay) else "right"
