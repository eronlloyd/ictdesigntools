"""Cables for the fill and pulling calculations: types, lines (a type and a count) and the
spaces they are checked in.

Values are metric: outside diameters in mm, weights in kg per metre of one cable, pulling
limits in newtons. The typical cable types are published in inches, lb/ft and lbf, and are
converted exactly when this module loads.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..units import in_to_mm, lb_per_ft_to_kg_per_m, lbf_to_n

MAX_COUNT = 1000
MIN_OD_MM, MAX_OD_MM = in_to_mm(0.05), in_to_mm(2.0)
MAX_WEIGHT_KG_PER_M = lb_per_ft_to_kg_per_m(5.0)  # one cable
MAX_TENSION_N = lbf_to_n(10000.0)  # one cable
MAX_SWBP_N_PER_M = 50_000.0  # sidewall bearing pressure limit, N per metre of bend radius
MAX_BEND_RADIUS_MM = 2000.0  # least bend radius while pulling


class FillError(ValueError):
    """Raised when a pathway, its size or its cables are not valid."""


@dataclass(frozen=True, slots=True)
class CableType:
    label: str
    od_mm: float  # nominal outside diameter
    weight_kg_per_m: float  # typical, one cable
    max_tension_n: float  # most one cable may be pulled with
    min_bend_radius_mm: float | None = None  # least bend radius while pulled; None if unpublished
    max_swbp_n_per_m: float | None = None  # sidewall bearing pressure limit; None if unpublished


def _published(label: str, od_in: float, weight_lb_per_ft: float, max_tension_lbf: float):
    return CableType(label, in_to_mm(od_in), lb_per_ft_to_kg_per_m(weight_lb_per_ft),
                     lbf_to_n(max_tension_lbf))  # fmt: skip


# Typical nominal diameters and weights (from manufacturers' data sheets, rounded; published in
# inches and lb/ft); real cables vary by manufacturer and jacket, so custom cables are supported.
# Pulling limits: 25 lbf (110 N) for 4-pair balanced twisted-pair cable per ANSI/TIA-568; the
# coax figures are at the low end of manufacturers' ratings, which vary widely.
CABLE_TYPES = {
    "cat5e": _published("Cat 5e UTP", 0.20, 0.022, 25),
    "cat6": _published("Cat 6 UTP", 0.23, 0.026, 25),
    "cat6a": _published("Cat 6A UTP", 0.30, 0.040, 25),
    "cat6a-s": _published("Cat 6A shielded", 0.33, 0.045, 25),
    "rg59": _published("RG-59 coax", 0.24, 0.022, 50),
    "rg6": _published("RG-6 coax", 0.27, 0.030, 65),
    "rg11": _published("RG-11 coax", 0.41, 0.062, 140),
    # Published in metric: Corning ALTOS loose tube, gel-free, 6-72 fibers (product family
    # specification): 10.5 mm OD, 73 kg/km, 2700 N short-term tensile load, 316 mm least bend
    # diameter during installation. Other makers' 12-72 fiber outside plant cables are similar.
    "fiber-osp": CableType("Fiber, loose tube OSP 6–72F", 10.5, 0.073, 2700.0, 158.0),
}


@dataclass(frozen=True, slots=True)
class CableLine:
    """``count`` cables of one kind. Make one with ``CableLine.of`` (a typical type) or
    ``CableLine.custom``; ``label`` is free text for reports."""

    label: str
    od_mm: float
    count: int
    weight_kg_per_m: float | None = None  # one cable; None when unknown
    max_tension_n: float | None = None  # one cable; None when unknown
    cable_type: str | None = None  # a key of CABLE_TYPES, or None for a custom cable
    min_bend_radius_mm: float | None = None  # while pulled; None when unknown
    max_swbp_n_per_m: float | None = None  # sidewall bearing pressure limit; None when unknown

    def __post_init__(self):
        if not 1 <= self.count <= MAX_COUNT:
            raise FillError(f"Cable count must be between 1 and {MAX_COUNT}.")
        if not (math.isfinite(self.od_mm) and MIN_OD_MM - 1e-9 <= self.od_mm <= MAX_OD_MM + 1e-9):
            raise FillError(f"Outside diameter must be between {MIN_OD_MM:g} and {MAX_OD_MM:g} mm.")
        w = self.weight_kg_per_m
        if w is not None and not (math.isfinite(w) and 0 < w <= MAX_WEIGHT_KG_PER_M + 1e-9):
            raise FillError(
                f"Cable weight must be more than 0 and at most {MAX_WEIGHT_KG_PER_M:.3g} kg/m."
            )
        t = self.max_tension_n
        if t is not None and not (math.isfinite(t) and 0 < t <= MAX_TENSION_N + 1e-6):
            raise FillError(
                f"A cable’s pulling limit must be more than 0 and at most {MAX_TENSION_N:.0f} N."
            )
        r = self.min_bend_radius_mm
        if r is not None and not (math.isfinite(r) and 0 < r <= MAX_BEND_RADIUS_MM):
            raise FillError(
                f"A cable’s least bend radius must be more than 0 and at most "
                f"{MAX_BEND_RADIUS_MM:g} mm."
            )
        p = self.max_swbp_n_per_m
        if p is not None and not (math.isfinite(p) and 0 < p <= MAX_SWBP_N_PER_M):
            raise FillError(
                f"A sidewall pressure limit must be more than 0 and at most "
                f"{MAX_SWBP_N_PER_M:g} N/m."
            )
        if self.cable_type is not None and self.cable_type not in CABLE_TYPES:
            raise FillError(f"“{self.cable_type}” is not a known cable type.")

    @classmethod
    def of(cls, cable_type: str, count: int, *, weight_kg_per_m: float | None = None,
           max_tension_n: float | None = None, label: str | None = None,
           min_bend_radius_mm: float | None = None,
           max_swbp_n_per_m: float | None = None) -> CableLine:  # fmt: skip
        """Cables of a typical type; a value given replaces the typical one."""
        cable = CABLE_TYPES.get(cable_type)
        if cable is None:
            raise FillError(f"“{cable_type}” is not a known cable type.")
        return cls(
            cable.label if label is None else label,
            cable.od_mm,
            count,
            cable.weight_kg_per_m if weight_kg_per_m is None else weight_kg_per_m,
            cable.max_tension_n if max_tension_n is None else max_tension_n,
            cable_type,
            cable.min_bend_radius_mm if min_bend_radius_mm is None else min_bend_radius_mm,
            cable.max_swbp_n_per_m if max_swbp_n_per_m is None else max_swbp_n_per_m,
        )

    @classmethod
    def custom(cls, od_mm: float, count: int, *, weight_kg_per_m: float | None = None,
               max_tension_n: float | None = None, label: str | None = None,
               min_bend_radius_mm: float | None = None,
               max_swbp_n_per_m: float | None = None) -> CableLine:  # fmt: skip
        return cls(f"Custom {od_mm:g} mm OD" if label is None else label, od_mm, count,
                   weight_kg_per_m, max_tension_n, None, min_bend_radius_mm,
                   max_swbp_n_per_m)  # fmt: skip

    @property
    def area_each_mm2(self) -> float:
        return math.pi / 4 * self.od_mm**2

    @property
    def area_total_mm2(self) -> float:
        return self.area_each_mm2 * self.count

    @property
    def weight_total_kg_per_m(self) -> float | None:
        return None if self.weight_kg_per_m is None else self.weight_kg_per_m * self.count


def merge_lines(groups: Sequence[Sequence[CableLine]]) -> tuple[list[CableLine], list[list[int]]]:
    """Combine the cable lines of several groups into one list (for colours and the legend).

    Lines that differ only in their count are merged and their counts added. Returns the merged
    lines and, for each group, the merged index of each of its lines.
    """
    merged: list[CableLine] = []
    positions: dict[CableLine, int] = {}
    maps: list[list[int]] = []
    for lines in groups:
        mapping = []
        for line in lines:
            key = replace(line, count=1)
            if key in positions:
                i = positions[key]
                merged[i] = replace(merged[i], count=merged[i].count + line.count)
            else:
                i = positions[key] = len(merged)
                merged.append(line)
            mapping.append(i)
        maps.append(mapping)
    return merged, maps


@dataclass(frozen=True)
class Compartment:
    """One separately checked space: a tray lane or a subduct."""

    label: str
    lines: list[CableLine]
    container_area_mm2: float
    limit_pct: float
    target_pct: float | None = None
    kind: str = ""  # "lane", "solid" or "mesh"
    inner_mm: float = 0.0  # lane width, or subduct inside diameter
    outer_mm: float = 0.0  # subduct outside diameter
    remaining_width: bool = False  # a lane that takes the width the others leave

    @property
    def total_count(self) -> int:
        return sum(line.count for line in self.lines)

    @property
    def cable_area_mm2(self) -> float:
        return sum(line.area_total_mm2 for line in self.lines)

    @property
    def fill_pct(self) -> float:
        return self.cable_area_mm2 / self.container_area_mm2 * 100

    @property
    def bar_pct(self) -> float:
        return min(self.fill_pct, 100.0)

    @property
    def passes(self) -> bool:
        return self.fill_pct <= self.limit_pct + 1e-7

    @property
    def within_target(self) -> bool | None:
        return None if self.target_pct is None else self.fill_pct <= self.target_pct + 1e-7

    @property
    def max_area_mm2(self) -> float:
        return self.container_area_mm2 * self.limit_pct / 100

    @property
    def remaining_area_mm2(self) -> float:
        return self.max_area_mm2 - self.cable_area_mm2

    @property
    def contents(self) -> str:
        if not self.lines:
            return "empty"
        return ", ".join(f"{line.label} × {line.count}" for line in self.lines)
