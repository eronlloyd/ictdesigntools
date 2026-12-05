"""Concrete-encased duct bank layout.

A duct bank is a grid of conduits (rows from the top, columns from the left) set in a concrete
envelope, optionally reinforced. Each column is as wide as its largest conduit and each row as
tall as its largest, with ``spacing_mm`` of concrete between conduit walls and ``cover_mm`` from
the outer conduits to the envelope's faces.

Dimensions are in mm, quantities in m, m³ and kg. Conduit sizes are metric designators (see
``sizes``) and bar sizes are ASTM A615M soft-metric designations ("13" is #4). Conduit
dimensions and bar sizes are published in inches and are converted when this module loads.
"""

import math
from dataclasses import dataclass, field

from ..cabling.cables import CableLine, FillError
from ..units import in_to_mm, lb_per_ft_to_kg_per_m
from .conduit import fill_limit
from .sizes import TRADE_SIZES

# Outside diameters, published in inches. Duct bank conduits share the iron-pipe-size outside
# diameters (ASTM F512, NEMA TC 2 and TC 6/8).
_OD_IN = {27: 1.315, 35: 1.660, 41: 1.900, 53: 2.375, 63: 2.875, 78: 3.500, 91: 4.000,
          103: 4.500, 129: 5.563, 155: 6.625}  # fmt: skip
OUTSIDE_DIAMETERS_MM = {size: in_to_mm(od) for size, od in _OD_IN.items()}
SIZES = tuple(OUTSIDE_DIAMETERS_MM)  # metric designators


@dataclass(frozen=True, slots=True)
class DuctType:
    label: str
    walls_mm: dict[int, float] | None = None  # metric designator -> wall thickness
    sdr: float | None = None  # or a wall of OD / SDR


def _walls(*inches: float) -> dict[int, float]:
    return {size: in_to_mm(w) for size, w in zip(SIZES, inches, strict=True)}


# Wall thicknesses are nominal (published in inches) and only used to draw the bore.
_SCH40 = _walls(0.133, 0.140, 0.145, 0.154, 0.203, 0.216, 0.226, 0.237, 0.258, 0.280)
_SCH80 = _walls(0.179, 0.191, 0.200, 0.218, 0.276, 0.300, 0.318, 0.337, 0.375, 0.432)

DUCT_TYPES = {
    "pvc40": DuctType("PVC Schedule 40", walls_mm=_SCH40),
    "pvc80": DuctType("PVC Schedule 80", walls_mm=_SCH80),
    "eb20": DuctType("PVC Type EB-20 (encased burial)", sdr=53),
    "db120": DuctType("PVC Type DB-120 (direct burial)", sdr=29),
    "rmc": DuctType("Rigid metal conduit (RMC)", walls_mm=_SCH40),
}


@dataclass(frozen=True, slots=True)
class BarSize:
    imperial: str  # inch-pound designation, "4" for #4
    diameter_mm: float
    weight_kg_per_m: float


def _bar(imperial: str, diameter_in: float, weight_lb_per_ft: float) -> BarSize:
    return BarSize(imperial, in_to_mm(diameter_in), lb_per_ft_to_kg_per_m(weight_lb_per_ft))


# ASTM A615 deformed bars, keyed by soft-metric designation (A615M).
BARS = {
    "10": _bar("3", 0.375, 0.376),
    "13": _bar("4", 0.500, 0.668),
    "16": _bar("5", 0.625, 1.043),
    "19": _bar("6", 0.750, 1.502),
}
REBAR_LAYOUTS = {
    "none": "No reinforcement",
    "corners": "A bar in each corner",
    "perimeter": "Bars around the perimeter",
}

DEFAULT_SPACING_MM = in_to_mm(3.0)  # concrete between conduits
DEFAULT_COVER_MM = in_to_mm(3.0)  # concrete outside the outer conduits
DEFAULT_BAR, DEFAULT_BAR_SPACING_MM, DEFAULT_BAR_COVER_MM = "13", in_to_mm(12.0), in_to_mm(2.0)
DEFAULT_TIE, DEFAULT_TIE_SPACING_MM = "10", in_to_mm(24.0)
MAX_ROWS = MAX_COLUMNS = 8
TIE_HOOKS_MM = in_to_mm(2 * 6)  # tie length for the two hooks of a closed tie (about 6 in each)
MIN_BAR_CLEARANCE_MM = in_to_mm(1.0)  # concrete between a bar and a conduit
DEFAULT_MIN_DEPTH_MM = in_to_mm(24.0)  # grade to the top of the envelope; owner's standard


@dataclass(frozen=True, slots=True)
class DepthRequirement:
    label: str
    min_depth_mm: float
    source: str


# Least cover, measured here from finished grade to the top of the concrete envelope (NEC 300.5
# measures to the top of the raceway, which the envelope's cover makes deeper, so this errs
# safe). NEC Table 300.5 covers power circuits; communications duct banks follow the owner's or
# utility's standard, and NEC values are a floor. Check the edition adopted locally.
DEPTH_REQUIREMENTS = {
    "nec-rmc": DepthRequirement(
        "NEC 300.5, rigid or intermediate metal conduit", in_to_mm(6.0),
        "NEC Table 300.5, column 2, all locations not otherwise listed",
    ),
    "nec-nonmetallic": DepthRequirement(
        "NEC 300.5, nonmetallic raceway", in_to_mm(18.0),
        "NEC Table 300.5, column 3 (nonmetallic raceways listed for direct burial), all "
        "locations not otherwise listed",
    ),
    "nec-roadway": DepthRequirement(
        "NEC 300.5, under a street, road, driveway or parking lot", in_to_mm(24.0),
        "NEC Table 300.5, every column, under streets, highways, roads, alleys, driveways and "
        "parking lots",
    ),
    "owner": DepthRequirement(
        "Owner's or utility standard (typical)", DEFAULT_MIN_DEPTH_MM,
        "A typical owner's or utility standard for communications duct banks; use the project's",
    ),
}  # fmt: skip
MAX_DEPTH_MM = in_to_mm(240.0)
SPACING_RANGE_MM = (in_to_mm(1), in_to_mm(24))  # spacing and cover
BAR_SPACING_RANGE_MM = (in_to_mm(4), in_to_mm(48))
BAR_COVER_RANGE_MM = (in_to_mm(0.75), in_to_mm(12))
TIE_SPACING_RANGE_MM = (in_to_mm(4), in_to_mm(120))


def _check(value: float, what: str, low: float, high: float) -> None:
    if not (math.isfinite(value) and low - 1e-9 <= value <= high + 1e-9):
        raise FillError(f"The {what} must be between {low:g} and {high:g} mm.")


@dataclass(frozen=True, slots=True)
class Rebar:
    layout: str  # a key of REBAR_LAYOUTS
    bar: str = DEFAULT_BAR  # a key of BARS
    max_spacing_mm: float = DEFAULT_BAR_SPACING_MM  # between longitudinal bars (perimeter)
    clear_cover_mm: float = DEFAULT_BAR_COVER_MM  # envelope face to bar
    tie: str | None = None  # bar size of the closed ties around the longitudinal bars
    tie_spacing_mm: float = DEFAULT_TIE_SPACING_MM  # along the duct bank

    def __post_init__(self):
        if self.layout not in REBAR_LAYOUTS:
            raise FillError(
                f"“{self.layout}” is not a rebar layout; use {', '.join(REBAR_LAYOUTS)}."
            )
        for size, what in ((self.bar, "bar size"), (self.tie, "tie size")):
            if size is not None and size not in BARS:
                raise FillError(f"“{size}” is not a supported {what}; use {', '.join(BARS)}.")
        _check(self.max_spacing_mm, "maximum bar spacing", *BAR_SPACING_RANGE_MM)
        _check(self.clear_cover_mm, "rebar clear cover", *BAR_COVER_RANGE_MM)
        _check(self.tie_spacing_mm, "tie spacing", *TIE_SPACING_RANGE_MM)
        if self.tie and self.layout == "none":
            raise FillError("Ties need longitudinal bars to tie; choose a rebar layout.")


NO_REBAR = Rebar("none")


def position_name(row: int, column: int) -> str:
    """Rows A, B, … from the top; columns 1, 2, … from the left."""
    return f"{chr(ord('A') + row)}{column + 1}"


@dataclass(frozen=True, slots=True)
class DuctBankInput:
    duct: str  # a key of DUCT_TYPES
    rows: tuple[tuple[int | None, ...], ...]  # metric designators, None for no conduit
    spacing_mm: float = DEFAULT_SPACING_MM
    cover_mm: float = DEFAULT_COVER_MM
    rebar: Rebar = NO_REBAR
    depth_mm: float | None = None  # finished grade to the top of the envelope
    min_depth_mm: float = DEFAULT_MIN_DEPTH_MM  # used when depth_requirement is None
    cables: tuple[tuple[str, tuple[CableLine, ...]], ...] = ()  # (position, cables in it)
    depth_requirement: str | None = None  # a key of DEPTH_REQUIREMENTS; None: min_depth_mm

    @property
    def required_depth_mm(self) -> float:
        if self.depth_requirement is None:
            return self.min_depth_mm
        return DEPTH_REQUIREMENTS[self.depth_requirement].min_depth_mm

    @property
    def depth_source(self) -> str:
        """Where the required depth comes from, for the result and exports."""
        if self.depth_requirement is None:
            return "As entered"
        return DEPTH_REQUIREMENTS[self.depth_requirement].source

    def __post_init__(self):
        if self.duct not in DUCT_TYPES:
            raise FillError(f"“{self.duct}” is not a supported conduit type.")
        if not self.rows:
            raise FillError("Add at least one row of conduits.")
        if len(self.rows) > MAX_ROWS:
            raise FillError(f"Use at most {MAX_ROWS} rows.")
        if len({len(row) for row in self.rows}) != 1:
            raise FillError("Every row needs the same number of positions.")
        if self.columns > MAX_COLUMNS:
            raise FillError(f"Use at most {MAX_COLUMNS} columns.")
        for row in self.rows:
            for size in row:
                if size is not None and size not in OUTSIDE_DIAMETERS_MM:
                    raise FillError(f"“{size}” is not a supported metric designator.")
        if all(size is None for row in self.rows for size in row):
            raise FillError("Add at least one conduit.")
        _check(self.spacing_mm, "spacing between conduits", *SPACING_RANGE_MM)
        _check(self.cover_mm, "concrete cover", *SPACING_RANGE_MM)
        if self.depth_mm is not None:
            _check(self.depth_mm, "burial depth", 0, MAX_DEPTH_MM)
        _check(self.min_depth_mm, "minimum burial depth", 0, MAX_DEPTH_MM)
        if self.depth_requirement is not None and self.depth_requirement not in DEPTH_REQUIREMENTS:
            raise FillError(
                f"“{self.depth_requirement}” is not a depth requirement; use "
                f"{', '.join(DEPTH_REQUIREMENTS)}."
            )
        names = {position_name(r, c) for r, row in enumerate(self.rows)
                 for c, s in enumerate(row) if s is not None}  # fmt: skip
        seen = set()
        for position, _ in self.cables:
            if position in seen:
                raise FillError(f"{position} is listed twice; put all its cables in one list.")
            seen.add(position)
            if position not in names:
                raise FillError(f"There is no conduit at {position} to put cables in.")

    @property
    def columns(self) -> int:
        return len(self.rows[0])


# --- calculation -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PlacedDuct:
    row: int
    column: int
    size: int  # metric designator
    cx_mm: float  # from the envelope's left face
    cy_mm: float  # from the envelope's top face
    outer_mm: float  # OD
    inner_mm: float  # nominal ID, for drawing

    @property
    def name(self) -> str:
        """Position as rows A, B, … from the top and columns 1, 2, … from the left."""
        return position_name(self.row, self.column)

    @property
    def trade_size(self) -> str:
        return TRADE_SIZES[self.size].trade


@dataclass(frozen=True, slots=True)
class DuctFill:
    """Cables in one conduit of the bank, against NEC Chapter 9 Table 1."""

    duct: PlacedDuct
    lines: tuple[CableLine, ...]

    @property
    def count(self) -> int:
        return sum(line.count for line in self.lines)

    @property
    def bore_area_mm2(self) -> float:
        return math.pi / 4 * self.duct.inner_mm**2

    @property
    def cable_area_mm2(self) -> float:
        return sum(line.area_total_mm2 for line in self.lines)

    @property
    def fill_pct(self) -> float:
        return self.cable_area_mm2 / self.bore_area_mm2 * 100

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
    x_mm: float
    y_mm: float


@dataclass(frozen=True)
class DuctBankResult:
    inp: DuctBankInput
    duct_label: str
    ducts: list[PlacedDuct]
    column_widths_mm: list[float]
    row_heights_mm: list[float]
    width_mm: float  # envelope
    height_mm: float
    bars: list[PlacedBar] = field(default_factory=list)
    bar: BarSize | None = None
    clashes: list[str] = field(default_factory=list)  # bars too close to a conduit
    widest_bar_gap_mm: float = 0.0  # largest centre-to-centre distance between adjacent bars
    fills: list[DuctFill] = field(default_factory=list)

    @property
    def gross_area_mm2(self) -> float:
        return self.width_mm * self.height_mm

    @property
    def duct_area_mm2(self) -> float:
        return sum(math.pi / 4 * d.outer_mm**2 for d in self.ducts)

    @property
    def concrete_area_mm2(self) -> float:
        """Net concrete cross-section (envelope less the conduits)."""
        return self.gross_area_mm2 - self.duct_area_mm2

    def concrete_m3(self, length_m: float) -> float:
        return self.concrete_area_mm2 / 1e6 * length_m

    def bar_length_m(self, length_m: float) -> float:
        """Longitudinal bar in ``length_m`` of duct bank (laps not included)."""
        return len(self.bars) * length_m

    def bar_kg(self, length_m: float) -> float:
        return self.bar_length_m(length_m) * self.bar.weight_kg_per_m if self.bar else 0.0

    @property
    def tie(self) -> BarSize | None:
        return BARS[self.inp.rebar.tie] if self.inp.rebar.tie and self.bars else None

    def tie_count(self, length_m: float) -> int:
        """Ties in ``length_m`` of duct bank, one at each end."""
        if not self.tie:
            return 0
        return math.floor(length_m * 1000 / self.inp.rebar.tie_spacing_mm + 1e-9) + 1

    @property
    def tie_length_mm(self) -> float:
        """Length of one closed tie: around the bars, plus hooks."""
        if not self.tie:
            return 0.0
        xs = [b.x_mm for b in self.bars]
        ys = [b.y_mm for b in self.bars]
        # the tie wraps the outside of the bars
        span = self.bar.diameter_mm + self.tie.diameter_mm  # type: ignore[union-attr]
        return 2 * ((max(xs) - min(xs) + span) + (max(ys) - min(ys) + span)) + TIE_HOOKS_MM

    def tie_kg(self, length_m: float) -> float:
        if not self.tie:
            return 0.0
        return self.tie_count(length_m) * self.tie_length_mm / 1000 * self.tie.weight_kg_per_m

    @property
    def counts(self) -> list[tuple[int, int]]:
        """Conduits of each size (metric designator), largest first."""
        tally: dict[int, int] = {}
        for d in self.ducts:
            tally[d.size] = tally.get(d.size, 0) + 1
        return sorted(tally.items(), key=lambda kv: -kv[0])

    @property
    def spacing_ok(self) -> bool:
        return self.widest_bar_gap_mm <= self.inp.rebar.max_spacing_mm + 1e-9

    @property
    def fill_passes(self) -> bool:
        return all(f.passes for f in self.fills)

    @property
    def rebar_passes(self) -> bool:
        return not self.clashes and self.spacing_ok

    @property
    def depth_passes(self) -> bool:
        return self.inp.depth_mm is None or self.inp.depth_mm >= self.inp.required_depth_mm - 1e-9

    @property
    def passes(self) -> bool:
        return self.rebar_passes and self.fill_passes and self.depth_passes

    @property
    def checked(self) -> bool:
        """True when there is anything to pass or fail: bars, cables or a burial depth."""
        return bool(self.bars or self.fills or self.inp.depth_mm is not None)

    @property
    def spares(self) -> list[str]:
        """Conduits with no cables, by position name (A1, A2, ...)."""
        used = {f.duct.name for f in self.fills}
        return [d.name for d in self.ducts if d.name not in used]

    @property
    def overfilled(self) -> list[str]:
        return [f.duct.name for f in self.fills if not f.passes]

    @property
    def trench_depth_mm(self) -> float | None:
        """Grade to the bottom of the envelope."""
        return None if self.inp.depth_mm is None else self.inp.depth_mm + self.height_mm

    def excavation_m3(self, length_m: float) -> float:
        """For a trench as wide as the envelope with vertical sides."""
        return (self.trench_depth_mm or 0) * self.width_mm / 1e6 * length_m

    def backfill_m3(self, length_m: float) -> float:
        """Above the envelope."""
        return (self.inp.depth_mm or 0) * self.width_mm / 1e6 * length_m


def _wall(duct: DuctType, size: int, outer: float) -> float:
    if duct.walls_mm:
        return duct.walls_mm[size]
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
    od = OUTSIDE_DIAMETERS_MM
    column_widths = [
        max((od[s] for r in range(rows) if (s := inp.rows[r][c]) is not None), default=0.0)
        for c in range(cols)
    ]
    row_heights = [max((od[s] for s in row if s is not None), default=0.0) for row in inp.rows]
    # Empty columns or rows take up no room (nor their spacing).
    used_cols = [c for c in range(cols) if column_widths[c] > 0]
    used_rows = [r for r in range(rows) if row_heights[r] > 0]

    def centres(sizes: list[float], used: list[int]) -> dict[int, float]:
        pos, out = inp.cover_mm, {}
        for i in used:
            out[i] = pos + sizes[i] / 2
            pos += sizes[i] + inp.spacing_mm
        return out

    xs, ys = centres(column_widths, used_cols), centres(row_heights, used_rows)
    width = 2 * inp.cover_mm + sum(column_widths) + inp.spacing_mm * (len(used_cols) - 1)
    height = 2 * inp.cover_mm + sum(row_heights) + inp.spacing_mm * (len(used_rows) - 1)
    ducts = [
        PlacedDuct(r, c, size, xs[c], ys[r], od[size], od[size] - 2 * _wall(duct, size, od[size]))
        for r, row in enumerate(inp.rows)
        for c, size in enumerate(row)
        if size is not None
    ]

    bars: list[PlacedBar] = []
    bar = clashes = None
    rebar = inp.rebar
    if rebar.layout != "none":
        bar = BARS[rebar.bar]
        inset = (rebar.clear_cover_mm + (BARS[rebar.tie].diameter_mm if rebar.tie else 0)
                 + bar.diameter_mm / 2)  # fmt: skip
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
            across = _pick(left, right, col_gaps, rebar.max_spacing_mm)
            down = _pick(top, bottom, row_gaps, rebar.max_spacing_mm)[1:-1]
            points = [(x, top) for x in across] + [(x, bottom) for x in across]
            points += [(left, y) for y in down] + [(right, y) for y in down]
        bars = [PlacedBar(x, y) for x, y in points]
    clashes = []
    if bar:
        for d in ducts:
            for b in bars:
                gap = (math.hypot(b.x_mm - d.cx_mm, b.y_mm - d.cy_mm) - d.outer_mm / 2
                       - bar.diameter_mm / 2)  # fmt: skip
                if gap < MIN_BAR_CLEARANCE_MM - 1e-9:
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
