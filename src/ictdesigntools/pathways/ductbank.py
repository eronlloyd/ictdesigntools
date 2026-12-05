"""Concrete-encased duct bank layout.

A duct bank is a grid of conduits (rows from the top, columns from the left) set in a concrete
envelope, optionally reinforced. Each column is as wide as its largest conduit and each row as
tall as its largest, with ``spacing`` inches of concrete between conduit walls and ``cover``
inches from the outer conduits to the envelope's faces.

A layout is written in a URL as path segments, e.g.
``/pvc40/4,4,4/4,4,-/spacing:3/cover:3/rebar:perimeter:4:12:2/ties:3:24``: one segment per row
of trade sizes ("-" for an empty position), then options that fall back to defaults.
"""

import math
from dataclasses import dataclass, field

from ..cabling.cables import (
    CableLine,
    FillError,
    build_spec,
    lines_spec,
    parse_cables,
    rows_from_lines,
)
from .conduit import fill_limit

# Trade size (decimal inches, used in URLs) -> display label and outside diameter (in). Duct
# bank conduits share the iron-pipe-size outside diameters (ASTM F512, NEMA TC 2 and TC 6/8).
SIZES = {
    "1": ("1", 1.315),
    "1.25": ("1-1/4", 1.660),
    "1.5": ("1-1/2", 1.900),
    "2": ("2", 2.375),
    "2.5": ("2-1/2", 2.875),
    "3": ("3", 3.500),
    "3.5": ("3-1/2", 4.000),
    "4": ("4", 4.500),
    "5": ("5", 5.563),
    "6": ("6", 6.625),
}
EMPTY = "-"


@dataclass(frozen=True, slots=True)
class DuctType:
    label: str
    walls: dict[str, float] | None = None  # trade size -> wall thickness (in)
    sdr: float | None = None  # or a wall of OD / SDR


# Wall thicknesses are nominal and only used to draw the bore.
_SCH40 = {"1": 0.133, "1.25": 0.140, "1.5": 0.145, "2": 0.154, "2.5": 0.203, "3": 0.216,
          "3.5": 0.226, "4": 0.237, "5": 0.258, "6": 0.280}  # fmt: skip
_SCH80 = {"1": 0.179, "1.25": 0.191, "1.5": 0.200, "2": 0.218, "2.5": 0.276, "3": 0.300,
          "3.5": 0.318, "4": 0.337, "5": 0.375, "6": 0.432}  # fmt: skip

DUCT_TYPES = {
    "pvc40": DuctType("PVC Schedule 40", walls=_SCH40),
    "pvc80": DuctType("PVC Schedule 80", walls=_SCH80),
    "eb20": DuctType("PVC Type EB-20 (encased burial)", sdr=53),
    "db120": DuctType("PVC Type DB-120 (direct burial)", sdr=29),
    "rmc": DuctType("Rigid metal conduit (RMC)", walls=_SCH40),
}


@dataclass(frozen=True, slots=True)
class BarSize:
    diameter: float  # in
    weight: float  # lb/ft


# ASTM A615 deformed bars
BARS = {
    "3": BarSize(0.375, 0.376),
    "4": BarSize(0.500, 0.668),
    "5": BarSize(0.625, 1.043),
    "6": BarSize(0.750, 1.502),
}
REBAR_LAYOUTS = {
    "none": "No reinforcement",
    "corners": "A bar in each corner",
    "perimeter": "Bars around the perimeter",
}

DEFAULT_SPACING = 3.0  # in, concrete between conduits
DEFAULT_COVER = 3.0  # in, concrete outside the outer conduits
DEFAULT_BAR, DEFAULT_BAR_SPACING, DEFAULT_BAR_COVER = "4", 12.0, 2.0
DEFAULT_TIE, DEFAULT_TIE_SPACING = "3", 24.0
MAX_ROWS = MAX_COLUMNS = 8
TIE_HOOKS = 2 * 6  # in of tie length for the two hooks of a closed tie (about 6 in each)
PER = 100.0  # quantities are given per this many feet of duct bank
DEFAULT_MIN_DEPTH = 24.0  # in, grade to the top of the envelope; set by the owner's standard
MAX_DEPTH = 240.0


@dataclass(frozen=True, slots=True)
class Rebar:
    layout: str  # a key of REBAR_LAYOUTS
    bar: str = DEFAULT_BAR
    max_spacing: float = DEFAULT_BAR_SPACING  # in, between longitudinal bars (perimeter)
    clear_cover: float = DEFAULT_BAR_COVER  # in, envelope face to bar
    tie: str | None = None  # bar size of the closed ties around the longitudinal bars
    tie_spacing: float = DEFAULT_TIE_SPACING  # in, along the duct bank

    @property
    def segments(self) -> list[str]:
        if self.layout == "none":
            return []
        parts = [f"rebar:{self.layout}:{self.bar}:{self.max_spacing:g}:{self.clear_cover:g}"]
        if self.tie:
            parts.append(f"ties:{self.tie}:{self.tie_spacing:g}")
        return parts


NO_REBAR = Rebar("none")


@dataclass(frozen=True, slots=True)
class DuctBankInput:
    duct: str
    rows: tuple[tuple[str, ...], ...]  # trade sizes, EMPTY for no conduit
    spacing: float = DEFAULT_SPACING
    cover: float = DEFAULT_COVER
    rebar: Rebar = NO_REBAR
    depth: float | None = None  # in, finished grade to the top of the envelope
    min_depth: float = DEFAULT_MIN_DEPTH
    cables: tuple[tuple[str, tuple[CableLine, ...]], ...] = ()  # (position, cables in it)

    @property
    def spec(self) -> str:
        parts = [",".join(row) for row in self.rows]
        if self.spacing != DEFAULT_SPACING:
            parts.append(f"spacing:{self.spacing:g}")
        if self.cover != DEFAULT_COVER:
            parts.append(f"cover:{self.cover:g}")
        parts += self.rebar.segments
        if self.depth is not None:
            parts.append(f"depth:{self.depth:g}")
            if self.min_depth != DEFAULT_MIN_DEPTH:
                parts.append(f"mindepth:{self.min_depth:g}")
        for position, lines in self.cables:
            parts.append(f"cables:{position}:" + lines_spec(lines).replace("/", ","))
        return "/".join(parts)

    @property
    def columns(self) -> int:
        return len(self.rows[0])


def _number(text: str, what: str, low: float, high: float) -> float:
    try:
        value = float(text)
    except ValueError:
        raise FillError(f"“{text}” is not a valid {what}.") from None
    if not (math.isfinite(value) and low <= value <= high):
        raise FillError(f"The {what} must be between {low:g} and {high:g} inches.")
    return value


def _bar(text: str, what: str) -> str:
    bar = text.strip().lstrip("#")
    if bar not in BARS:
        raise FillError(f"“{text}” is not a supported {what}; use #{', #'.join(BARS)}.")
    return bar


def parse_row(text: str) -> tuple[str, ...]:
    cells = []
    for raw in text.split(","):
        cell = raw.strip()
        if cell in ("", EMPTY):
            cells.append(EMPTY)
            continue
        try:
            key = f"{float(cell):g}"
        except ValueError:
            key = cell
        if key not in SIZES:
            raise FillError(
                f"“{cell}” is not a supported trade size; use one of {', '.join(SIZES)} "
                f"or {EMPTY} for an empty position."
            )
        cells.append(key)
    return tuple(cells)


def parse_input(duct: str, spec: str) -> DuctBankInput:
    if duct not in DUCT_TYPES:
        raise FillError(f"“{duct}” is not a supported conduit type.")
    rows: list[tuple[str, ...]] = []
    spacing, cover = DEFAULT_SPACING, DEFAULT_COVER
    layout, bar, bar_spacing, bar_cover = (
        "none",
        DEFAULT_BAR,
        DEFAULT_BAR_SPACING,
        DEFAULT_BAR_COVER,
    )
    tie, tie_spacing = None, DEFAULT_TIE_SPACING
    depth, min_depth = None, DEFAULT_MIN_DEPTH
    cables: dict[str, tuple[CableLine, ...]] = {}
    for segment in (s.strip() for s in spec.strip().strip("/").split("/")):
        if not segment:
            continue
        name, sep, rest = segment.partition(":")
        name = name.lower()
        if not sep:
            rows.append(parse_row(segment))
        elif name == "spacing":
            spacing = _number(rest, "spacing between conduits", 1, 24)
        elif name == "cover":
            cover = _number(rest, "concrete cover", 1, 24)
        elif name == "rebar":
            parts = rest.split(":")
            layout = parts[0].lower()
            if layout not in REBAR_LAYOUTS:
                raise FillError(
                    f"“{parts[0]}” is not a rebar layout; use {', '.join(REBAR_LAYOUTS)}."
                )
            if len(parts) > 4:
                raise FillError("Too many values in the rebar segment.")
            if len(parts) > 1 and parts[1]:
                bar = _bar(parts[1], "bar size")
            if len(parts) > 2 and parts[2]:
                bar_spacing = _number(parts[2], "maximum bar spacing", 4, 48)
            if len(parts) > 3 and parts[3]:
                bar_cover = _number(parts[3], "rebar clear cover", 0.75, 12)
        elif name == "ties":
            parts = rest.split(":")
            if len(parts) > 2:
                raise FillError("Too many values in the ties segment.")
            tie = _bar(parts[0], "tie size")
            if len(parts) > 1 and parts[1]:
                tie_spacing = _number(parts[1], "tie spacing", 4, 120)
        elif name == "depth":
            depth = _number(rest, "burial depth", 0, MAX_DEPTH)
        elif name == "mindepth":
            min_depth = _number(rest, "minimum burial depth", 0, MAX_DEPTH)
        elif name == "cables":
            position, _, items = rest.partition(":")
            position = position.strip().upper()
            if not items:
                raise FillError(f"List the cables for {position}, e.g. cables:A1:cat6:12.")
            if position in cables:
                raise FillError(f"{position} is listed twice; put all its cables in one segment.")
            cables[position] = tuple(parse_cables(items.replace(",", "/")))
        else:
            raise FillError(f"“{segment}” is not understood.")
    if not rows:
        raise FillError("Add at least one row of conduits.")
    if len(rows) > MAX_ROWS:
        raise FillError(f"Use at most {MAX_ROWS} rows.")
    width = max(len(row) for row in rows)
    if width > MAX_COLUMNS:
        raise FillError(f"Use at most {MAX_COLUMNS} columns.")
    rows = [row + (EMPTY,) * (width - len(row)) for row in rows]
    if all(cell == EMPTY for row in rows for cell in row):
        raise FillError("Add at least one conduit.")
    if tie and layout == "none":
        raise FillError("Ties need longitudinal bars to tie; choose a rebar layout.")
    rebar = Rebar(layout, bar, bar_spacing, bar_cover, tie, tie_spacing)
    names = {position_name(r, c) for r, row in enumerate(rows) for c, s in enumerate(row)
             if s != EMPTY}  # fmt: skip
    for position in cables:
        if position not in names:
            raise FillError(f"There is no conduit at {position} to put cables in.")
    order = sorted(cables, key=lambda p: (p[0], int(p[1:]) if p[1:].isdigit() else 0))
    return DuctBankInput(duct, tuple(rows), spacing, cover, rebar, depth, min_depth,
                         tuple((p, cables[p]) for p in order))  # fmt: skip


def position_name(row: int, column: int) -> str:
    """Rows A, B, … from the top; columns 1, 2, … from the left."""
    return f"{chr(ord('A') + row)}{column + 1}"


# --- calculation -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PlacedDuct:
    row: int
    column: int
    size: str
    label: str
    cx: float  # in, from the envelope's left face
    cy: float  # in, from the envelope's top face
    outer: float  # OD
    inner: float  # nominal ID, for drawing

    @property
    def name(self) -> str:
        """Position as rows A, B, … from the top and columns 1, 2, … from the left."""
        return position_name(self.row, self.column)


@dataclass(frozen=True, slots=True)
class DuctFill:
    """Cables in one conduit of the bank, against NEC Chapter 9 Table 1."""

    duct: PlacedDuct
    lines: tuple[CableLine, ...]

    @property
    def count(self) -> int:
        return sum(line.count for line in self.lines)

    @property
    def bore_area(self) -> float:
        return math.pi / 4 * self.duct.inner**2

    @property
    def cable_area(self) -> float:
        return sum(line.area_total for line in self.lines)

    @property
    def fill_pct(self) -> float:
        return self.cable_area / self.bore_area * 100

    @property
    def limit_pct(self) -> float:
        return fill_limit(self.count) * 100

    @property
    def passes(self) -> bool:
        return self.fill_pct <= self.limit_pct + 1e-7

    @property
    def contents(self) -> str:
        return ", ".join(f"{line.label} × {line.count}" for line in self.lines)


@dataclass(frozen=True, slots=True)
class PlacedBar:
    x: float
    y: float


@dataclass(frozen=True)
class DuctBankResult:
    inp: DuctBankInput
    duct_label: str
    ducts: list[PlacedDuct]
    column_widths: list[float]
    row_heights: list[float]
    width: float  # in, envelope
    height: float
    bars: list[PlacedBar] = field(default_factory=list)
    bar: BarSize | None = None
    clashes: list[str] = field(default_factory=list)  # bars too close to a conduit
    widest_bar_gap: float = 0.0  # in, largest centre-to-centre distance between adjacent bars
    fills: list[DuctFill] = field(default_factory=list)

    tool_name = "Duct bank designer"

    @property
    def title(self) -> str:
        return f"{len(self.ducts)}-way duct bank, {self.duct_label}"

    @property
    def gross_area(self) -> float:
        return self.width * self.height

    @property
    def duct_area(self) -> float:
        return sum(math.pi / 4 * d.outer**2 for d in self.ducts)

    @property
    def concrete_area(self) -> float:
        """Net concrete cross-section, sq in (envelope less the conduits)."""
        return self.gross_area - self.duct_area

    @property
    def concrete_cy(self) -> float:
        """Cubic yards of concrete per PER feet."""
        return self.concrete_area / 144 * PER / 27

    @property
    def bar_length(self) -> float:
        """Feet of longitudinal bar per PER feet (laps not included)."""
        return len(self.bars) * PER

    @property
    def bar_weight(self) -> float:
        return self.bar_length * self.bar.weight if self.bar else 0.0

    @property
    def tie(self) -> BarSize | None:
        return BARS[self.inp.rebar.tie] if self.inp.rebar.tie and self.bars else None

    @property
    def tie_count(self) -> int:
        """Ties per PER feet."""
        return math.floor(PER * 12 / self.inp.rebar.tie_spacing) + 1 if self.tie else 0

    @property
    def tie_length(self) -> float:
        """Length of one closed tie (in): around the bars, plus hooks."""
        if not self.tie:
            return 0.0
        xs = [b.x for b in self.bars]
        ys = [b.y for b in self.bars]
        # the tie wraps the outside of the bars
        span = self.bar.diameter + self.tie.diameter  # type: ignore[union-attr]
        return 2 * ((max(xs) - min(xs) + span) + (max(ys) - min(ys) + span)) + TIE_HOOKS

    @property
    def tie_weight(self) -> float:
        return self.tie_count * self.tie_length / 12 * self.tie.weight if self.tie else 0.0

    @property
    def counts(self) -> list[tuple[str, int]]:
        """Conduits of each size, largest first."""
        tally: dict[str, int] = {}
        for d in self.ducts:
            tally[d.size] = tally.get(d.size, 0) + 1
        return sorted(tally.items(), key=lambda kv: -float(kv[0]))

    @property
    def spacing_ok(self) -> bool:
        return self.widest_bar_gap <= self.inp.rebar.max_spacing + 1e-9

    @property
    def fill_passes(self) -> bool:
        return all(f.passes for f in self.fills)

    @property
    def rebar_passes(self) -> bool:
        return not self.clashes and self.spacing_ok

    @property
    def depth_passes(self) -> bool:
        return self.inp.depth is None or self.inp.depth >= self.inp.min_depth - 1e-9

    @property
    def passes(self) -> bool:
        return self.rebar_passes and self.fill_passes and self.depth_passes

    @property
    def checked(self) -> bool:
        """True when there is anything to pass or fail: bars, cables or a burial depth."""
        return bool(self.bars or self.fills or self.inp.depth is not None)

    @property
    def issues(self) -> list[str]:
        out = []
        if self.clashes:
            out.append(f"Bars too close to {', '.join(self.clashes)}")
        if self.bars and not self.spacing_ok:
            out.append("Bars too far apart")
        over = [f.duct.name for f in self.fills if not f.passes]
        if over:
            out.append(f"Overfilled: {', '.join(over)}")
        if not self.depth_passes:
            out.append(f"Shallower than the {self.inp.min_depth:g} in minimum")
        return out

    @property
    def status(self) -> str:
        return "Meets the checks" if self.passes else "; ".join(self.issues)

    @property
    def slug(self) -> str:
        return f"duct-bank-{len(self.ducts)}-way-{self.inp.duct}"

    @property
    def trench_depth(self) -> float | None:
        """Grade to the bottom of the envelope (in)."""
        return None if self.inp.depth is None else self.inp.depth + self.height

    @property
    def excavation_cy(self) -> float:
        """Per PER feet, for a trench as wide as the envelope with vertical sides."""
        return (self.trench_depth or 0) * self.width / 144 * PER / 27

    @property
    def backfill_cy(self) -> float:
        """Per PER feet, above the envelope."""
        return (self.inp.depth or 0) * self.width / 144 * PER / 27


def _wall(duct: DuctType, size: str, outer: float) -> float:
    if duct.walls:
        return duct.walls[size]
    return outer / (duct.sdr or 40)


def _pick(start: float, end: float, gaps: list[float], max_gap: float) -> list[float]:
    """Bar positions along one face: both ends, plus as few of ``gaps`` (the centre lines
    between conduits, where a bar is clear of them) as keep bars at most max_gap apart."""
    if end - start < 1e-9:
        return [start]
    chosen, pos = [start], start
    candidates = sorted(g for g in gaps if start + 1e-9 < g < end - 1e-9) + [end]
    while pos < end - 1e-9:
        reach = [c for c in candidates if pos < c <= pos + max_gap + 1e-9]
        pos = reach[-1] if reach else next(c for c in candidates if c > pos)
        chosen.append(pos)
    return chosen


def calculate(inp: DuctBankInput) -> DuctBankResult:
    duct = DUCT_TYPES[inp.duct]
    rows, cols = len(inp.rows), inp.columns
    od = {size: SIZES[size][1] for size in SIZES}
    column_widths = [
        max((od[inp.rows[r][c]] for r in range(rows) if inp.rows[r][c] != EMPTY), default=0.0)
        for c in range(cols)
    ]
    row_heights = [max((od[s] for s in row if s != EMPTY), default=0.0) for row in inp.rows]
    # Empty columns or rows take up no room (nor their spacing).
    used_cols = [c for c in range(cols) if column_widths[c] > 0]
    used_rows = [r for r in range(rows) if row_heights[r] > 0]

    def centres(sizes: list[float], used: list[int]) -> dict[int, float]:
        pos, out = inp.cover, {}
        for i in used:
            out[i] = pos + sizes[i] / 2
            pos += sizes[i] + inp.spacing
        return out

    xs, ys = centres(column_widths, used_cols), centres(row_heights, used_rows)
    width = 2 * inp.cover + sum(column_widths) + inp.spacing * (len(used_cols) - 1)
    height = 2 * inp.cover + sum(row_heights) + inp.spacing * (len(used_rows) - 1)
    ducts = [
        PlacedDuct(r, c, size, SIZES[size][0], xs[c], ys[r], od[size],
                   od[size] - 2 * _wall(duct, size, od[size]))
        for r, row in enumerate(inp.rows)
        for c, size in enumerate(row)
        if size != EMPTY
    ]  # fmt: skip

    bars: list[PlacedBar] = []
    bar = clashes = None
    rebar = inp.rebar
    if rebar.layout != "none":
        bar = BARS[rebar.bar]
        inset = (
            rebar.clear_cover + (BARS[rebar.tie].diameter if rebar.tie else 0) + bar.diameter / 2
        )
        left, right, top, bottom = inset, width - inset, inset, height - inset
        if right <= left or bottom <= top:
            raise FillError("The rebar cover leaves no room for bars; reduce it or add cover.")
        if rebar.layout == "corners":
            points = [(left, top), (right, top), (left, bottom), (right, bottom)]
        else:
            col_gaps = [(xs[a] + column_widths[a] / 2 + xs[b] - column_widths[b] / 2) / 2
                        for a, b in zip(used_cols, used_cols[1:], strict=False)]  # fmt: skip
            row_gaps = [(ys[a] + row_heights[a] / 2 + ys[b] - row_heights[b] / 2) / 2
                        for a, b in zip(used_rows, used_rows[1:], strict=False)]  # fmt: skip
            across = _pick(left, right, col_gaps, rebar.max_spacing)
            down = _pick(top, bottom, row_gaps, rebar.max_spacing)[1:-1]
            points = [(x, top) for x in across] + [(x, bottom) for x in across]
            points += [(left, y) for y in down] + [(right, y) for y in down]
        bars = [PlacedBar(x, y) for x, y in points]
    clashes = []
    if bar:
        for d in ducts:
            for b in bars:
                gap = math.hypot(b.x - d.cx, b.y - d.cy) - d.outer / 2 - bar.diameter / 2
                if gap < 1.0 - 1e-9:  # less than an inch of concrete between bar and conduit
                    clashes.append(d.name)
                    break
    widest = 0.0
    if bar and rebar.layout == "perimeter":
        widest = max(max(b - a for a, b in zip(seq, seq[1:], strict=False)) if len(seq) > 1 else 0
                     for seq in (across, [top, *down, bottom]))  # fmt: skip
    by_name = {d.name: d for d in ducts}
    fills = [DuctFill(by_name[p], lines) for p, lines in inp.cables]
    return DuctBankResult(inp, duct.label, ducts, column_widths, row_heights, width, height,
                          bars, bar, clashes, widest, fills)  # fmt: skip


# --- form ----------------------------------------------------------------------------------------

DEFAULT_ROWS = (("4", "4", "4"), ("4", "4", "4"))
DEFAULT_INPUT = DuctBankInput("pvc40", DEFAULT_ROWS, rebar=Rebar("perimeter", tie=DEFAULT_TIE))


def form_spec(get) -> str:
    """Path spec from the submitted form (a QueryDict): the grid's ``cell`` values in rows of
    ``cols``, then the options."""
    try:
        rows = int(get.get("rows", "1"))
        cols = int(get.get("cols", "1"))
    except ValueError:
        raise FillError("Choose the number of rows and columns.") from None
    if not (1 <= rows <= MAX_ROWS and 1 <= cols <= MAX_COLUMNS):
        raise FillError(f"Use 1 to {MAX_ROWS} rows and 1 to {MAX_COLUMNS} columns.")
    cells = [c.strip() or EMPTY for c in get.getlist("cell")]
    cells += [EMPTY] * (rows * cols - len(cells))
    parts = [",".join(cells[r * cols : (r + 1) * cols]) for r in range(rows)]
    for name in ("spacing", "cover"):
        value = get.get(name, "").strip()
        if value:
            parts.append(f"{name}:{value}")
    layout = get.get("rebar", "none").strip().lower()
    if layout != "none":
        values = [get.get(k, "").strip() for k in ("bar", "bar_spacing", "bar_cover")]
        parts.append(":".join(["rebar", layout, *values]).rstrip(":"))
        tie = get.get("tie", "").strip()
        if tie:
            parts.append(":".join(["ties", tie, get.get("tie_spacing", "").strip()]).rstrip(":"))
    depth = get.get("depth", "").strip()
    if depth:
        parts.append(f"depth:{depth}")
        min_depth = get.get("mindepth", "").strip()
        if min_depth:
            parts.append(f"mindepth:{min_depth}")
    by_position: dict[str, list[dict]] = {}
    for row in cable_rows(get):
        by_position.setdefault(row["pos"], []).append(row)
    for position, rows_ in by_position.items():
        spec = build_spec(rows_)
        if spec:
            parts.append(f"cables:{position}:" + spec.replace("/", ","))
    return "/".join(parts)


def cable_rows(get) -> list[dict]:
    """The submitted cable rows: position, cable type, custom OD and count."""
    columns = [get.getlist(k) for k in ("cab_pos", "cable", "od", "count")]
    n = len(columns[0])
    columns = [c + [""] * (n - len(c)) for c in columns]
    return [
        {"pos": pos.strip().upper(), "cable": cable, "od": od, "count": count}
        for pos, cable, od, count in zip(*columns, strict=True)
    ]


def _cable_form_rows(inp: DuctBankInput) -> list[dict]:
    rows = [
        {"pos": position, **row} for position, lines in inp.cables for row in rows_from_lines(lines)
    ]
    return rows


def form_values(inp: DuctBankInput) -> dict:
    r = inp.rebar
    return {
        "duct": inp.duct,
        "rows": len(inp.rows),
        "cols": inp.columns,
        "grid": [list(row) for row in inp.rows],
        "spacing": "" if inp.spacing == DEFAULT_SPACING else f"{inp.spacing:g}",
        "cover": "" if inp.cover == DEFAULT_COVER else f"{inp.cover:g}",
        "rebar": r.layout,
        "bar": r.bar,
        "bar_spacing": f"{r.max_spacing:g}",
        "bar_cover": f"{r.clear_cover:g}",
        "tie": r.tie or "",
        "tie_spacing": f"{r.tie_spacing:g}",
        "depth": "" if inp.depth is None else f"{inp.depth:g}",
        "mindepth": "" if inp.min_depth == DEFAULT_MIN_DEPTH else f"{inp.min_depth:g}",
        "cables": _cable_form_rows(inp),
        "positions": [
            position_name(r_, c)
            for r_, row in enumerate(inp.rows)
            for c, size in enumerate(row)
            if size != EMPTY
        ],  # fmt: skip
    }


def raw_form_values(get) -> dict:
    """The submitted form as it was typed, to show again with an error."""
    values = form_values(DEFAULT_INPUT)
    try:
        rows = max(1, min(int(get.get("rows", "1")), MAX_ROWS))
        cols = max(1, min(int(get.get("cols", "1")), MAX_COLUMNS))
    except ValueError:
        return values
    cells = [c.strip() or EMPTY for c in get.getlist("cell")]
    cells += [EMPTY] * (rows * cols - len(cells))
    skip = ("rows", "cols", "grid", "cables", "positions")
    values.update({key: get.get(key, "").strip() for key in values if key not in skip})
    grid = [cells[r * cols : (r + 1) * cols] for r in range(rows)]
    values.update(rows=rows, cols=cols, grid=grid, cables=cable_rows(get),
                  positions=[position_name(r, c) for r in range(rows) for c in range(cols)
                             if grid[r][c] != EMPTY])  # fmt: skip
    return values
