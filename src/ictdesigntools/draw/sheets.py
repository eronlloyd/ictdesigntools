"""Construction-document sheets: paper sizes, standard scales, views placed at scale, a title
block, revisions, sheet numbering, a cover sheet and a sheet index, put together as one set.

A ``Sheet`` is one page of a drawing set: its number (``T-101``) and title, the ``View``\\s on
it (each a ``Drawing`` placed at a standard ``Scale``, or not to scale), and its notes and
legend. A ``SheetSet`` holds the sheets of a ``Project`` on one ``Paper`` size, with the set's
revisions, and draws each sheet as a page: a border with zone references, the title block down
the right edge, every view with its title, view number, scale and graphic scale, and "sheet 4
of 18". ``SheetSet.pages()`` adds a cover sheet and a sheet index when asked, and
``SheetSet.check()`` finds what would be wrong on paper: sheet numbers out of form, order or
repeated, views that don't fit their scale, and text and lines too small to print.

Views are placed by folding the view's drawing into the sheet: every shape is moved and scaled
onto the paper and takes the look its own drawing gave it (its named style, line width and
dimension text size), so a plan drawn in millimeters at full size prints at 1:100 with the
same lines, and a dashed line has the sheet's dash, not one shrunk with the plan.

**Paper.** ``PAPER`` has the ISO 216 A sizes, ANSI/ASME Y14.1 A to E and the ARCH sizes, in
landscape. The border follows ISO 5457 on ISO paper (20 mm filing margin on the left, 10 mm
elsewhere); on US paper it is 12.7 mm (1/2 in) all round, with a 38.1 mm (1-1/2 in) binding
margin on the left for ARCH and ANSI sizes of C and up. These defaults are provisional:
validate them against the published texts before relying on them (#55).

**Scales.** ``scale("1:50")``, ``scale('1/4" = 1\\'-0"')`` and ``scale("NTS")`` give a
``Scale``; only the standard scales of ``METRIC`` and ``IMPERIAL`` are accepted, and
``fit_scale`` picks the largest one at which a drawing fits a box.

**Numbering.** Sheets are numbered as the US National CAD Standard's Uniform Drawing System
does: a discipline designator (``T`` telecommunications, ``E`` electrical, ``M`` mechanical,
``G`` general), a sheet type digit (0 general, 1 plans, 2 elevations, 3 sections, 4 large-scale
views, 5 details, 6 schedules and diagrams, 7 and 8 user defined, 9 3D) and a two-digit
sequence: ``sheet_number("T", 1, 1)`` is ``"T-101"``. The set is ordered by the UDS discipline
order, then by number.

**Title block.** A vertical strip on the right edge in the order of the UDS title block:
designer (the firm), professional stamps (RCDD and PE by default), project, the issue and
revision block, management (project number, date, drawn, checked, file), sheet title and the
sheet number, with "sheet n of N". Revisions are ``draw.store.Revision``\\s, so the revision a
sheet was issued at can be the one ``draw.store`` saved and ``draw.diff`` compares.

>>> s = scale("1:100")
>>> s.ratio, s.label, s.paper(12000.0)
(100.0, '1:100', 120.0)
>>> fit_scale(19200, 13200, 700, 500).label
'1:50'
>>> sheet_number("T", 1, 1), parse_number("T-601").type_name
('T-101', 'Schedules and diagrams')
"""

import itertools
import math
import re
from dataclasses import dataclass, field, replace

from ..errors import ICTDesignError
from .drawing import (
    INK,
    MUTED,
    Drawing,
    Layer,
    arc_points,
    arrowheads,
    dim_geometry,
    rect_points,
    standard_layers,
)
from .drawing import (
    PAPER as PAPER_COLOR,
)
from .shapes import (
    Arc,
    Circle,
    Component,
    Dim,
    Earth,
    Group,
    Line,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
)
from .store import Revision
from .text import text_width, wrap
from .transform import Transform

Box = tuple[float, float, float, float]  # x, y, width, height on the sheet, mm


class SheetError(ICTDesignError):
    """A sheet that can't be drawn as asked: an unknown paper or scale, a view too big."""


# --- paper ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Paper:
    """A sheet size, landscape, in mm, with the border's margins (left, top, right, bottom)."""

    name: str
    width_mm: float
    height_mm: float
    margins_mm: tuple[float, float, float, float]
    system: str = "metric"  # the scales a sheet of this paper picks from: metric or imperial

    @property
    def border(self) -> Box:
        left, top, right, bottom = self.margins_mm
        return (left, top, self.width_mm - left - right, self.height_mm - top - bottom)


def _iso(name: str, w: float, h: float) -> Paper:
    return Paper(name, w, h, (20.0, 10.0, 10.0, 10.0))  # ISO 5457: filing margin left


def _us(name: str, w_in: float, h_in: float) -> Paper:
    left = 38.1 if w_in >= 17 and h_in >= 17 else 12.7
    return Paper(
        name, round(w_in * 25.4, 6), round(h_in * 25.4, 6), (left, 12.7, 12.7, 12.7), "imperial"
    )


PAPER: dict[str, Paper] = {
    **{p.name: p for p in (_iso("A0", 1189, 841), _iso("A1", 841, 594), _iso("A2", 594, 420),
                           _iso("A3", 420, 297), _iso("A4", 297, 210))},
    **{p.name: p for p in (_us("ANSI A", 11, 8.5), _us("ANSI B", 17, 11), _us("ANSI C", 22, 17),
                           _us("ANSI D", 34, 22), _us("ANSI E", 44, 34))},
    **{p.name: p for p in (_us("ARCH A", 12, 9), _us("ARCH B", 18, 12), _us("ARCH C", 24, 18),
                           _us("ARCH D", 36, 24), _us("ARCH E1", 42, 30), _us("ARCH E", 48, 36))},
}  # fmt: skip


def paper(name: str | Paper) -> Paper:
    """The paper named ``name`` (``"ARCH D"``, ``"A1"``), or ``name`` if it is one already."""
    if isinstance(name, Paper):
        return name
    try:
        return PAPER[name]
    except KeyError:
        raise SheetError(f"No paper {name!r}; use one of {', '.join(PAPER)}.") from None


# --- scales ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Scale:
    """A drawing scale: 1 on paper to ``ratio`` in the model, named ``label``. A ratio of 0 is
    not to scale (NTS): the view is fitted to its box."""

    ratio: float
    label: str

    @property
    def nts(self) -> bool:
        return self.ratio == 0

    def paper(self, model: float) -> float:
        """A model length on paper, in the same units."""
        if self.nts:
            raise SheetError("A view not to scale has no paper length.")
        return model / self.ratio


NTS = Scale(0.0, "NTS")
METRIC = tuple(Scale(float(r), f"1:{r}") for r in
               (1, 2, 5, 10, 20, 25, 50, 75, 100, 200, 250, 500, 1000))  # fmt: skip
_FT = "1'-0\""
IMPERIAL = (
    Scale(1.0, "FULL SIZE"), Scale(2.0, f'6" = {_FT}'), Scale(4.0, f'3" = {_FT}'),
    Scale(8.0, f'1-1/2" = {_FT}'), Scale(12.0, f'1" = {_FT}'), Scale(16.0, f'3/4" = {_FT}'),
    Scale(24.0, f'1/2" = {_FT}'), Scale(32.0, f'3/8" = {_FT}'), Scale(48.0, f'1/4" = {_FT}'),
    Scale(64.0, f'3/16" = {_FT}'), Scale(96.0, f'1/8" = {_FT}'), Scale(128.0, f'3/32" = {_FT}'),
    Scale(192.0, f'1/16" = {_FT}'), Scale(240.0, "1\" = 20'-0\""),
    Scale(360.0, "1\" = 30'-0\""), Scale(480.0, "1\" = 40'-0\""),
    Scale(600.0, "1\" = 50'-0\""), Scale(1200.0, "1\" = 100'-0\""),
)  # fmt: skip
_BY_LABEL = {s.label.replace(" ", "").upper(): s for s in (*METRIC, *IMPERIAL, NTS)}


def scale(text: str | Scale) -> Scale:
    """The standard scale written ``text``: ``"1:50"``, ``'1/8" = 1\\'-0"'``, ``"NTS"``.
    Anything else is a ``SheetError``: a construction document uses standard scales only."""
    if isinstance(text, Scale):
        return text
    key = text.replace(" ", "").upper()
    if key in _BY_LABEL:
        return _BY_LABEL[key]
    raise SheetError(f"{text!r} isn't a standard scale; use one of "
                     f"{', '.join(s.label for s in (*METRIC, *IMPERIAL))} or NTS.")  # fmt: skip


def fit_scale(width: float, height: float, box_w: float, box_h: float,
              system: str = "metric", largest: float = 1.0) -> Scale:  # fmt: skip
    """The largest standard scale of ``system`` (``"metric"`` or ``"imperial"``), no larger
    than 1:``largest``, at which a model ``width`` × ``height`` fits a ``box_w`` × ``box_h``
    box (the model in the units of the box, mm on a sheet)."""
    scales = METRIC if system == "metric" else IMPERIAL
    for s in scales:
        if s.ratio >= largest and width / s.ratio <= box_w and height / s.ratio <= box_h:
            return s
    raise SheetError(f"A {width:g} × {height:g} drawing doesn't fit {box_w:g} × {box_h:g} at "
                     f"any standard {system} scale.")  # fmt: skip


def _nice(target: float) -> float:
    """1, 2 or 5 times a power of ten, at most ``target``."""
    p = 10 ** math.floor(math.log10(target))
    return max(m * p for m in (1, 2, 5) if m * p <= target)


def scale_bar(s: Scale, x: float, y: float, units: str = "mm", length_mm: float = 50.0,
              size: float = 1.8) -> list:  # fmt: skip
    """A graphic scale for ``s`` at (x, y), its left end, about ``length_mm`` long on paper:
    four alternating blocks in meters (feet when ``units`` is ``"in"``), labeled at each
    division. A graphic scale stays true when a sheet is printed reduced."""
    if s.nts:
        return []
    per_unit = 1000.0 if units == "mm" else 12.0  # model units in a meter or a foot
    word = "m" if units == "mm" else "ft"
    model = length_mm * s.ratio / per_unit
    step = _nice(model / 4)
    seg = s.paper(step * per_unit)
    out: list = []
    for i in range(4):
        out.append(Rect(x + i * seg, y, seg, 1.2, fill=INK if i % 2 == 0 else PAPER_COLOR,
                        stroke=INK, width=0.18, layer="notes"))  # fmt: skip
    for i in range(5):
        out.append(Text(x + i * seg, y + 1.2 + size * 0.9, f"{step * i:g}", size,
                        color=INK, layer="notes"))  # fmt: skip
    out.append(Text(x + 4 * seg + 2.0, y + 0.6, word, size, color=INK, anchor="start",
                    layer="notes"))  # fmt: skip
    return out


# --- numbering ------------------------------------------------------------------------------

DISCIPLINES = {
    "G": "General", "H": "Hazardous materials", "V": "Survey and mapping", "B": "Geotechnical",
    "C": "Civil", "L": "Landscape", "S": "Structural", "A": "Architectural", "I": "Interiors",
    "Q": "Equipment", "F": "Fire protection", "P": "Plumbing", "D": "Process",
    "M": "Mechanical", "E": "Electrical", "W": "Distributed energy", "T": "Telecommunications",
    "R": "Resource", "X": "Other disciplines", "Z": "Contractor and shop drawings",
    "O": "Operations",
}  # fmt: skip
SHEET_TYPES = {
    0: "General", 1: "Plans", 2: "Elevations", 3: "Sections", 4: "Large-scale views",
    5: "Details", 6: "Schedules and diagrams", 7: "User defined", 8: "User defined",
    9: "3D representations",
}  # fmt: skip
_NUMBER = re.compile(r"^([A-Z])([A-Z]?)-?(\d)(\d{2})$")


@dataclass(frozen=True, slots=True)
class SheetNumber:
    """A UDS sheet number taken apart: ``T-601`` is discipline ``T``, type 6, sequence 1."""

    text: str
    discipline: str
    modifier: str
    type: int
    sequence: int

    @property
    def type_name(self) -> str:
        return SHEET_TYPES[self.type]

    @property
    def order(self) -> tuple:
        """Where the sheet goes in a set: by UDS discipline order, then by number."""
        return (list(DISCIPLINES).index(self.discipline), self.modifier, self.type,
                self.sequence)  # fmt: skip


def sheet_number(discipline: str, type: int, sequence: int, modifier: str = "") -> str:
    """A UDS sheet number: discipline designator, an optional modifier letter, a hyphen, the
    sheet type digit and a two-digit sequence."""
    if discipline not in DISCIPLINES:
        raise SheetError(f"No UDS discipline {discipline!r}; use one of {', '.join(DISCIPLINES)}.")
    if type not in SHEET_TYPES or not 0 <= sequence <= 99:
        raise SheetError("A sheet type is 0 to 9 and a sequence 0 to 99.")
    return f"{discipline}{modifier}-{type}{sequence:02d}"


def parse_number(text: str) -> SheetNumber:
    """``text`` as a UDS sheet number, or a ``SheetError`` that says why it isn't one."""
    m = _NUMBER.match(text)
    if not m or m.group(1) not in DISCIPLINES:
        raise SheetError(f"{text!r} isn't a UDS sheet number such as T-101 (discipline, sheet "
                         "type digit, two-digit sequence).")  # fmt: skip
    return SheetNumber(text, m.group(1), m.group(2), int(m.group(3)), int(m.group(4)))


# --- folding a drawing onto the sheet -------------------------------------------------------


def _axis_aligned(t: Transform) -> bool:
    return abs(t.b) < 1e-9 and abs(t.c) < 1e-9


def _look(src: Drawing, it) -> Style:
    s = src.style(it)
    if isinstance(it, (Rect, Circle, Polygon, Polyline, Arc, Line)) and s.width is None:
        s = replace(s, width=src.stroke)
    return s


def fold(src: Drawing, t: Transform, styles: dict[str, Style], min_width: float = 0.0) -> list:
    """The shapes of ``src`` placed on a sheet by ``t`` (a similarity: move, scale, turn),
    each with its coordinates, sizes and line widths in sheet units and the look ``src``
    gives it set on the shape. Dimensions become their lines and text at ``src``'s dimension
    text size, arrowheads become shapes, and named styles carry over to ``styles`` (under a new
    name when the sheet already has a different style of that name) for what a shape can't
    hold itself: opacity, CAD hatch and CSS class. ``min_width`` is the thinnest line the
    sheet prints: a line that would come out thinner takes that width, as a CAD plot style's
    pen table does."""
    names: dict[str, str] = {}

    def style_name(name: str) -> str:
        if not name:
            return ""
        if name not in names:
            mine = src.styles.get(name, Style())
            new, i = name, 1
            while new in styles and styles[new] != mine:
                i += 1
                new = f"{name}-{i}"
            styles[new] = mine
            names[name] = new
        return names[name]

    out: list = []
    for it, inner, layer in src.walk():
        out.extend(_fold_one(src, it, t @ inner, layer, style_name, min_width))
    return out


def _fold_one(
    src: Drawing, it, t: Transform, layer: str, style_name, min_width: float = 0.0
) -> list:
    k = t.scale_factor
    turn = t.rotation if not t.mirrored else 0.0
    if isinstance(it, Dim):
        line, ext, ticks, (tx, ty, rot) = dim_geometry(it, src.font)
        w = max(src.stroke * k, min_width)
        look = src.styles.get(it.style) if it.style else None
        stroke = (look and look.stroke) or MUTED
        if look is not None and look.width is not None:
            w = max(look.width * k, min_width)
        parts = [Line(*t.apply(a, b), *t.apply(c, d), stroke=stroke, width=w, layer=layer,
                      dash=(look.dash if look else None), meta=it.meta, title=it.title)
                 for a, b, c, d in (line, *ext, *ticks)]  # fmt: skip
        x, y = t.apply(tx, ty)
        parts.append(Text(x, y, it.text, (it.size or src.font) * k,
                          color=(look and look.color) or MUTED, rotate=rot + turn, layer=layer,
                          meta=it.meta, title=it.title))  # fmt: skip
        return parts
    s = _look(src, it)
    name = style_name(getattr(it, "style", ""))
    width = max(s.width * k, min_width) if s.width is not None else None
    common = {"layer": layer, "style": name} if hasattr(it, "style") else {"layer": layer}
    if isinstance(it, Line):
        out = [Line(*t.apply(it.x1, it.y1), *t.apply(it.x2, it.y2), stroke=s.stroke,
                    width=width, dash=s.dash, meta=it.meta, title=it.title, **common)]  # fmt: skip
        if it.arrow:
            size = max((s.width or src.stroke) * 6, src.font * 0.6)
            for head in arrowheads(it, size):
                out.append(Polygon(tuple(t.apply(*p) for p in head), fill=s.stroke,
                                   stroke=s.stroke, width=width, layer=layer))  # fmt: skip
        return out
    if isinstance(it, Rect):
        if _axis_aligned(t):
            x0, y0 = t.apply(it.x, it.y)
            x1, y1 = t.apply(it.x + it.w, it.y + it.h)
            return [Rect(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0), fill=s.fill,
                         stroke=s.stroke, width=width, rx=it.rx * k, title=it.title,
                         dash=s.dash, meta=it.meta, **common)]  # fmt: skip
        return [Polygon(tuple(t.apply(*p) for p in rect_points(it)), fill=s.fill,
                        stroke=s.stroke, width=width, dash=s.dash, title=it.title, meta=it.meta,
                        **common)]  # fmt: skip
    if isinstance(it, Circle):
        return [Circle(*t.apply(it.cx, it.cy), it.r * k, fill=s.fill, stroke=s.stroke,
                       width=width, title=it.title, dash=s.dash, meta=it.meta,
                       **common)]  # fmt: skip
    if isinstance(it, Ring):
        return [replace(it, cx=t.apply(it.cx, it.cy)[0], cy=t.apply(it.cx, it.cy)[1],
                        r_outer=it.r_outer * k, r_inner=it.r_inner * k, layer=layer)]  # fmt: skip
    if isinstance(it, Polygon):
        return [Polygon(tuple(t.apply(*p) for p in it.points), fill=s.fill, stroke=s.stroke,
                        width=width, dash=s.dash, title=it.title, meta=it.meta,
                        **common)]  # fmt: skip
    if isinstance(it, Polyline):
        return [Polyline(tuple(t.apply(*p) for p in it.points), stroke=s.stroke, width=width,
                         dash=s.dash, title=it.title, meta=it.meta, **common)]  # fmt: skip
    if isinstance(it, Arc):
        if t.mirrored:
            return [Polyline(tuple(t.apply(*p) for p in arc_points(it)), stroke=s.stroke,
                             width=width, dash=s.dash, meta=it.meta, title=it.title,
                             **common)]  # fmt: skip
        cx, cy = t.apply(it.cx, it.cy)
        return [Arc(cx, cy, it.r * k, it.start + turn, it.end + turn, stroke=s.stroke,
                    width=width, dash=s.dash, meta=it.meta, title=it.title,
                    **common)]  # fmt: skip
    if isinstance(it, Text):
        x, y = t.apply(it.x, it.y)
        return [Text(x, y, it.text, it.size * k, color=s.color, anchor=it.anchor,
                     rotate=it.rotate + turn, meta=it.meta, title=it.title,
                     **common)]  # fmt: skip
    if isinstance(it, Earth):
        if not _axis_aligned(t):
            raise SheetError("Soil (Earth) can only be placed without turning it.")
        x0, y0 = t.apply(it.x, it.y)
        x1, y1 = t.apply(it.x + it.w, it.y + it.h)
        holes = []
        for hx, hy, hw, hh in it.holes:
            a, b = t.apply(hx, hy)
            c, d = t.apply(hx + hw, hy + hh)
            holes.append((min(a, c), min(b, d), abs(c - a), abs(d - b)))
        return [Earth(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0), tuple(holes),
                      it.tile * k, layer, style_name(it.style), it.title, it.meta)]  # fmt: skip
    if isinstance(it, (Group, Use, Component)):  # pragma: no cover - walk opens them
        return []
    raise SheetError(f"Can't place a {type(it).__name__} on a sheet.")


# --- tables ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Column:
    """A table column: its heading, width on paper (mm) and alignment (start, middle, end)."""

    heading: str
    width_mm: float
    align: str = "start"


@dataclass
class Table:
    """A schedule or index: columns, rows of text (wrapped to the column width) and a title.
    ``draw`` gives its shapes with the top-left at (x, y); ``height`` how tall it draws;
    ``split`` cuts it into tables that each fit a height, for a schedule over several sheets."""

    title: str
    columns: list[Column]
    rows: list[tuple[str, ...]] = field(default_factory=list)
    size: float = 2.0  # text height, mm
    notes: list[str] = field(default_factory=list)

    @property
    def width(self) -> float:
        return sum(c.width_mm for c in self.columns)

    def _lines(self, row) -> list[list[str]]:
        return [wrap(str(cell), self.size, c.width_mm - 2.0) or [""]
                for cell, c in zip(row, self.columns, strict=True)]  # fmt: skip

    def _row_h(self, row) -> float:
        return max(len(c) for c in self._lines(row)) * self.size * 1.35 + self.size * 0.9

    def _head_h(self) -> float:
        return self._row_h(tuple(c.heading for c in self.columns))

    def _notes_h(self) -> float:
        lines = sum(len(wrap(n, self.size * 0.9, self.width)) for n in self.notes)
        return lines * self.size * 1.3 + (self.size if self.notes else 0)

    def height(self) -> float:
        return (self.size * 2.4 + self._head_h() + sum(self._row_h(r) for r in self.rows)
                + self._notes_h())  # fmt: skip

    def split(self, height: float) -> list[Table]:
        """This table cut into tables of whole rows that each fit ``height``, titled
        "(continued)" after the first; the notes go with the last."""
        out: list[Table] = []
        room = height - self.size * 2.4 - self._head_h()
        rows: list = []
        used = 0.0
        for r in self.rows:
            h = self._row_h(r)
            if rows and used + h > room:
                out.append(Table(self.title if not out else f"{self.title} (continued)",
                                 self.columns, rows, self.size))  # fmt: skip
                rows, used = [], 0.0
            rows.append(r)
            used += h
        title = self.title if not out else f"{self.title} (continued)"
        out.append(Table(title, self.columns, rows, self.size, self.notes))
        return out

    def draw(self, x: float, y: float) -> list:
        sz = self.size
        out: list = [Text(x, y + sz * 0.8, self.title.upper(), sz * 1.25, color=INK,
                          anchor="start", layer="notes")]  # fmt: skip
        y += sz * 2.4
        top = y
        for i, row in enumerate([tuple(c.heading for c in self.columns), *self.rows]):
            h = self._row_h(row)
            if i == 0:
                out.append(Rect(x, y, self.width, h, fill="#e9e8e3", stroke=INK, width=0.25,
                                layer="notes"))  # fmt: skip
            cx = x
            for lines, col in zip(self._lines(row), self.columns, strict=True):
                tx = {"start": cx + 1.0, "middle": cx + col.width_mm / 2,
                      "end": cx + col.width_mm - 1.0}[col.align]  # fmt: skip
                for j, line in enumerate(lines):
                    out.append(Text(tx, y + sz * 0.45 + sz * 0.7 + j * sz * 1.35,
                                    line.upper() if i == 0 else line, sz, color=INK,
                                    anchor=col.align, layer="notes"))  # fmt: skip
                cx += col.width_mm
            y += h
            out.append(Line(x, y, x + self.width, y, stroke=INK,
                            width=0.25 if i == 0 else 0.13, layer="notes"))  # fmt: skip
        cx = x
        for col in self.columns:
            out.append(Line(cx, top, cx, y, stroke=INK, width=0.13, layer="notes"))
            cx += col.width_mm
        out.append(Rect(x, top, self.width, y - top, stroke=INK, width=0.35, layer="notes"))
        y += sz
        for n in self.notes:
            for line in wrap(n, sz * 0.9, self.width):
                out.append(Text(x, y + sz * 0.6, line, sz * 0.9, color=MUTED, anchor="start",
                                layer="notes"))  # fmt: skip
                y += sz * 1.3
        return out


# --- views, legends and notes ---------------------------------------------------------------


@dataclass
class View:
    """A drawing placed on a sheet, in ``box`` (x, y, width, height in mm, from the sheet's
    top-left), at ``scale`` (a ``Scale``, a standard scale's label, ``"fit"`` for the largest
    standard scale that fits, or ``"NTS"`` to fit it without one). ``title`` and ``number``
    make the view title under it: a bubble with the view number over the sheet number, the
    title and the scale with a graphic scale. ``crop`` (x, y, width, height in the drawing's
    units) shows part of the drawing: an enlarged plan of a room. ``min_text_mm`` makes the
    view's text annotative, as CAD does: text that would print smaller is set at that size,
    so a plan's labels stay legible at 1:100."""

    drawing: Drawing
    box: Box
    scale: Scale | str = "fit"
    title: str = ""
    number: str = ""
    crop: tuple[float, float, float, float] | None = None
    graphic_scale: bool = True
    min_text_mm: float = 0.0  # annotative text: text smaller on paper is set at this size

    TITLE_MM = 12.0  # the room the view title takes under the view

    def frame(self) -> tuple[float, float, float, float]:
        """The part of the drawing shown (x, y, width, height in its units): the crop, else
        the drawing's ``view`` when it has framed itself, else everything drawn."""
        if self.crop:
            return self.crop
        if self.drawing.view != (0.0, 0.0, 100.0, 100.0):
            return self.drawing.view
        b = self.drawing.bounds()
        if not b:
            return self.drawing.view
        return (b[0], b[1], b[2] - b[0], b[3] - b[1])

    def resolved(self, system: str) -> Scale:
        _, _, w, h = self.box
        room = h - (self.TITLE_MM if self.title else 0)
        _, _, fw, fh = self.frame()
        if self.scale == "fit":
            return fit_scale(fw, fh, w, room, system)
        if isinstance(self.scale, str) and self.scale.upper() == "NTS":
            return NTS
        return scale(self.scale)

    def place(
        self, system: str, styles: dict[str, Style], min_width: float = 0.0
    ) -> tuple[list, Scale, Box]:
        """The view's shapes on the sheet, its scale, and the box the drawing takes. A cropped
        view's shapes reach past its box: draw them in a ``Group`` with ``clip=box`` (``clip``
        cuts them to it where there is no clip)."""
        x, y, w, h = self.box
        room = h - (self.TITLE_MM if self.title else 0)
        fx, fy, fw, fh = self.frame()
        s = self.resolved(system)
        k = min(w / fw, room / fh) if s.nts else 1.0 / s.ratio
        pw, ph = fw * k, fh * k
        ox, oy = x + (w - pw) / 2, y + (room - ph) / 2
        t = Transform(k, 0, 0, k, ox - fx * k, oy - fy * k)
        items = fold(self.drawing, t, styles, min_width)
        if self.min_text_mm:
            items = [replace(it, size=self.min_text_mm)
                     if isinstance(it, Text) and it.size < self.min_text_mm else it
                     for it in items]  # fmt: skip
        return items, s, (ox, oy, pw, ph)


def _segment(a, b, box: Box):
    """The part of segment a-b inside ``box`` (Liang-Barsky), or None."""
    x, y, w, h = box
    (x0, y0), (x1, y1) = a, b
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - x), (dx, x + w - x0), (-dy, y0 - y), (dy, y + h - y0)):
        if p == 0:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return None
    return (x0 + t0 * dx, y0 + t0 * dy), (x0 + t1 * dx, y0 + t1 * dy)


def _clip_polygon(points, box: Box) -> list:
    """``points`` cut to ``box`` (Sutherland-Hodgman)."""
    x, y, w, h = box
    edges = ((lambda p: p[0] >= x, lambda a, b: _at_x(a, b, x)),
             (lambda p: p[0] <= x + w, lambda a, b: _at_x(a, b, x + w)),
             (lambda p: p[1] >= y, lambda a, b: _at_y(a, b, y)),
             (lambda p: p[1] <= y + h, lambda a, b: _at_y(a, b, y + h)))  # fmt: skip
    out = list(points)
    for inside, cut in edges:
        if not out:
            break
        src, out = out, []
        for i, cur in enumerate(src):
            prev = src[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cut(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cut(prev, cur))
    return out


def _at_x(a, b, x):
    t = (x - a[0]) / (b[0] - a[0])
    return (x, a[1] + t * (b[1] - a[1]))


def _at_y(a, b, y):
    t = (y - a[1]) / (b[1] - a[1])
    return (a[0] + t * (b[0] - a[0]), y)


def clip(it, box: Box) -> list:
    """A placed shape cut to ``box`` (x, y, width, height): lines and outlines are cut at its
    edges, and anything else is kept whole when its anchor is inside and left out when not.
    What a cropped view shows."""
    x, y, w, h = box

    def inside(px, py):
        return x - 1e-6 <= px <= x + w + 1e-6 and y - 1e-6 <= py <= y + h + 1e-6

    if isinstance(it, Line):
        seg = _segment((it.x1, it.y1), (it.x2, it.y2), box)
        if not seg:
            return []
        (a, b), (c, d) = seg
        return [replace(it, x1=a, y1=b, x2=c, y2=d)]
    if isinstance(it, Polyline):
        out, run = [], []
        for p, q in itertools.pairwise(it.points):
            seg = _segment(p, q, box)
            if seg and run and math.dist(run[-1], seg[0]) < 1e-6:
                run.append(seg[1])
            else:
                if len(run) > 1:
                    out.append(replace(it, points=tuple(run)))
                run = list(seg) if seg else []
        if len(run) > 1:
            out.append(replace(it, points=tuple(run)))
        return out
    if isinstance(it, Rect):
        x0, y0 = max(it.x, x), max(it.y, y)
        x1, y1 = min(it.x + it.w, x + w), min(it.y + it.h, y + h)
        if x1 <= x0 or y1 <= y0:
            return []
        return [replace(it, x=x0, y=y0, w=x1 - x0, h=y1 - y0)]
    if isinstance(it, Polygon):
        pts = _clip_polygon(it.points, box)
        return [replace(it, points=tuple(pts))] if len(pts) >= 3 else []
    if isinstance(it, (Circle, Ring, Arc)):
        return [it] if inside(it.cx, it.cy) else []
    if isinstance(it, Text):
        return [it] if inside(it.x, it.y) else []
    if isinstance(it, Earth):
        x0, y0 = max(it.x, x), max(it.y, y)
        x1, y1 = min(it.x + it.w, x + w), min(it.y + it.h, y + h)
        return [replace(it, x=x0, y=y0, w=x1 - x0, h=y1 - y0)] if x1 > x0 and y1 > y0 else []
    return [it]


def view_title(x: float, y: float, title: str, number: str, sheet: str, s: Scale,
               units: str, graphic: bool = True) -> list:  # fmt: skip
    """A view title at (x, y), its top-left: the view bubble (number over sheet number), the
    title underlined, and the scale under it with a graphic scale."""
    r = 4.5
    out: list = [Circle(x + r, y + r + 0.5, r, fill=PAPER_COLOR, stroke=INK, width=0.35,
                        layer="notes"),
                 Line(x, y + r + 0.5, x + 2 * r, y + r + 0.5, stroke=INK, width=0.25,
                      layer="notes"),
                 Text(x + r, y + r - 1.6, number or "–", 2.8, color=INK, layer="notes"),
                 Text(x + r, y + r + 2.6, sheet, 1.9, color=INK, layer="notes")]  # fmt: skip
    tx = x + 2 * r + 3
    head = title.upper()
    w = text_width(head, 3.2)
    out += [Text(tx, y + 3.0, head, 3.2, color=INK, anchor="start", layer="notes"),
            Line(tx, y + 5.4, tx + max(w, 40), y + 5.4, stroke=INK, width=0.5, layer="notes"),
            Text(tx, y + 8.2, f"SCALE: {s.label}", 2.2, color=INK, anchor="start",
                 layer="notes")]  # fmt: skip
    if graphic and not s.nts:
        out += scale_bar(s, tx + max(w, 40) + 6, y + 2.0, units, length_mm=40.0)
    return out


@dataclass
class Legend:
    """A legend: entries of (sample shapes in a 12 × 5 mm box from (0, 0), description)."""

    title: str
    entries: list[tuple[list, str]]
    size: float = 2.0

    def height(self) -> float:
        return self.size * 2.4 + len(self.entries) * self.size * 3.0

    def draw(self, x: float, y: float, width: float) -> list:
        sz = self.size
        out: list = [Text(x, y + sz * 0.8, self.title.upper(), sz * 1.25, color=INK,
                          anchor="start", layer="notes")]  # fmt: skip
        y += sz * 2.4
        for sample, text in self.entries:
            t = Transform.translate(x, y + (sz * 3.0 - 5.0) / 2)
            out += [_moved(it, t) for it in sample]
            out.append(Text(x + 16, y + sz * 1.5, text, sz, color=INK, anchor="start",
                            layer="notes"))  # fmt: skip
            y += sz * 3.0
        return out


def _moved(it, t: Transform):
    styles: dict[str, Style] = {}
    folded = fold(Drawing(items=[it], stroke=0.25), t, styles)
    return folded[0] if len(folded) == 1 else Group(tuple(folded))


def swatch(fill: str, stroke: str = INK, dash: bool = False) -> list:
    """A legend sample: a filled box."""
    return [Rect(0, 0.5, 12, 4, fill=fill, stroke=stroke, width=0.25, dash=dash)]


def stroke_sample(color: str, width: float = 0.5, dash: bool = False) -> list:
    """A legend sample: a line."""
    return [Line(0, 2.5, 12, 2.5, stroke=color, width=width, dash=dash)]


def notes_block(title: str, notes: list[str], x: float, y: float, width: float,
                size: float = 2.0, numbered: bool = True) -> tuple[list, float]:  # fmt: skip
    """Numbered notes wrapped to ``width``, under a title; with the height they take."""
    out: list = [Text(x, y + size * 0.8, title.upper(), size * 1.25, color=INK, anchor="start",
                      layer="notes")]  # fmt: skip
    yy = y + size * 2.6
    hang = size * 2.6 if numbered else 0.0
    for i, n in enumerate(notes, 1):
        if numbered:
            out.append(Text(x, yy, f"{i}.", size, color=INK, anchor="start", layer="notes"))
        for line in wrap(n, size, width - hang):
            out.append(Text(x + hang, yy, line, size, color=INK, anchor="start", layer="notes"))
            yy += size * 1.35
        yy += size * 0.45
    return out, yy - y


# --- the project, the sheet and the set ------------------------------------------------------


@dataclass
class Project:
    """What every title block says of the project and who drew it."""

    name: str
    number: str = ""
    client: str = ""
    address: str = ""
    firm: str = ""
    firm_address: str = ""
    issue: str = "Issued for construction"
    date: str = ""
    drawn: str = ""
    checked: str = ""
    approved: str = ""
    stamps: tuple[str, ...] = ("RCDD", "PE")
    division: str = "Division 27 · Communications"
    notice: str = ""


@dataclass
class Sheet:
    """One sheet: its UDS ``number`` and ``title``, the views on it, its ``notes`` (numbered,
    in the sheet notes area above the title block's left edge), ``legend``, ``tables`` and
    other placed shapes (``items``, in sheet mm). ``revisions`` names the set's revisions this
    sheet was issued at; empty means all of them."""

    number: str
    title: str
    views: list[View] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    notes_title: str = "Sheet notes"
    legend: Legend | None = None
    tables: list[tuple[Table, float, float]] = field(default_factory=list)  # table, x, y
    items: list = field(default_factory=list)
    revisions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Problem:
    """Something wrong on a sheet: its number, the kind of problem and what is wrong."""

    sheet: str
    kind: str
    message: str


TITLE_BLOCK_MM = 95.0  # the title block strip on ARCH D and larger; scaled down on smaller paper
NOTES_MM = 120.0  # the sheet notes column, left of the title block


@dataclass
class SheetSet:
    """The sheets of ``project`` on ``paper``, with the set's ``revisions`` (oldest first).
    ``cover`` and ``index`` add a cover sheet and a sheet index (``index_number``, which may
    also carry general notes and a legend of its own: pass a ``Sheet`` with that number and it
    gets the index added)."""

    project: Project
    sheets: list[Sheet]
    paper: Paper | str = "ARCH D"
    revisions: list[Revision] = field(default_factory=list)
    cover: bool = True
    cover_number: str = "T-000"
    index_number: str = "T-001"
    min_text_mm: float = 1.8
    min_line_mm: float = 0.13
    keyplan: Drawing | None = None
    system: str = ""  # the scales views pick from; the paper's when empty
    order: str = ""  # disciplines first, in this order (``"TEM"``); then the UDS order

    def __post_init__(self):
        self.paper = paper(self.paper)
        self.system = self.system or self.paper.system

    # geometry of a page
    @property
    def _tb(self) -> float:
        return min(TITLE_BLOCK_MM, self.paper.width_mm * 0.16)

    @property
    def area(self) -> Box:
        """The drawing area of a sheet: inside the border, left of the title block."""
        x, y, w, h = self.paper.border
        return (x + 6, y + 6, w - self._tb - 12, h - 12)

    def split(self, box: Box | None = None, cols: int = 1, rows: int = 1, gap: float = 10.0,
              notes: bool = False) -> list[Box]:  # fmt: skip
        """``box`` (the drawing area when None, less the sheet notes column with ``notes``)
        cut into ``cols`` × ``rows`` boxes, left to right, top to bottom."""
        x, y, w, h = box or self.area
        if notes and box is None:
            w -= NOTES_MM + gap
        cw, rh = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
        return [(x + c * (cw + gap), y + r * (rh + gap), cw, rh)
                for r in range(rows) for c in range(cols)]  # fmt: skip

    def notes_box(self) -> Box:
        x, y, w, h = self.area
        return (x + w - NOTES_MM, y, NOTES_MM, h)

    # the set
    def ordered(self) -> list[Sheet]:
        """Every sheet in set order: the cover, the index, then by discipline and number."""
        given = {s.number: s for s in self.sheets}
        out = []
        if self.cover:
            out.append(given.pop(self.cover_number, Sheet(self.cover_number, "Cover sheet")))
        if self.index_number:
            out.append(
                given.pop(self.index_number, None) or Sheet(self.index_number, "Sheet index")
            )
        rest = list(given.values())

        def key(s: Sheet):
            try:
                n = parse_number(s.number)
            except SheetError:
                return (2, 0, (s.number,))
            first = self.order.find(n.discipline)
            return (0, first, n.order) if first >= 0 else (1, 0, n.order)

        return out + sorted(rest, key=key)

    def index_rows(self) -> list[tuple[str, ...]]:
        rows = []
        latest = self.revisions[-1].name if self.revisions else ""
        for s in self.ordered():
            revs = s.revisions or tuple(r.name for r in self.revisions)
            rows.append((s.number, s.title, revs[-1] if revs else latest))
        return rows

    def index_table(self, size: float = 2.2) -> Table:
        cols = [Column("Sheet", 22), Column("Sheet title", 86), Column("Rev", 12, "middle")]
        return Table("Sheet index", cols, self.index_rows(), size)

    def pages(self) -> list[Drawing]:
        """Every sheet as a page, in set order, numbered n of N."""
        sheets = self.ordered()
        return [self._page(s, i + 1, len(sheets)) for i, s in enumerate(sheets)]

    def _page(self, sheet: Sheet, n: int, total: int) -> Drawing:
        p = self.paper
        styles: dict[str, Style] = {}
        d = Drawing(view=(0, 0, p.width_mm, p.height_mm), units="mm", stroke=0.25, font=2.5,
                    title=f"{sheet.number} {sheet.title}", styles=styles,
                    layers=standard_layers(),
                    desc=f"{self.project.name}: sheet {n} of {total}.")  # fmt: skip
        d.layers["frame"] = Layer(7, label="Frame and title block", locked=True)
        d.add(*self._border())
        d.add(*self._title_block(sheet, n, total))
        if n == 1 and self.cover:
            d.add(*self._cover(sheet, styles))
            return d
        if sheet.number == self.index_number:
            x, y, _, h = self.area
            t = self.index_table()
            for part in t.split(h):
                d.add(*part.draw(x, y))
                x += part.width + 10
        for v in sheet.views:
            for name, lay in v.drawing.layers.items():  # the view's layers, as it declared them
                d.layers.setdefault(name, lay)
            items, s, box = v.place(self.system, styles, self.min_line_mm)
            d.add(Group(tuple(items), title=v.title, clip=box if v.crop else None))
            if v.title:
                bx, by, _, bh = v.box
                d.add(*view_title(bx, by + bh - View.TITLE_MM + 2, v.title, v.number,
                                  sheet.number, s, v.drawing.units, v.graphic_scale))  # fmt: skip
        nx, ny, nw, _ = self.notes_box()
        if sheet.notes:
            shapes, h = notes_block(sheet.notes_title, sheet.notes, nx, ny, nw - 4)
            d.add(*shapes)
            ny += h + 6
        if sheet.legend:
            d.add(*sheet.legend.draw(nx, ny, nw))
        for table, tx, ty in sheet.tables:
            d.add(*table.draw(tx, ty))
        d.add(*sheet.items)
        return d

    def _border(self) -> list:
        p = self.paper
        x, y, w, h = p.border
        out: list = [Rect(x, y, w, h, stroke=INK, width=0.7, layer="frame")]
        # zone references along the border (ISO 5457): numbers across, letters down
        cols = max(4, round(w / 100) // 2 * 2)
        rows = max(4, round(h / 100) // 2 * 2)
        for i in range(cols + 1):
            xx = x + w * i / cols
            out += [Line(xx, y, xx, y - 3, stroke=INK, width=0.35, layer="frame"),
                    Line(xx, y + h, xx, y + h + 3, stroke=INK, width=0.35,
                         layer="frame")]  # fmt: skip
            if i < cols:
                label = str(cols - i)
                cx = x + w * (i + 0.5) / cols
                out += [Text(cx, y - 2.6, label, 2.0, color=INK, layer="frame"),
                        Text(cx, y + h + 2.6, label, 2.0, color=INK, layer="frame")]  # fmt: skip
        for j in range(rows + 1):
            yy = y + h * j / rows
            out += [Line(x, yy, x - 3, yy, stroke=INK, width=0.35, layer="frame"),
                    Line(x + w, yy, x + w + 3, yy, stroke=INK, width=0.35,
                         layer="frame")]  # fmt: skip
            if j < rows:
                label = "ABCDEFGHJKLMNP"[rows - 1 - j]
                cy = y + h * (j + 0.5) / rows
                out += [Text(x - 2.6, cy, label, 2.0, color=INK, layer="frame"),
                        Text(x + w + 2.6, cy, label, 2.0, color=INK, layer="frame")]  # fmt: skip
        return out

    def _title_block(self, sheet: Sheet, n: int, total: int) -> list:
        """The title block down the right edge, top to bottom: designer, stamps, project,
        revisions, management, sheet title and sheet number."""
        pr = self.project
        bx, by, bw, bh = self.paper.border
        w = self._tb
        x = bx + bw - w
        y0, y1 = by, by + bh
        tb = "frame"
        out: list = [Line(x, y0, x, y1, stroke=INK, width=0.7, layer=tb)]
        pad = 2.5
        tw = w - 2 * pad
        y = y0

        def rule(yy: float, weight: float = 0.35):
            out.append(Line(x, yy, x + w, yy, stroke=INK, width=weight, layer=tb))

        def label(text: str, yy: float):
            out.append(Text(x + pad, yy, text.upper(), 1.8, color=MUTED, anchor="start",
                            layer=tb))  # fmt: skip

        def lines(text: str, yy: float, size: float, bold_w: float | None = None) -> float:
            for part in text.split("\n"):
                for ln in wrap(part, size, tw) or [""]:
                    out.append(Text(x + pad, yy, ln, size, color=INK, anchor="start", layer=tb))
                    yy += size * 1.3
            return yy

        # designer identification
        label("Designer", y + 3.5)
        y = lines(pr.firm, y + 7.5, 3.2)
        y = lines(pr.firm_address, y + 0.5, 1.9) + 1.5
        rule(y)
        # professional stamps, side by side
        stamp_h = min(40.0, w * 0.45)
        sw = w / max(1, len(pr.stamps))
        for i, name in enumerate(pr.stamps):
            sx = x + i * sw
            if i:
                out.append(Line(sx, y, sx, y + stamp_h, stroke=INK, width=0.25, layer=tb))
            out.append(Text(sx + sw / 2, y + 3.5, f"{name} STAMP", 1.8, color=MUTED, layer=tb))
            out.append(Circle(sx + sw / 2, y + stamp_h / 2 + 2, min(sw, stamp_h) * 0.36,
                              stroke="#c3c2b7", width=0.18, dash=True, layer=tb))  # fmt: skip
        y += stamp_h
        rule(y)
        # project identification
        label("Project", y + 3.5)
        y = lines(pr.name, y + 7.5, 3.0)
        if pr.client:
            y = lines(pr.client, y + 0.5, 2.0)
        if pr.address:
            y = lines(pr.address, y, 1.9)
        y += 1.5
        rule(y)
        # issue and revisions
        label("Revisions", y + 3.5)
        y += 6.0
        cols = (8.0, 17.0, tw - 25.0)
        for k, head in enumerate(("REV", "DATE", "DESCRIPTION")):
            out.append(Text(x + pad + sum(cols[:k]), y + 1.2, head, 1.8, color=MUTED,
                            anchor="start", layer=tb))  # fmt: skip
        y += 2.5
        wanted = set(sheet.revisions) if sheet.revisions else None
        shown = [r for r in self.revisions if wanted is None or r.name in wanted]
        slots = max(6, len(shown))
        for i in range(slots):
            out.append(Line(x + pad, y + 3.6, x + w - pad, y + 3.6, stroke="#c3c2b7", width=0.13,
                            layer=tb))  # fmt: skip
            if i < len(shown):
                r = shown[i]
                for k, text in enumerate((r.name, r.issued, r.note)):
                    width_k = cols[k] - 1
                    txt = (
                        text
                        if text_width(text, 1.8) <= width_k
                        else wrap(text, 1.8, width_k)[0] + "…"
                    )
                    out.append(Text(x + pad + sum(cols[:k]), y + 2.4, txt, 1.8, color=INK,
                                    anchor="start", layer=tb))  # fmt: skip
            y += 3.6
        y += 1.5
        rule(y)
        # issue status
        y = lines(pr.issue.upper(), y + 4.5, 2.6) + 0.5
        rule(y)
        # management
        fields_ = [("Project no.", pr.number), ("Date", pr.date), ("Drawn", pr.drawn),
                   ("Checked", pr.checked), ("Approved", pr.approved)]  # fmt: skip
        half = w / 2
        for i, (k, v) in enumerate(fields_):
            cx = x + (i % 2) * half
            cy = y + (i // 2) * 7.0
            out.append(Text(cx + pad, cy + 2.6, k.upper(), 1.8, color=MUTED, anchor="start",
                            layer=tb))  # fmt: skip
            out.append(Text(cx + pad, cy + 5.6, v, 2.0, color=INK, anchor="start", layer=tb))
        y += 7.0 * math.ceil(len(fields_) / 2) + 1
        rule(y)
        # the sheet number at the bottom, its title above it
        num_h = 26.0
        ttl_top = y1 - num_h - 22.0
        if pr.notice:
            ny = ttl_top - 2.0
            for ln in reversed(wrap(pr.notice, 1.8, tw)):
                out.append(Text(x + pad, ny, ln, 1.8, color=MUTED, anchor="start", layer=tb))
                ny -= 2.35
        if self.keyplan is not None:
            kp_h = min(45.0, ttl_top - y - 20)
            if kp_h > 15:
                kb = (x + pad, ttl_top - kp_h - 14, tw, kp_h)
                out.append(Text(x + pad, kb[1] - 2, "KEY PLAN", 1.8, color=MUTED,
                                anchor="start", layer=tb))  # fmt: skip
                kv = View(self.keyplan, kb, "NTS")
                items, _, _ = kv.place("metric", {})
                out += [replace(it, layer=tb) if hasattr(it, "layer") else it for it in items]
        rule(ttl_top, 0.5)
        label("Sheet title", ttl_top + 3.5)
        yy = ttl_top + 8.0
        for ln in wrap(sheet.title.upper(), 2.8, tw)[:4]:
            out.append(Text(x + pad, yy, ln, 2.8, color=INK, anchor="start", layer=tb))
            yy += 3.6
        rule(y1 - num_h, 0.5)
        label("Sheet number", y1 - num_h + 3.5)
        out.append(Text(x + w / 2, y1 - num_h + 13.5, sheet.number, 9.0, color=INK, layer=tb))
        out.append(Text(x + w / 2, y1 - 3.5, f"SHEET {n} OF {total}", 2.0, color=INK,
                        layer=tb))  # fmt: skip
        return out

    def _cover(self, sheet: Sheet, styles: dict[str, Style]) -> list:
        pr = self.project
        x, y, w, _ = self.area
        out: list = [
            Text(x + 10, y + 30, pr.name.upper(), 12.0, color=INK, anchor="start"),
            Text(x + 10, y + 44, pr.division.upper(), 6.0, color=INK, anchor="start"),
            Text(x + 10, y + 54, pr.client, 4.0, color=MUTED, anchor="start"),
            Text(x + 10, y + 61, pr.address, 3.2, color=MUTED, anchor="start"),
            Text(x + 10, y + 74, f"{pr.issue.upper()} · {pr.date}", 4.0, color=INK,
                 anchor="start"),
            Line(x + 10, y + 80, x + w * 0.55, y + 80, stroke=INK, width=0.7),
            Text(x + 10, y + 88, f"PROJECT NO. {pr.number}", 3.2, color=INK, anchor="start"),
            Text(x + 10, y + 95, pr.firm, 3.2, color=INK, anchor="start"),
        ]  # fmt: skip
        for v in sheet.views:  # a rendering, a location map or a key plan
            items, s, box = v.place(self.system, styles, self.min_line_mm)
            out.append(Group(tuple(items), title=v.title, clip=box if v.crop else None))
            if v.title:
                bx, by, _, bh = v.box
                out += view_title(bx, by + bh - View.TITLE_MM + 2, v.title, v.number,
                                  sheet.number, s, v.drawing.units, v.graphic_scale)  # fmt: skip
        t = self.index_table(2.4)
        tx = x + w - t.width - 4
        out += t.draw(tx, y + 110)
        if sheet.notes:
            shapes, _ = notes_block(sheet.notes_title, sheet.notes, x + 10, y + 110,
                                    min(260.0, tx - x - 30))  # fmt: skip
            out += shapes
        out += sheet.items
        return out

    # checks
    def check(self, pages: list[Drawing] | None = None) -> list[Problem]:
        """What would be wrong on paper: sheet numbers that aren't UDS numbers, repeated or
        given out of order; views whose drawing doesn't fit their box at their scale; text
        smaller than ``min_text_mm`` and lines thinner than ``min_line_mm`` at print size."""
        out: list[Problem] = []
        seen: set[str] = set()
        for s in self.sheets:
            if s.number in seen:
                out.append(Problem(s.number, "numbering", f"Sheet {s.number} is in the set "
                                   "twice."))  # fmt: skip
            seen.add(s.number)
            try:
                parse_number(s.number)
            except SheetError as e:
                out.append(Problem(s.number, "numbering", str(e)))
            for v in s.views:
                try:
                    sc = v.resolved(self.system)
                except SheetError as e:
                    out.append(Problem(s.number, "scale", f"{v.title or 'A view'}: {e}"))
                    continue
                if sc.nts:
                    continue
                _, _, fw, fh = v.frame()
                _, _, w, h = v.box
                room = h - (View.TITLE_MM if v.title else 0)
                if sc.paper(fw) > w + 0.5 or sc.paper(fh) > room + 0.5:
                    out.append(Problem(s.number, "scale", f"{v.title or 'A view'} at {sc.label} "
                                       f"is {sc.paper(fw):.0f} × {sc.paper(fh):.0f} mm, more "
                                       f"than its {w:.0f} × {room:.0f} mm box."))  # fmt: skip
        if pages is None:
            try:
                pages = self.pages()
            except SheetError:  # a view that can't be drawn: reported above
                pages = []
        for page in pages:
            number = page.title.split(" ", 1)[0]
            small, thin = 0, 0
            smallest, thinnest = math.inf, math.inf
            for it, t, _ in page.walk():
                k = t.scale_factor
                if isinstance(it, Text) and it.text.strip():
                    size = it.size * k
                    if size < self.min_text_mm - 1e-6:
                        small += 1
                        smallest = min(smallest, size)
                elif isinstance(it, (Line, Polyline, Rect, Polygon, Circle, Arc)):
                    s = page.style(it)
                    if s.stroke is None:
                        continue
                    wdt = (s.width if s.width is not None else page.stroke) * k
                    if 0 < wdt < self.min_line_mm - 1e-6:
                        thin += 1
                        thinnest = min(thinnest, wdt)
            if small:
                out.append(Problem(number, "text", f"{small} texts smaller than "
                                   f"{self.min_text_mm:g} mm at print size, the smallest "
                                   f"{smallest:.2f} mm."))  # fmt: skip
            if thin:
                out.append(Problem(number, "lines", f"{thin} lines thinner than "
                                   f"{self.min_line_mm:g} mm at print size, the thinnest "
                                   f"{thinnest:.3f} mm."))  # fmt: skip
        return out

    def pdf(self, pages: list[Drawing] | None = None) -> bytes:
        """The set as one PDF, a page a sheet at its paper size, layers switchable across it.
        Needs ``ictdesigntools[pdf]``."""
        from .pdf import pdf_pages

        return pdf_pages(pages if pages is not None else self.pages(),
                         title=f"{self.project.name} · {self.project.division}")  # fmt: skip
