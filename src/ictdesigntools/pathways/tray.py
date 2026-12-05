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

Dimensions are in mm, areas in mm² and loads in kg per metre of tray. Tray sizes and load
ratings are published in inches and lb/ft, and are converted exactly when this module loads.

The cable load is the sum of the cable weights per metre of tray, compared with a load rating
the user gives or a typical one for the tray type. Ratings depend on the
manufacturer, material and support span, so the defaults are only a starting point.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..cabling.cables import CableLine, Compartment, FillError, merge_lines
from ..units import in_to_mm, lb_per_ft_to_kg_per_m
from . import pull as pulling

# Nominal inside widths and usable depths, published in inches.
TRAY_WIDTHS_IN = (6, 9, 12, 18, 24, 30, 36)
TRAY_DEPTHS_IN = (3, 4, 5, 6, 8)
TRAY_WIDTHS_MM = tuple(in_to_mm(w) for w in TRAY_WIDTHS_IN)
TRAY_DEPTHS_MM = tuple(in_to_mm(d) for d in TRAY_DEPTHS_IN)
DEPTH_CAP_MM = in_to_mm(6.0)  # deeper trays are calculated as if 6 in deep
MAX_TRAY_WIDTH_MM = in_to_mm(48.0)
MAX_TRAY_DEPTH_MM = in_to_mm(12.0)


@dataclass(frozen=True, slots=True)
class TrayType:
    label: str
    nec_fraction: float  # NEC 392.22(A) limit for control/signal cables
    load_kg_per_m: float  # typical working load rating
    load_basis: str  # what the typical rating assumes


NEMA_12A = "typical, NEMA VE 1 class 12A at a 12 ft support span"
TRAY_TYPES = {
    "ladder": TrayType("Ladder", 0.50, lb_per_ft_to_kg_per_m(50.0), NEMA_12A),
    "basket": TrayType("Basket", 0.50, lb_per_ft_to_kg_per_m(30.0),
                       "typical for small wire baskets at a 5 ft span"),
    "solid": TrayType("Solid", 0.40, lb_per_ft_to_kg_per_m(50.0), NEMA_12A),
}  # fmt: skip
MAX_LOAD_KG_PER_M = lb_per_ft_to_kg_per_m(1000.0)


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

MAX_LANES = 8
MIN_LANE_WIDTH_MM = in_to_mm(1.0)


@dataclass(frozen=True, slots=True)
class LaneInput:
    width_mm: float | None  # None takes the remaining width
    lines: list[CableLine]
    name: str = ""


def resolve_lane_widths(lanes: Sequence[LaneInput],
                        tray_width_mm: float) -> tuple[list[float], float]:  # fmt: skip
    """Width of each lane, and the tray width left unused (mm)."""
    for lane in lanes:
        if lane.width_mm is not None and not (
            math.isfinite(lane.width_mm) and lane.width_mm >= MIN_LANE_WIDTH_MM - 1e-9
        ):
            raise FillError(f"A lane must be at least {MIN_LANE_WIDTH_MM:g} mm wide.")
    fixed = sum(lane.width_mm for lane in lanes if lane.width_mm is not None)
    open_lanes = sum(1 for lane in lanes if lane.width_mm is None)
    if open_lanes > 1:
        raise FillError("Only one lane can take the remaining width; give the others a width.")
    if fixed > tray_width_mm + 1e-9:
        raise FillError(
            f"The lanes add up to {fixed:g} mm, which is wider than the {tray_width_mm:g} mm tray."
        )
    if open_lanes:
        leftover = tray_width_mm - fixed
        if leftover < MIN_LANE_WIDTH_MM - 1e-9:
            raise FillError(
                f"The other lanes leave only {max(leftover, 0):g} mm for the remaining lane "
                f"(at least {MIN_LANE_WIDTH_MM:g} mm is needed)."
            )
        return [leftover if lane.width_mm is None else lane.width_mm for lane in lanes], 0.0
    return [lane.width_mm for lane in lanes], tray_width_mm - fixed  # type: ignore[misc]


@dataclass(frozen=True, slots=True)
class TrayFillResult:
    standard_slug: str
    standard_label: str
    reference: str
    tray_slug: str
    tray_label: str
    width_mm: float
    depth_mm: float
    calc_depth_mm: float
    tray_area_mm2: float  # usable cross-section of the lanes
    lines: list[CableLine]  # every cable, merged by type
    lanes: list[Compartment]
    lane_widths_mm: list[float]
    unused_width_mm: float
    total_count: int
    total_area_mm2: float
    fill_pct: float
    limit_pct: float
    target_pct: float | None
    passes: bool  # every lane is within its limit
    within_target: bool | None
    max_area_mm2: float
    remaining_area_mm2: float
    min_width_mm: float | None  # narrowest standard width at this depth that passes (one lane)
    cable_weight_kg_per_m: float  # per metre of tray, from the cables whose weight is known
    unweighted_count: int  # cables with no weight (custom cables without one)
    load_rating_kg_per_m: float
    load_basis: str  # "" when the user gave the rating, else what the typical one assumes
    pull: pulling.PullSummary | None = None  # pulling tension per lane, when a route was given

    @property
    def load_pct(self) -> float:
        return self.cable_weight_kg_per_m / self.load_rating_kg_per_m * 100

    @property
    def load_passes(self) -> bool:
        return self.cable_weight_kg_per_m <= self.load_rating_kg_per_m + 1e-9

    @property
    def load_default(self) -> bool:
        return bool(self.load_basis)

    @property
    def all_lines(self) -> list[CableLine]:
        return self.lines

    @property
    def subdivided(self) -> bool:
        """True when the tray is split into lanes (or part of it is left unused)."""
        return len(self.lanes) > 1 or self.unused_width_mm > 1e-9

    @property
    def depth_capped(self) -> bool:
        return self.depth_mm > self.calc_depth_mm + 1e-9

    @property
    def bar_pct(self) -> float:
        return min(self.fill_pct, 100.0)

    @property
    def bar_passes(self) -> bool:
        return self.passes

    @property
    def container_area_mm2(self) -> float:
        return self.tray_area_mm2


def _area(width_mm: float, depth_mm: float) -> float:
    return width_mm * min(depth_mm, DEPTH_CAP_MM)


def calculate_lanes(
    standard_slug: str,
    tray_slug: str,
    width_mm: float,
    depth_mm: float,
    lanes: Sequence[LaneInput],
    load_kg_per_m: float | None = None,
    run: pulling.Run | None = None,
) -> TrayFillResult:
    """Fill, cable load and, when ``run`` (the tray route) is given, the pull of each lane's
    cables along it."""
    standard = STANDARDS.get(standard_slug)
    if standard is None:
        raise FillError(f"“{standard_slug}” is not a supported standard (use nec or tia).")
    tray = TRAY_TYPES.get(tray_slug)
    if tray is None:
        raise FillError(f"“{tray_slug}” is not a supported tray type.")
    if not (math.isfinite(width_mm) and 0 < width_mm <= MAX_TRAY_WIDTH_MM + 1e-9):
        raise FillError(f"The tray width must be more than 0 and at most {MAX_TRAY_WIDTH_MM:g} mm.")
    if not (math.isfinite(depth_mm) and 0 < depth_mm <= MAX_TRAY_DEPTH_MM + 1e-9):
        raise FillError(f"The tray depth must be more than 0 and at most {MAX_TRAY_DEPTH_MM:g} mm.")
    if load_kg_per_m is not None and not (
        math.isfinite(load_kg_per_m) and 0 < load_kg_per_m <= MAX_LOAD_KG_PER_M + 1e-9
    ):
        raise FillError(
            f"The tray load rating must be more than 0 and at most {MAX_LOAD_KG_PER_M:g} kg/m."
        )
    if not lanes:
        raise FillError("Add at least one lane.")
    if len(lanes) > MAX_LANES:
        raise FillError(f"Use at most {MAX_LANES} lanes.")
    if not any(lane.lines for lane in lanes):
        raise FillError("Add at least one cable.")

    limit = standard.max_fraction(tray_slug)
    widths, unused = resolve_lane_widths(lanes, width_mm)
    calc_depth = min(depth_mm, DEPTH_CAP_MM)
    target = standard.target * 100 if standard.target else None
    compartments = [
        Compartment(
            label=lane.name or f"Lane {i}",
            lines=list(lane.lines),
            container_area_mm2=w * calc_depth,
            limit_pct=limit * 100,
            target_pct=target,
            kind="lane",
            inner_mm=w,
            remaining_width=lane.width_mm is None and len(lanes) > 1,
        )
        for i, (lane, w) in enumerate(zip(lanes, widths, strict=True), 1)
    ]
    merged, _ = merge_lines([c.lines for c in compartments])
    cable_area = sum(line.area_total_mm2 for line in merged)
    area = sum(c.container_area_mm2 for c in compartments)
    fill = cable_area / area

    min_width = None
    if len(lanes) == 1 and unused == 0:
        for candidate in TRAY_WIDTHS_MM:
            if cable_area / _area(candidate, depth_mm) <= limit + 1e-9:
                min_width = candidate
                break

    pulls = None
    if run is not None:
        groups = [(c.label, c.lines) for c in compartments if c.lines]
        pulls = pulling.PullSummary(run, [pulling.pull(label, ls, None, run)
                                          for label, ls in groups])  # fmt: skip
    return TrayFillResult(
        standard_slug=standard_slug,
        standard_label=standard.label,
        reference=standard.reference,
        tray_slug=tray_slug,
        tray_label=tray.label,
        width_mm=width_mm,
        depth_mm=depth_mm,
        calc_depth_mm=calc_depth,
        tray_area_mm2=area,
        lines=merged,
        lanes=compartments,
        lane_widths_mm=widths,
        unused_width_mm=unused,
        total_count=sum(line.count for line in merged),
        total_area_mm2=cable_area,
        fill_pct=fill * 100,
        limit_pct=limit * 100,
        target_pct=target,
        passes=all(c.passes for c in compartments),
        within_target=(all(c.within_target for c in compartments) if standard.target else None),
        max_area_mm2=area * limit,
        remaining_area_mm2=area * limit - cable_area,
        min_width_mm=min_width,
        cable_weight_kg_per_m=sum(line.weight_total_kg_per_m or 0.0 for line in merged),
        unweighted_count=sum(line.count for line in merged if line.weight_kg_per_m is None),
        load_rating_kg_per_m=tray.load_kg_per_m if load_kg_per_m is None else load_kg_per_m,
        load_basis=tray.load_basis if load_kg_per_m is None else "",
        pull=pulls,
    )


def calculate(
    standard_slug: str,
    tray_slug: str,
    width_mm: float,
    depth_mm: float,
    lines: Sequence[CableLine],
    load_kg_per_m: float | None = None,
    run: pulling.Run | None = None,
) -> TrayFillResult:
    """Fill for the whole tray as a single lane."""
    return calculate_lanes(standard_slug, tray_slug, width_mm, depth_mm,
                           [LaneInput(None, list(lines))], load_kg_per_m, run)  # fmt: skip
