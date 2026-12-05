"""Cable tray fill for communications (control and signal) cables.

Two rule sets can be selected:

* ``nec``: NEC 392.22(A) for multiconductor control and/or signal cables only. The sum of
  the cable cross-sectional areas may not exceed 50% of the tray's interior cross-section
  for ladder and ventilated trays, or 40% for solid-bottom trays. Wire mesh (basket) trays
  are open-bottomed and are given the 50% limit here; the code text names ladder and
  ventilated trough trays, so the UI says to confirm this with the authority having
  jurisdiction. A depth of 6 in is
  used for the area when the tray's usable depth is greater than 6 in.
* ``tia``: TIA-569 / BICSI design practice, as described in secondary sources: a 50% maximum
  fill, a 25% target for the initial installation (so cables can be added later), and the
  same 6 in depth limit. Published figures vary between sources and editions (some give 40%
  as the ceiling), so the limits live in one place here and the UI says to verify them.

NEC Table 392.22(A), the power-cable fill table, is deliberately not included.

The cable load is the sum of the cable weights in lb per linear foot of tray, compared with a
load rating the user gives or a typical one for the tray type. Ratings depend on the
manufacturer, material and support span, so the defaults are only a starting point.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..cabling.cables import (
    NAME_PREFIX,
    CableLine,
    Compartment,
    FillError,
    clean_name,
    lines_spec,
    merge_lines,
    parse_groups,
    rows_from_lines,
)

# Inside widths and usable depths, inches. Keys are what appears in URLs.
TRAY_WIDTHS = ("6", "9", "12", "18", "24", "30", "36")
TRAY_DEPTHS = ("3", "4", "5", "6", "8")
DEPTH_CAP = 6.0  # inches; deeper trays are calculated as if 6 in deep


@dataclass(frozen=True, slots=True)
class TrayType:
    label: str
    nec_fraction: float  # NEC 392.22(A) limit for control/signal cables
    load: float  # typical working load rating, lb/ft
    load_basis: str  # what the typical rating assumes


NEMA_12A = "typical, NEMA VE 1 class 12A at a 12 ft support span"
TRAY_TYPES = {
    "ladder": TrayType("Ladder", 0.50, 50.0, NEMA_12A),
    "basket": TrayType("Basket", 0.50, 30.0, "typical for small wire baskets at a 5 ft span"),
    "solid": TrayType("Solid", 0.40, 50.0, NEMA_12A),
}
LOAD_KEYWORD = "load"
MAX_LOAD = 1000.0  # lb/ft

# Tray types that have been retired, and the type their old URLs now redirect to.
RETIRED_TRAY_TYPES = {"ventilated": "basket"}


@dataclass(frozen=True, slots=True)
class Standard:
    label: str
    reference: str
    target: float | None = None  # recommended initial fill, as a fraction
    fixed_max: float | None = None  # overrides the per-tray-type limit when set

    def max_fraction(self, tray_slug: str) -> float:
        return self.fixed_max or TRAY_TYPES[tray_slug].nec_fraction


STANDARDS = {
    "nec": Standard(
        "NEC 392.22(A)",
        "NEC 392.22(A), multiconductor control and/or signal cables only: 50% of the interior "
        "cross-section for ladder trays, 40% for solid-bottom trays, using at most 6 in of depth. "
        "Basket (wire mesh) trays are given the 50% open-tray limit; confirm this with the "
        "authority having jurisdiction.",
    ),
    "tia": Standard(
        "TIA-569 / BICSI practice",
        "TIA-569 / BICSI design practice: 50% maximum fill, a 25% target for the initial "
        "installation, and at most 6 in of cable depth.",
        target=0.25,
        fixed_max=0.50,
    ),
}


# --- lanes -------------------------------------------------------------------------------------

LANE_KEYWORD = "lane"
MAX_LANES = 8
MIN_LANE_WIDTH = 1.0  # inches
REST = "rest"  # a lane that takes whatever width the other lanes leave


@dataclass(frozen=True, slots=True)
class LaneInput:
    width: float | None  # inches; None takes the remaining width
    lines: list[CableLine]
    name: str = ""


@dataclass(frozen=True, slots=True)
class TrayInput:
    """What a tray URL describes: one or more lanes, left to right, each with its cables."""

    lanes: list[LaneInput]
    load: float | None = None  # tray load rating given in the URL, lb/ft

    @property
    def plain(self) -> bool:
        """A single lane taking the whole tray, which needs no lane headers in the URL."""
        return len(self.lanes) == 1 and self.lanes[0].width is None

    @property
    def spec(self) -> str:
        cables = self._cables_spec()
        return f"{load_segment(self.load)}/{cables}" if self.load is not None else cables

    def _cables_spec(self) -> str:
        if self.plain:
            return lines_spec(self.lanes[0].lines)
        parts = []
        for lane in self.lanes:
            head = f"{LANE_KEYWORD}:{REST if lane.width is None else f'{lane.width:g}'}"
            parts.append(f"{head}:{NAME_PREFIX}{lane.name}" if lane.name else head)
            if lane.lines:
                parts.append(lines_spec(lane.lines))
        return "/".join(parts)

    def form_groups(self) -> list[dict]:
        return [
            {
                "header": {
                    "lane_name": lane.name,
                    "lane": "" if lane.width is None else f"{lane.width:g}",
                },
                "rows": rows_from_lines(lane.lines),
            }
            for lane in self.lanes
        ]


def lane_segment(header: dict[str, str]) -> str:
    """Path segment for a submitted lane form group."""
    segment = f"{LANE_KEYWORD}:{header.get('lane', '').strip() or REST}"
    name = clean_name(header.get("lane_name", ""))
    return f"{segment}:{NAME_PREFIX}{name}" if name else segment


def load_segment(load: float) -> str:
    return f"{LOAD_KEYWORD}:{load:g}"


def parse_load(text: str) -> float:
    try:
        load = float(text)
    except ValueError:
        raise FillError(f"“{text}” is not a valid tray load rating in lb/ft.") from None
    if not (math.isfinite(load) and 0 < load <= MAX_LOAD):
        raise FillError(f"The tray load rating must be more than 0 and at most {MAX_LOAD:g} lb/ft.")
    return load


def parse_input(spec: str) -> TrayInput:
    """Read a tray path spec: an optional ``load:<lb/ft>`` segment, then the lanes and cables."""
    load = None
    head, _, rest = spec.strip().strip("/").partition("/")
    if head.lower().startswith(f"{LOAD_KEYWORD}:"):
        load = parse_load(head.split(":", 1)[1])
        spec = rest
    groups = parse_groups(spec, LANE_KEYWORD)
    first, rest = groups[0], groups[1:]
    lanes = [LaneInput(None, first.lines)] if first.lines or not rest else []
    for group in rest:
        name = ""
        values = []
        for part in group.header or ():
            if part.lower().startswith(NAME_PREFIX):
                name = clean_name(part[len(NAME_PREFIX) :])
            else:
                values.append(part)
        text = (values[0] if values else "").lower()
        if text in ("", REST):
            lanes.append(LaneInput(None, group.lines, name))
            continue
        try:
            width = float(text)
        except ValueError:
            raise FillError(f"“{text}” is not a valid lane width in inches.") from None
        if not (math.isfinite(width) and width >= MIN_LANE_WIDTH):
            raise FillError(f"A lane must be at least {MIN_LANE_WIDTH:g} inch wide.")
        lanes.append(LaneInput(width, group.lines, name))
    if len(lanes) > MAX_LANES:
        raise FillError(f"Use at most {MAX_LANES} lanes.")
    return TrayInput(lanes, load)


def resolve_lane_widths(lanes: Sequence[LaneInput], tray_width: float) -> tuple[list[float], float]:
    """Width of each lane in inches, and the tray width left unused."""
    fixed = sum(lane.width for lane in lanes if lane.width is not None)
    open_lanes = sum(1 for lane in lanes if lane.width is None)
    if open_lanes > 1:
        raise FillError("Only one lane can take the remaining width; give the others a width.")
    if fixed > tray_width + 1e-9:
        raise FillError(
            f"The lanes add up to {fixed:g} in, which is wider than the {tray_width:g} in tray."
        )
    if open_lanes:
        leftover = tray_width - fixed
        if leftover < MIN_LANE_WIDTH - 1e-9:
            raise FillError(
                f"The other lanes leave only {max(leftover, 0):g} in for the remaining lane "
                f"(at least {MIN_LANE_WIDTH:g} in is needed)."
            )
        return [leftover if lane.width is None else lane.width for lane in lanes], 0.0
    return [lane.width for lane in lanes], tray_width - fixed


@dataclass(frozen=True, slots=True)
class TrayFillResult:
    standard_slug: str
    standard_label: str
    reference: str
    tray_slug: str
    tray_label: str
    width: str
    depth: str
    width_in: float
    depth_in: float
    calc_depth: float
    tray_area: float  # usable cross-section of the lanes, sq in
    lines: list[CableLine]  # every cable, merged by type
    lanes: list[Compartment]
    lane_widths: list[float]
    unused_width: float
    total_count: int
    total_area: float
    fill_pct: float
    limit_pct: float
    target_pct: float | None
    passes: bool  # every lane is within its limit
    within_target: bool | None
    max_area: float
    remaining_area: float
    min_width: str | None  # narrowest width at this depth and type that passes (one lane only)
    cable_weight: float  # lb per linear foot of tray, from the cables whose weight is known
    unweighted_count: int  # cables with no weight (custom cables without one)
    load_rating: float  # lb/ft
    load_basis: str  # "" when the user gave the rating, else what the typical one assumes

    @property
    def load_pct(self) -> float:
        return self.cable_weight / self.load_rating * 100

    @property
    def load_passes(self) -> bool:
        return self.cable_weight <= self.load_rating + 1e-9

    @property
    def load_default(self) -> bool:
        return bool(self.load_basis)

    @property
    def all_lines(self) -> list[CableLine]:
        return self.lines

    @property
    def subdivided(self) -> bool:
        """True when the tray is split into lanes (or part of it is left unused)."""
        return len(self.lanes) > 1 or self.unused_width > 1e-9

    @property
    def depth_capped(self) -> bool:
        return self.depth_in > self.calc_depth

    @property
    def bar_pct(self) -> float:
        return min(self.fill_pct, 100.0)

    @property
    def bar_passes(self) -> bool:
        return self.passes

    @property
    def container_area(self) -> float:
        return self.tray_area

    area_label = "Usable tray area"
    tool_name = "Cable tray calculator"

    @property
    def title(self) -> str:
        return f"{self.size_label} {self.tray_label.lower()} tray"

    @property
    def note(self) -> str:
        text = (
            f"{self.reference} Fill is the sum of the cable cross-sections divided by the "
            f'tray’s usable cross-section ({self.width}" × {self.calc_depth:g}"). Published '
            "TIA/BICSI figures vary between sources and editions, and cable diameters here are "
            "typical nominal values, so confirm both against the standard you are designing to, "
            "the manufacturer’s data and the code edition your jurisdiction has adopted. Cable "
            "weights are typical values per foot unless you enter your own; the cable load is "
            "compared with the tray’s working load rating, which depends on the manufacturer, "
            "material and support span, so check it against the manufacturer’s load/span table."
        )
        if self.subdivided:
            text += (
                " Each lane is checked on its own: its cable area against its width times the "
                "calculation depth, with the same limit. Lane dividers are treated as having "
                "no thickness."
            )
        return text

    @property
    def smallest_label(self) -> str:
        return f"Narrowest {self.tray_label.lower()} tray"

    @property
    def smallest_value(self) -> str:
        if self.min_width:
            return f'{self.min_width}" wide'
        return f'None up to {TRAY_WIDTHS[-1]}" wide'

    @property
    def size_label(self) -> str:
        return f'{self.width}" × {self.depth}"'


def parse_size(size: str) -> tuple[str, str]:
    """Split ``12x4`` into ("12", "4"), validating both against the supported sizes."""
    width, sep, depth = size.lower().partition("x")
    if not sep or width not in TRAY_WIDTHS or depth not in TRAY_DEPTHS:
        raise FillError(
            f"“{size}” is not a supported tray size; use WIDTHxDEPTH, e.g. 12x4 "
            f"(widths {', '.join(TRAY_WIDTHS)}; depths {', '.join(TRAY_DEPTHS)})."
        )
    return width, depth


def _area(width: float, depth: float) -> float:
    return width * min(depth, DEPTH_CAP)


def calculate_lanes(
    standard_slug: str,
    tray_slug: str,
    size: str,
    lanes: Sequence[LaneInput],
    load: float | None = None,
) -> TrayFillResult:
    standard = STANDARDS.get(standard_slug)
    if standard is None:
        raise FillError(f"“{standard_slug}” is not a supported standard (use nec or tia).")
    tray = TRAY_TYPES.get(tray_slug)
    if tray is None:
        raise FillError(f"“{tray_slug}” is not a supported tray type.")
    width, depth = parse_size(size)
    if not any(lane.lines for lane in lanes):
        raise FillError("Add at least one cable.")

    limit = standard.max_fraction(tray_slug)
    widths, unused = resolve_lane_widths(lanes, float(width))
    calc_depth = min(float(depth), DEPTH_CAP)
    compartments = [
        Compartment(
            label=lane.name or f"Lane {i}",
            detail=f'{w:g}" wide'
            + (" (remaining width)" if lane.width is None and len(lanes) > 1 else ""),  # fmt: skip
            lines=list(lane.lines),
            container_area=w * calc_depth,
            limit_pct=limit * 100,
            target_pct=standard.target * 100 if standard.target else None,
            kind="lane",
            inner=w,
        )
        for i, (lane, w) in enumerate(zip(lanes, widths, strict=True), 1)
    ]
    merged, _ = merge_lines([c.lines for c in compartments])
    cable_area = sum(line.area_total for line in merged)
    area = sum(c.container_area for c in compartments)
    fill = cable_area / area

    min_width = None
    if len(lanes) == 1 and unused == 0:
        for candidate in TRAY_WIDTHS:
            if cable_area / _area(float(candidate), float(depth)) <= limit + 1e-9:
                min_width = candidate
                break

    return TrayFillResult(
        standard_slug=standard_slug,
        standard_label=standard.label,
        reference=standard.reference,
        tray_slug=tray_slug,
        tray_label=tray.label,
        width=width,
        depth=depth,
        width_in=float(width),
        depth_in=float(depth),
        calc_depth=calc_depth,
        tray_area=area,
        lines=merged,
        lanes=compartments,
        lane_widths=widths,
        unused_width=unused,
        total_count=sum(line.count for line in merged),
        total_area=cable_area,
        fill_pct=fill * 100,
        limit_pct=limit * 100,
        target_pct=standard.target * 100 if standard.target else None,
        passes=all(c.passes for c in compartments),
        within_target=(all(c.within_target for c in compartments) if standard.target else None),
        max_area=area * limit,
        remaining_area=area * limit - cable_area,
        min_width=min_width,
        cable_weight=sum(line.weight_total or 0.0 for line in merged),
        unweighted_count=sum(line.count for line in merged if line.weight is None),
        load_rating=tray.load if load is None else load,
        load_basis=tray.load_basis if load is None else "",
    )


def calculate(
    standard_slug: str,
    tray_slug: str,
    size: str,
    lines: Sequence[CableLine],
    load: float | None = None,
) -> TrayFillResult:
    """Fill for the whole tray as a single lane."""
    return calculate_lanes(standard_slug, tray_slug, size, [LaneInput(None, list(lines))], load)
