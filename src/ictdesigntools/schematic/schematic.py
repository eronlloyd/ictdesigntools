"""The ``Schematic``: elements added one after another, each placed where the last one ended.

A schematic keeps a current point and direction. Each element added starts at the point and
goes in the direction unless told otherwise (``at``, ``right``, ``down`` …), and moves the
point on to where it ends; ``push`` and ``pop`` branch from a point and come back. The result
is a ``draw.Drawing``, written as SVG, PDF or DXF by the drawing engine, with its shapes on the
engine's standard layers.

>>> from ictdesigntools.schematic import Box, Line, Schematic
>>> with Schematic(title="Feed") as d:
...     d += Box("UPS-A").down()
...     d += Line().down()
...     d += (pdu := Box("PDU-A01"))
>>> pdu.north
(0.0, 16.5)
>>> d.drawing().title
'Feed'
"""

from pathlib import Path
from typing import TypeVar

from ..draw.drawing import INK, MUTED, PAPER, SEP, STANDARD_LAYERS, Drawing, Layer, standard_layers
from ..draw.shapes import Style
from ..draw.svg import svg_file, to_svg
from .elements import Context, Element, Point, SchematicError

E = TypeVar("E", bound=Element)

# The ISO 128-20 series of line widths, in mm: each about √2 times the last, so a drawing
# enlarged or reduced a paper size keeps its widths in the series.
LINE_WIDTHS_MM = (0.13, 0.18, 0.25, 0.35, 0.5, 0.7, 1.0, 1.4, 2.0)

# The symbol looks a schematic can draw in: IEEE 315 (the default, as US single lines draw
# them) and IEC 60617. They differ only where the two standards do; see ``Schematic``.
SYMBOL_LOOKS = ("ieee", "iec")

# The schematic's layers by US National CAD Standard (AIA CAD Layer Guidelines) names:
# discipline, major group, then minor groups. EQPM, GRND and DIAG are the guidelines' own;
# AREA, CABL under DIAG and CHCK are minor groups of the library's, as the format allows.
NCS_LAYERS = {
    "spaces": "T-DIAG-AREA",
    "equipment": "T-DIAG-EQPM",
    "cabling": "T-DIAG-CABL",
    "power": "E-DIAG",
    "power/bonding": "T-DIAG-GRND",
    "labels": "G-ANNO-TEXT",
    "notes": "G-ANNO-NOTE",
    "checks": "G-ANNO-CHCK",
}


def ncs_layer(name: str) -> str | None:
    """A schematic layer's US National CAD Standard name: ``NCS_LAYERS``, with a layer's
    labels on its ``IDEN`` (identification) minor group. ``None`` for a layer it doesn't know.

    >>> ncs_layer("power"), ncs_layer("equipment/labels"), ncs_layer("hvac")
    ('E-DIAG', 'T-DIAG-EQPM-IDEN', None)
    """
    if name in NCS_LAYERS:
        return NCS_LAYERS[name]
    parent, _, last = name.rpartition(SEP)
    if last == "labels" and (base := ncs_layer(parent)):
        return f"{base}-IDEN"
    return None


STYLES: dict[str, Style] = {
    "wire": Style(stroke=INK),
    "box": Style(fill=PAPER, stroke=INK),
    "dot": Style(fill=INK, stroke=INK),
    "terminal": Style(fill=PAPER, stroke=INK),
    "text": Style(color=INK),
    "label": Style(color=INK),
    "rail": Style(stroke=MUTED, width=0.18),
    "room": Style(stroke=MUTED, dash=True),
    "caption": Style(color=MUTED),
    "port": Style(fill=PAPER, stroke=INK, width=0.18),
    "jacket": Style(stroke=MUTED, width=1.0),
    "coax": Style(stroke=INK, dash=True),
    "winding": Style(stroke=INK),
    "outlet": Style(fill=PAPER, stroke=INK, width=0.18),
    "check": Style(color="#c92a2a"),
    "main": Style(stroke=INK, width=0.7),
    "busbar": Style(fill="#d9d4c7", stroke=INK),
    "bond": Style(stroke="#2b8a3e", dash=True),
    "steel": Style(fill=INK, stroke=INK),
    "grid": Style(stroke="#2b8a3e", width=0.18),
}


class Schematic:
    """A single line diagram or schematic, built by adding elements in order.

    Parameters
    ----------
    title : str, optional
        The drawing's title.
    unit_mm : float, optional
        The length of a two-terminal element that is not given one, and the smallest size of
        a box. 10 mm by default.
    font_mm : float, optional
        Text height, 2.5 mm by default (a common minimum on construction documents).
    margin_mm : float, optional
        Space around the content when the drawing is framed.
    stroke_mm : float, optional
        Line width, 0.35 mm by default; ``main()`` draws an element's lines at ``main_mm``,
        0.7 mm. Both are widths of the ISO 128 series (``LINE_WIDTHS_MM``), wide twice narrow
        as it pairs them.
    styles : dict of str to Style, optional
        Looks for the named styles over the defaults: ``wire``, ``box``, ``dot``,
        ``terminal``, ``text`` and ``label``, and for the telecom symbols ``rail``, ``room``,
        ``caption``, ``port``, ``jacket`` and ``coax``, and for the power symbols
        ``winding`` and ``outlet``, and ``check`` for problems the models found.
    layers : dict of str to Layer, optional
        Layer settings over the standard ones (see ``draw.standard_layers``).
    symbols : {"ieee", "iec"}, optional
        The symbol look (``SYMBOL_LOOKS``). ``"ieee"``, the default, draws IEEE 315's
        single line symbols; ``"iec"`` draws IEC 60617's where they differ: a circuit
        breaker as a switch with a cross on its fixed contact, and a disconnect as a
        disconnector, a switch with a bar on its fixed contact. The IEC forms are drawn from
        public descriptions of IEC 60617, not the standard itself, and need validation
        (#161).

    Examples
    --------
    >>> from ictdesigntools.schematic import Dot, Line, Schematic
    >>> d = Schematic()
    >>> d += Line().right()
    >>> d.push()
    >>> d += Line().up()
    >>> d.pop()
    >>> d += Dot()
    >>> d.here
    (10.0, 0.0)
    """

    def __init__(self, title: str = "", *, unit_mm: float = 10.0, font_mm: float = 2.5,
                 margin_mm: float = 5.0, stroke_mm: float = 0.35, main_mm: float = 0.7,
                 styles: dict[str, Style] | None = None,
                 layers: dict[str, Layer] | None = None, symbols: str = "ieee"):  # fmt: skip
        if unit_mm <= 0 or font_mm <= 0:
            raise SchematicError("unit_mm and font_mm must be positive.")
        if symbols not in SYMBOL_LOOKS:
            raise SchematicError(f"No symbol look {symbols!r}; use one of "
                                 f"{', '.join(SYMBOL_LOOKS)}.")  # fmt: skip
        for name, width in (("stroke_mm", stroke_mm), ("main_mm", main_mm)):
            if not any(abs(width - w) < 1e-9 for w in LINE_WIDTHS_MM):
                series = ", ".join(f"{w:g}" for w in LINE_WIDTHS_MM)
                raise SchematicError(f"{name} {width:g} is not an ISO 128 line width; use one "
                                     f"of {series}.")  # fmt: skip
        self.title = title
        self.ctx = Context(unit_mm, font_mm, gap_mm=font_mm * 0.6, symbols=symbols)
        self.margin_mm = margin_mm
        self.stroke_mm = stroke_mm
        self.styles = {
            name: s.over(STYLES.get(name, Style())) for name, s in (styles or {}).items()
        }
        self.styles = STYLES | {"main": Style(stroke=INK, width=main_mm)} | self.styles
        self.layers = dict(layers or {})
        self.elements: list[Element] = []
        self.here: Point = (0.0, 0.0)
        self.theta = 0.0
        self._stack: list[tuple[Point, float]] = []

    def __enter__(self) -> Schematic:
        return self

    def __exit__(self, *exc) -> None:
        return None

    def __iadd__(self, element: Element) -> Schematic:
        self.add(element)
        return self

    def add(self, element: E) -> E:
        """Place ``element`` and return it, so its anchors can be read.

        Raises
        ------
        SchematicError
            When the element is already placed, names an anchor it does not have, or cannot
            reach the point it is sent to.
        """
        if element.id and any(e.id == element.id for e in self.elements):
            raise SchematicError(f"Two elements have the id {element.id!r}; ids are unique.")
        placed = element.place(self.ctx, self.here, self.theta)
        self.elements.append(element)
        if element.moves:
            self.here = placed.exit
            self.theta = placed.theta % 360.0
        return element

    def route(self, start: Point, end: Point, media: str = "", *, label: str = "",
              margin_mm: float = 3.0, main: bool = False, **kw) -> Element:  # fmt: skip
        """Connect ``start`` to ``end`` (anchors) with runs across and up or down that keep
        ``margin_mm`` clear of the blocks already placed (boxes and symbols; not rooms), and
        return the connection, a ``telecom.Route`` drawn by ``media`` as a ``Link`` is. The
        chain goes on from ``end``. ``main=True`` draws it heavy, as ``Element.main`` does;
        ``**kw`` (``id``, ``layer``, data) go to the route.

        Raises
        ------
        SchematicError
            When an end is inside a block, or no route gets through.
        """
        from ..draw.drawing import shape_bounds, walk
        from ..draw.route import orthogonal, simplify
        from .telecom import Route

        boxes = []
        for e in self.elements:
            if not e.obstacle:
                continue
            g = e.placed.group
            bs = [b for it, tr, _ in walk(g.items, g.transform)
                  if (b := shape_bounds(it, tr, self.ctx.font_mm))]  # fmt: skip
            if bs:
                x0, y0 = min(b[0] for b in bs), min(b[1] for b in bs)
                boxes.append((x0, y0, max(b[2] for b in bs) - x0, max(b[3] for b in bs) - y0))
        a, b = _off(start, boxes, margin_mm), _off(end, boxes, margin_mm)
        try:
            points = orthogonal(a, b, boxes, margin=margin_mm)
        except ValueError as exc:
            raise SchematicError(f"No route from {start} to {end}: {exc}") from None
        points = simplify([tuple(start), *points, tuple(end)])
        route = Route(points, media, label=label, **kw)
        return self.add(route.main() if main else route)

    def legend(self, at: Point | None = None, *, title: str = "Legend") -> Element:
        """Add a framed legend of every symbol used so far, each drawn small beside what it
        means, with its top left at ``at`` (by default 10 mm right of the drawing, at its
        top), and return its frame. See ``schematic.legend``."""
        from .legend import legend

        return legend(self, at, title=title)

    def notes(self, texts, at: Point | None = None, *, title: str = "General notes",
              width_mm: float = 90.0) -> Element:  # fmt: skip
        """Add framed, numbered general notes wrapped to ``width_mm``, with their top left at
        ``at`` (by default under the legend, if there is one), and return their frame."""
        from .legend import notes

        return notes(self, texts, at, title=title, width_mm=width_mm)

    def check_identifiers(self, admin_class: int | None = None, *,
                          flag: bool = False) -> list[str]:  # fmt: skip
        """What the schematic's ANSI/TIA-606 identifiers lack: every room of a TIA kind,
        cabinet, patch panel and link should have one (``ident``), no two should share one,
        and with an ``admin_class`` every space named must carry the building (class 3) and
        campus (class 4) the class asks for. An empty list when nothing is missing.

        ``flag=True`` also draws each problem in red beside its element, on the *checks*
        layer, as the models do.
        """
        from ..identifiers import Cable, Panel, Rack, Space, check_class
        from .elements import Label
        from .telecom import Cabinet, Link, PatchPanel, Room, Route

        out: list[tuple[str, Element]] = []
        seen: dict[str, Element] = {}
        spaces: dict[str, Space] = {}
        for e in self.elements:
            if e.layer_name.split(SEP)[0] in ("notes", "checks"):
                continue
            needs = (isinstance(e, Cabinet | PatchPanel) or (isinstance(e, Room) and e.space_kind)
                     or (isinstance(e, Link | Route) and e.media))  # fmt: skip
            if e.ident is None:
                if needs:
                    name = getattr(e, "text", "") or getattr(e, "media", "")
                    what = type(e).__name__.lower() if not isinstance(e, PatchPanel) else "panel"
                    out.append((f"The {what} {name!r} has no TIA-606 identifier.", e))
                continue
            key = str(e.ident)
            if key in seen and not isinstance(e, Route | Link):
                out.append((f"Two elements are identified {key}.", e))
            seen.setdefault(key, e)
            ident = e.ident
            found = {
                Space: lambda i: [i],
                Rack: lambda i: [i.space],
                Panel: lambda i: [i.rack.space],
                Cable: lambda i: [i.near.panel.rack.space, i.far.panel.rack.space],
            }
            for space in found[type(ident)](ident):
                if space is not None:
                    spaces.setdefault(str(space), space)
        if admin_class is not None:
            for space in spaces.values():
                out += [(m, None) for m in check_class(admin_class, space)]
        if flag:
            for text, e in out:
                if e is not None:
                    x0, _, _, y1 = _extent(e, self.ctx.font_mm)
                    self.add(Label(text, align="start", layer="checks", style="check")
                             .at((x0, y1 + self.ctx.font_mm)))  # fmt: skip
        return [text for text, _ in out]

    def bounds(self) -> tuple[float, float, float, float] | None:
        """The extent of everything placed, labels included, as ``(x0, y0, x1, y1)``, or
        ``None`` while the schematic is empty."""
        return Drawing(items=self._items(), font=self.ctx.font_mm).bounds()

    def _items(self) -> list:
        items: list = []
        for e in self.elements:
            items.append(e.placed.group)
            items.extend(e.placed.labels)
        return items

    def push(self) -> None:
        """Remember the current point and direction, to come back to with ``pop``."""
        self._stack.append((self.here, self.theta))

    def pop(self) -> None:
        """Go back to the point and direction last remembered with ``push``."""
        if not self._stack:
            raise SchematicError("pop() without a push().")
        self.here, self.theta = self._stack.pop()

    def move(self, dx_mm: float = 0.0, dy_mm: float = 0.0) -> None:
        """Move the current point without drawing (y is down, as on the page)."""
        self.here = (self.here[0] + dx_mm, self.here[1] + dy_mm)

    def move_to(self, point: Point) -> None:
        """Move the current point to ``point`` (an anchor) without drawing."""
        self.here = (float(point[0]), float(point[1]))

    # --- output -----------------------------------------------------------------------------

    def drawing(self) -> Drawing:
        """The schematic as a ``draw.Drawing``, framed with the margin around its content.

        Each element is a group on its layer (equipment for boxes, cabling for lines and dots
        unless it says otherwise), with its ``Meta``; its labels are on that layer's
        ``labels`` sublayer, so they show and hide with it.
        """
        items = self._items()
        used = {e.layer_name.split(SEP)[0] for e in self.elements}
        layers = standard_layers(*sorted(used & set(STANDARD_LAYERS))) | self.layers
        d = Drawing(items=items, title=self.title, layers=layers, styles=dict(self.styles),
                    stroke=self.stroke_mm, font=self.ctx.font_mm)  # fmt: skip
        return d.fit(self.margin_mm)

    def to_svg(self, **kw) -> str:
        """The schematic as an ``<svg>`` element; takes ``draw.to_svg``'s options."""
        return to_svg(self.drawing(), **kw)

    def svg_file(self, theme: dict[str, Style] | None = None) -> bytes:
        """A standalone SVG file, at full size in millimeters."""
        return svg_file(self.drawing(), theme)

    def pdf_file(self, **kw) -> bytes:
        """A PDF, its layers switchable in the viewer; takes ``draw.pdf.pdf_file``'s options
        and needs ``ictdesigntools[pdf]``."""
        from ..draw.pdf import pdf_file

        return pdf_file(self.drawing(), **kw)

    def pdf_page(self, theme: dict[str, Style] | None = None) -> bytes:
        """A PDF of one page the size of the drawing, at 1:1; needs ``ictdesigntools[pdf]``."""
        from ..draw.pdf import pdf_pages

        return pdf_pages([self.drawing()], theme=theme)

    def to_dxf(self, theme: dict[str, Style] | None = None, *, ncs: bool = False) -> bytes:
        """A DXF file with the schematic's layers; needs ``ictdesigntools[dxf]``. ``ncs=True``
        names them as the US National CAD Standard does (``ncs_layer``): *T-DIAG-EQPM*,
        *E-DIAG*, *T-DIAG-EQPM-IDEN* …"""
        from ..draw.dxf import to_dxf

        return to_dxf(self.drawing(), theme, layer_names=ncs_layer if ncs else None)

    def save(self, path: str | Path, *, ncs: bool = False) -> Path:
        """Write the schematic to ``path`` as SVG, PDF (at 1:1) or DXF, by its extension;
        ``ncs=True`` names a DXF's layers by the US National CAD Standard."""
        path = Path(path)
        writers = {".svg": self.svg_file, ".pdf": self.pdf_page,
                   ".dxf": lambda: self.to_dxf(ncs=ncs)}  # fmt: skip
        if path.suffix.lower() not in writers:
            raise SchematicError(f"Cannot write {path.suffix or 'a file without an extension'};"
                                 " use .svg, .pdf or .dxf.")  # fmt: skip
        path.write_bytes(writers[path.suffix.lower()]())
        return path


def _extent(e: Element, font_mm: float) -> tuple[float, float, float, float]:
    """The extent of a placed element's shapes."""
    from ..draw.drawing import shape_bounds, walk

    g = e.placed.group
    bs = [b for it, tr, _ in walk(g.items, g.transform) if (b := shape_bounds(it, tr, font_mm))]
    return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs),
            max(b[3] for b in bs))  # fmt: skip


def _off(p: Point, boxes, margin_mm: float) -> Point:
    """``p`` moved ``margin_mm`` straight out from the side of the box it lies on, so a route
    leaves a block square to its side; ``p`` itself when it is on no box."""
    x, y = float(p[0]), float(p[1])
    eps = 1e-6
    for bx, by, bw, bh in boxes:
        if not (bx - eps <= x <= bx + bw + eps and by - eps <= y <= by + bh + eps):
            continue
        sides = (
            (abs(y - by) < eps, (0, -1)),
            (abs(y - by - bh) < eps, (0, 1)),
            (abs(x - bx) < eps, (-1, 0)),
            (abs(x - bx - bw) < eps, (1, 0)),
        )
        for on, step in sides:
            if on:
                return x + step[0] * margin_mm, y + step[1] * margin_mm
    return x, y
