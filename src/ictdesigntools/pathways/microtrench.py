"""Microtrench layout: Dura-Line MicroDucts and FuturePath bundles in a narrow saw-cut trench.

A microtrench is a narrow cut (typically 0.5–2.25 in, about 13–57 mm, wide and 8–16 in, about
200–400 mm, deep, per Dura-Line's MicroTrench installation guidance) with the ducts laid at the
bottom on optional sand bedding, backfilled (flowable fill or grout) and sealed at the surface
with a cap. Products are stacked from the bottom of the trench up.

Dimensions are in mm, weights in kg/m, pull strengths in N and quantities in m³ and litres.
Product data is from Dura-Line's FuturePath (DL.FP-9.21), FuturePath Flex 2-way and FuturePath
Hybrid 10-way data sheets; the bundle figures are published in inches, lb/ft and lb, and are
converted when this module loads.
"""

import math
from dataclasses import dataclass, field

from ..cabling.cables import FillError
from ..units import in_to_mm, lb_per_ft_to_kg_per_m, lbf_to_n, mm_to_in


@dataclass(frozen=True, slots=True)
class MicroDuct:
    od_mm: float
    id_mm: float  # nominal
    min_id_mm: float

    @property
    def label(self) -> str:
        return f"{self.od_mm:g}/{self.id_mm:g} mm"


def _md(od_mm: float, id_mm: float, min_id_in: float) -> MicroDuct:
    return MicroDuct(od_mm, id_mm, in_to_mm(min_id_in))


MICRODUCTS = {
    "5-3.5": _md(5, 3.5, 0.13),
    "7-5.5": _md(7, 5.5, 0.22),
    "8.5-6": _md(8.5, 6, 0.23),
    "10-8": _md(10, 8, 0.32),
    "12.7-10": _md(12.7, 10, 0.39),
    "14-10": _md(14, 10, 0.39),
    "16-12": _md(16, 12, 0.46),
    "16-13": _md(16, 13, 0.50),
    "18-14": _md(18, 14, 0.54),
    "22-16": _md(22, 16, 0.61),
    "27-20": _md(27, 20, 0.81),
}


@dataclass(frozen=True, slots=True)
class Spec:
    """Published figures for one bundle: nominal OD (or width), weight, bend radii, SWPS."""

    od_mm: float  # the width for flat bundles
    weight_kg_per_m: float
    bend_supported_mm: float  # post-installation
    bend_unsupported_mm: float  # during installation
    swps_n: float  # safe working pull strength
    height_mm: float | None = None  # flat and web bundles


def _spec(od_in, weight_lb_per_ft, bend_sup_in, bend_unsup_in, swps_lb, height_in=None) -> Spec:
    """A bundle as published: inches, lb/ft and lb (force)."""
    return Spec(in_to_mm(od_in), lb_per_ft_to_kg_per_m(weight_lb_per_ft), in_to_mm(bend_sup_in),
                in_to_mm(bend_unsup_in), lbf_to_n(swps_lb),
                None if height_in is None else in_to_mm(height_in))  # fmt: skip


# FuturePath round bundles, (ways, microduct) -> Spec. DL.FP-9.21.
_FP = {
    2: {"5-3.5": (0.45, .025, 7, 11, 133), "8.5-6": (0.77, .075, 12, 19, 404),
        "10-8": (0.87, .070, 9, 17, 373), "12.7-10": (1.10, .119, 11, 22, 635),
        "14-10": (1.19, .149, 12, 24, 795), "16-12": (1.35, .183, 14, 27, 976),
        "16-13": (1.35, .153, 14, 27, 824), "18-14": (1.56, .244, 16, 31, 1316),
        "22-16": (1.82, .333, 18, 36, 1788), "27-20": (2.27, .374, 17, 29, 2042)},
    3: {"5-3.5": (0.51, .040, 7, 11, 220), "8.5-6": (0.85, .110, 11, 19, 593),
        "10-8": (0.99, .128, 10, 20, 684), "12.7-10": (1.14, .191, 12, 24, 1021),
        "14-10": (1.17, .193, 19, 31, 1026), "16-12": (1.49, .292, 15, 30, 1559),
        "16-13": (1.49, .247, 20, 33, 1331), "18-14": (1.67, .330, 22, 37, 1776),
        "22-16": (1.79, .413, 18, 36, 2111), "27-20": (2.37, .532, 31, 52, 2847)},
    4: {"5-3.5": (0.56, .050, 7, 12, 276), "8.5-6": (0.93, .136, 12, 20, 733),
        "10-8": (1.04, .120, 11, 17, 635), "12.7-10": (1.34, .236, 13, 27, 1260),
        "14-10": (1.47, .320, 13, 25, 1709), "16-12": (1.66, .368, 17, 33, 1963),
        "16-13": (1.65, .308, 25, 41, 1658), "18-14": (1.86, .417, 19, 37, 2243),
        "22-16": (2.23, .613, 28, 47, 2840), "27-20": (2.68, .751, 40, 67, 4024)},
    7: {"5-3.5": (0.67, .075, 7, 13, 409), "7-5.5": (0.93, .116, 9, 19, 633),
        "8.5-6": (1.13, .207, 16, 26, 1112), "10-8": (1.29, .204, 13, 26, 1080),
        "12.7-10": (1.64, .360, 16, 33, 1926), "14-10": (1.77, .465, 18, 35, 2474),
        "16-12": (2.03, .579, 20, 40, 3079), "16-13": (2.03, .471, 20, 41, 2530),
        "18-14": (2.27, .656, 31, 52, 3522), "22-16": (2.74, 1.047, 38, 63, 5588),
        "27-20": (2.97, 1.126, 49, 81, 6013)},
    12: {"5-3.5": (0.89, .123, 9, 18, 674), "8.5-6": (1.48, .322, 26, 33, 1727),
         "10-8": (1.70, .314, 17, 34, 1655), "12.7-10": (2.14, .566, 20, 40, 3004)},
    19: {"5-3.5": (1.07, .168, 14, 24, 920), "8.5-6": (1.80, .472, 24, 41, 2528),
         "10-8": (2.09, .489, 21, 42, 2577), "12.7-10": (2.64, .826, 24, 47, 4373)},
    24: {"5-3.5": (1.27, .202, 14, 24, 1120), "8.5-6": (2.13, .579, 24, 41, 3099)},
}  # fmt: skip
ROUND = {(ways, md): _spec(*v) for ways, sizes in _FP.items() for md, v in sizes.items()}

# FuturePath flat bundles (microducts side by side in one row): width, weight, bends, SWPS,
# oversheath (in). DL.FP-9.21; the height is the microduct OD plus the oversheath twice.
_FLAT = {
    (3, "10-8"): (1.29, 0.116, 19, 32, 619, 0.05),
    (3, "16-12"): (1.98, 0.265, 20, 40, 1412, 0.05),
    (3, "16-13"): (1.98, 0.220, 20, 40, 1184, 0.05),
    (3, "18-14"): (2.23, 0.306, 22, 45, 1645, 0.05),
    (4, "12.7-10"): (2.14, 0.223, 21, 42, 1189, 0.05),
    (4, "16-13"): (2.67, 0.290, 39, 66, 1516, 0.05),
}
FLAT = {
    key: _spec(w, wt, bs, bu, sw, mm_to_in(MICRODUCTS[key[1]].od_mm) + 2 * sheath)
    for key, (w, wt, bs, bu, sw, sheath) in _FLAT.items()
}
# FuturePath Flex: microducts joined by an HDPE web. FuturePath Flex 2-way data sheet.
FLEX = {(2, "12.7-10"): _spec(1.27, 0.118, 6, 11, 630, 0.57)}
# FuturePath Hybrid 10-way: 2 × 1-1/2" TSDR 11 conduit + 8 × 18/14 mm. DL.FP-HY-10 WAY.6.22.
HYBRID = _spec(4.09, 1.621, 63, 105, 8783, 3.58)
HYBRID_WIDTH_MM = in_to_mm(3.52)
HYBRID_CONDUIT_MM = (in_to_mm(1.89), in_to_mm(1.48))  # OD, min ID

KINDS = {
    "md": "MicroDuct",
    "fp": "FuturePath",
    "flat": "FuturePath flat",
    "flex": "FuturePath Flex",
    "hybrid": "FuturePath Hybrid 10-way",
}
MAX_ITEMS = 8
MAX_STACK = 6  # of one product


@dataclass(frozen=True, slots=True)
class Product:
    """One product, ``count`` of them stacked. Make one with ``Product.make`` to check that it
    is offered."""

    kind: str  # a key of KINDS
    ways: int
    microduct: str  # a key of MICRODUCTS ("18-14" for the hybrid)
    count: int = 1  # stacked one above another
    on_edge: bool = False  # flat and Flex bundles stood on their long side

    @classmethod
    def make(cls, kind: str, ways: int = 1, microduct: str = "", count: int = 1,
             on_edge: bool = False) -> Product:  # fmt: skip
        if kind not in KINDS:
            raise FillError(f"“{kind}” is not a product; use {', '.join(KINDS)}.")
        if not 1 <= count <= MAX_STACK:
            raise FillError(f"Stack 1 to {MAX_STACK} of one product.")
        if on_edge and kind not in ("flat", "flex"):
            raise FillError("Only flat and Flex bundles can be stood on edge.")
        if kind == "hybrid":
            return cls("hybrid", 10, "18-14", count)
        if kind == "md":
            if microduct not in MICRODUCTS:
                raise FillError(
                    f"Give a MicroDuct size: one of {', '.join(MICRODUCTS)} (OD-ID, mm)."
                )
            return cls("md", 1, microduct, count)
        sizes = options_for(kind)
        if microduct not in sizes.get(ways, []):
            offered = "; ".join(f"{w}-way: {', '.join(m)}" for w, m in sizes.items())
            raise FillError(
                f"{KINDS[kind]} does not come as {ways}-way {microduct}. Offered: {offered}."
            )
        return cls(kind, ways, microduct, count, on_edge)

    @property
    def spec(self) -> Spec | None:
        """Published bundle figures; None for a single MicroDuct."""
        if self.kind == "fp":
            return ROUND[(self.ways, self.microduct)]
        if self.kind == "flat":
            return FLAT[(self.ways, self.microduct)]
        if self.kind == "flex":
            return FLEX[(self.ways, self.microduct)]
        if self.kind == "hybrid":
            return HYBRID
        return None

    @property
    def label(self) -> str:
        md = MICRODUCTS[self.microduct].label
        if self.kind == "md":
            return f"MicroDuct {md}"
        if self.kind == "hybrid":
            return 'FuturePath Hybrid 10-way (2 × 1-1/2" TSDR 11 + 8 × 18/14 mm)'
        text = f"{KINDS[self.kind]} {self.ways}-way {md}"
        return text + (", on edge" if self.on_edge else "")

    @property
    def pathways(self) -> int:
        return 1 if self.kind == "md" else self.ways

    @property
    def size_mm(self) -> tuple[float, float]:
        """Width and height as placed in the trench."""
        if self.kind == "md":
            d = MICRODUCTS[self.microduct].od_mm
            return d, d
        spec = self.spec
        assert spec is not None
        if self.kind == "fp":
            return spec.od_mm, spec.od_mm
        width = HYBRID_WIDTH_MM if self.kind == "hybrid" else spec.od_mm
        height = spec.height_mm or spec.od_mm
        return (height, width) if self.on_edge else (width, height)

    @property
    def area_mm2(self) -> float:
        """Cross-section it takes up, for the fill volume."""
        w, h = self.size_mm
        if self.kind in ("md", "fp", "hybrid"):  # the hybrid is roughly round
            return math.pi / 4 * w * h
        # a row of round ducts in a stadium-shaped sheath
        short, long = min(w, h), max(w, h)
        return short * (long - short) + math.pi / 4 * short**2

    @property
    def weight_kg_per_m(self) -> float | None:
        """One of it; None for a bare MicroDuct (not in these data sheets)."""
        return self.spec.weight_kg_per_m if self.spec else None


def options_for(kind: str) -> dict[int, list[str]]:
    """Ways → microduct sizes available for a bundle kind."""
    table = {"fp": ROUND, "flat": FLAT, "flex": FLEX}.get(kind, {})
    out: dict[int, list[str]] = {}
    for ways, md in table:
        out.setdefault(ways, []).append(md)
    return out


def catalogue() -> dict:
    """What each product kind comes in: kind -> {ways: [microducts]}."""
    out = {kind: {str(w): mds for w, mds in options_for(kind).items()}
           for kind in ("fp", "flat", "flex")}  # fmt: skip
    out["md"] = {"1": list(MICRODUCTS)}
    out["hybrid"] = {"10": ["18-14"]}
    return out


# --- trench ------------------------------------------------------------------------------------

FILLS = {
    "flowable": "Flowable fill (CLSM)",
    "grout": "Cementitious grout",
    "sand": "Clean sand, compacted",
}
DEFAULT_FILL = "flowable"
DEFAULT_BED_MM, DEFAULT_CAP_MM, DEFAULT_COVER_MM = in_to_mm(0.5), in_to_mm(2.0), in_to_mm(6.0)
TYPICAL_WIDTH_MM = (in_to_mm(0.5), in_to_mm(2.25))  # Dura-Line MicroTrench guidance
TYPICAL_DEPTH_MM = (in_to_mm(8.0), in_to_mm(16.0))
MIN_WIDTH_MM, MAX_WIDTH_MM = in_to_mm(0.25), in_to_mm(6.0)
MIN_DEPTH_MM, MAX_DEPTH_MM = in_to_mm(2.0), in_to_mm(36.0)
MAX_LAYER_MM = in_to_mm(24.0)  # bed, cap and cover
MIN_COVER_MM = in_to_mm(1.0)
SIDE_CLEARANCE_MM = in_to_mm(0.0625)  # each side, so a product can be pushed to the bottom


def _check(value: float, what: str, low: float, high: float) -> None:
    if not (math.isfinite(value) and low - 1e-9 <= value <= high + 1e-9):
        raise FillError(f"The {what} must be between {low:g} and {high:g} mm.")


@dataclass(frozen=True, slots=True)
class TrenchInput:
    width_mm: float
    depth_mm: float
    products: tuple[Product, ...]
    bed_mm: float = DEFAULT_BED_MM
    cap_mm: float = DEFAULT_CAP_MM
    cover_mm: float = DEFAULT_COVER_MM  # minimum, surface to top of the ducts
    fill: str = DEFAULT_FILL

    def __post_init__(self):
        _check(self.width_mm, "trench width", MIN_WIDTH_MM, MAX_WIDTH_MM)
        _check(self.depth_mm, "trench depth", MIN_DEPTH_MM, MAX_DEPTH_MM)
        _check(self.bed_mm, "bedding depth", 0, MAX_LAYER_MM)
        _check(self.cap_mm, "surface cap", 0, MAX_LAYER_MM)
        _check(self.cover_mm, "minimum cover", MIN_COVER_MM, MAX_LAYER_MM)
        if self.fill not in FILLS:
            raise FillError(f"“{self.fill}” is not a backfill; use {', '.join(FILLS)}.")
        if not self.products:
            raise FillError("Add at least one product to the trench.")
        if len(self.products) > MAX_ITEMS:
            raise FillError(f"Use at most {MAX_ITEMS} products.")


@dataclass(frozen=True, slots=True)
class Placed:
    product: Product
    x_mm: float  # centre, from the trench's left wall
    y_mm: float  # centre, below the surface
    width_mm: float
    height_mm: float


@dataclass(frozen=True, slots=True)
class TooWide:
    product: Product
    width_mm: float


@dataclass(frozen=True)
class TrenchResult:
    inp: TrenchInput
    placed: list[Placed]
    stack_height_mm: float
    widest_mm: float
    too_wide: list[TooWide] = field(default_factory=list)

    @property
    def fill_label(self) -> str:
        label = FILLS[self.inp.fill]
        return label[0].lower() + label[1:]

    @property
    def pathways(self) -> int:
        return sum(p.pathways * p.count for p in self.inp.products)

    @property
    def top_of_ducts_mm(self) -> float:
        """Depth from the surface to the top of the highest duct."""
        return self.inp.depth_mm - self.inp.bed_mm - self.stack_height_mm

    @property
    def fill_depth_mm(self) -> float:
        """Backfill from the top of the ducts up to the underside of the cap."""
        return self.top_of_ducts_mm - self.inp.cap_mm

    @property
    def usable_width_mm(self) -> float:
        return self.inp.width_mm - 2 * SIDE_CLEARANCE_MM

    @property
    def cover_short(self) -> bool:
        return self.top_of_ducts_mm < self.inp.cover_mm - 1e-9

    @property
    def into_cap(self) -> bool:
        return self.top_of_ducts_mm < self.inp.cap_mm + 1e-9

    @property
    def width_typical(self) -> bool:
        return TYPICAL_WIDTH_MM[0] - 1e-9 <= self.inp.width_mm <= TYPICAL_WIDTH_MM[1] + 1e-9

    @property
    def depth_typical(self) -> bool:
        return TYPICAL_DEPTH_MM[0] - 1e-9 <= self.inp.depth_mm <= TYPICAL_DEPTH_MM[1] + 1e-9

    @property
    def has_hybrid(self) -> bool:
        return any(p.kind == "hybrid" for p in self.inp.products)

    @property
    def passes(self) -> bool:
        return not (self.too_wide or self.cover_short or self.into_cap)

    @property
    def issues(self) -> list[str]:
        out = []
        for item in self.too_wide:
            p = item.product
            edge = p.kind in ("flat", "flex") and not p.on_edge
            hint = " Stand it on edge, or widen the trench." if edge else " Widen the trench."
            out.append(
                f"{p.label} is {item.width_mm:.1f} mm wide; the {self.inp.width_mm:g} mm trench "
                f"leaves {self.usable_width_mm:.1f} mm after {SIDE_CLEARANCE_MM:g} mm each "
                f"side.{hint}"
            )
        if self.cover_short:
            out.append(
                f"The top duct is {max(self.top_of_ducts_mm, 0):.0f} mm below the surface, less "
                f"than the {self.inp.cover_mm:g} mm minimum cover. Deepen the trench or place "
                "fewer products."
            )
        if self.into_cap:
            out.append("The ducts reach into the surface cap; deepen the trench.")
        return out

    # quantities for a length of trench
    def spoil_m3(self, length_m: float) -> float:
        return self.inp.width_mm * self.inp.depth_mm / 1e6 * length_m

    def bed_m3(self, length_m: float) -> float:
        return self.inp.width_mm * self.inp.bed_mm / 1e6 * length_m

    @property
    def duct_area_mm2(self) -> float:
        return sum(p.area_mm2 * p.count for p in self.inp.products)

    def fill_m3(self, length_m: float) -> float:
        """Backfill around and over the ducts, up to the cap."""
        inp = self.inp
        area = inp.width_mm * (inp.depth_mm - inp.bed_mm - inp.cap_mm) - self.duct_area_mm2
        return max(area, 0.0) / 1e6 * length_m

    def cap_l(self, length_m: float) -> float:
        """Litres of surface sealant or cap material."""
        return self.inp.width_mm * self.inp.cap_mm / 1e6 * length_m * 1000

    def product_weights_kg(self, length_m: float) -> list[tuple[Product, float | None]]:
        """Each product with its weight in ``length_m`` of trench, if published."""
        return [(p, p.weight_kg_per_m * p.count * length_m if p.weight_kg_per_m else None)
                for p in self.inp.products]  # fmt: skip


def calculate(inp: TrenchInput) -> TrenchResult:
    placed = []
    too_wide = []
    y = inp.depth_mm - inp.bed_mm  # bottom of the next product
    widest = 0.0
    for product in inp.products:
        w, h = product.size_mm
        widest = max(widest, w)
        for _ in range(product.count):
            placed.append(Placed(product, inp.width_mm / 2, y - h / 2, w, h))
            y -= h
        if w > inp.width_mm - 2 * SIDE_CLEARANCE_MM + 1e-9:
            too_wide.append(TooWide(product, w))
    stack = inp.depth_mm - inp.bed_mm - y
    return TrenchResult(inp, placed, stack, widest, too_wide)
