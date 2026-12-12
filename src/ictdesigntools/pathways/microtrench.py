"""Microtrench layout: Dura-Line MicroDucts and FuturePath bundles in a narrow saw-cut trench.

A microtrench is a narrow cut (typically 0.5–2.25 in, about 13–57 mm, wide and 8–16 in, about
200–400 mm, deep, per Dura-Line's MicroTrench installation guidance) with the ducts laid at the
bottom on optional sand bedding, backfilled (flowable fill or grout) and sealed at the surface
with a cap. Products are stacked from the bottom of the trench up.

Dimensions are in mm, weights in kg/m, pull strengths in N and quantities in m³ and liters.
Product data is from Dura-Line's FuturePath (DL.FP-9.21), FuturePath Flex 2-way and FuturePath
Hybrid 10-way data sheets; the bundle figures are published in inches, lb/ft and lb, and are
converted when this module loads.
"""

import math
from dataclasses import dataclass, field

from .. import data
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


MICRODUCTS = {
    row["slug"]: MicroDuct(row["od_mm"], row["id_mm"], in_to_mm(row["min_id_in"]))
    for row in data.rows("duraline", "microduct")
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


def _row_spec(row: dict, od_key: str, height_in: float | None = None) -> Spec:
    return _spec(row[od_key], row["weight_lb_per_ft"], row["bend_supported_in"],
                 row["bend_unsupported_in"], row["swps_lb"], height_in)  # fmt: skip


# Product data from data/duraline.toml (each row cites its data sheet).
# FuturePath round bundles, (ways, microduct) -> Spec.
ROUND = {(r["ways"], r["microduct"]): _row_spec(r, "od_in")
         for r in data.rows("duraline", "round")}  # fmt: skip
# Flat bundles (microducts side by side in one row): the height is the microduct OD plus the
# oversheath twice.
FLAT = {
    (r["ways"], r["microduct"]): _row_spec(
        r, "width_in", mm_to_in(MICRODUCTS[r["microduct"]].od_mm) + 2 * r["oversheath_in"]
    )
    for r in data.rows("duraline", "flat")
}
# FuturePath Flex: microducts joined by an HDPE web.
FLEX = {(r["ways"], r["microduct"]): _row_spec(r, "width_in", r["height_in"])
        for r in data.rows("duraline", "flex")}  # fmt: skip
# FuturePath Hybrid 10-way: 2 x 1-1/2" TSDR 11 conduit + 8 x 18/14 mm.
_HY = data.load("duraline")["hybrid"]
HYBRID = _row_spec(_HY, "od_in", _HY["height_in"])
HYBRID_WIDTH_MM = in_to_mm(_HY["width_in"])
HYBRID_CONDUIT_MM = (
    in_to_mm(_HY["conduit_od_in"]),
    in_to_mm(_HY["conduit_min_id_in"]),
)  # OD, min ID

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
    def microducts(self) -> int:
        """MicroDucts across all ``count`` stacked copies (the hybrid's conduits don't count)."""
        per = 8 if self.kind == "hybrid" else self.pathways
        return per * self.count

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


def catalog() -> dict:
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


# Cover presets, from data/microtrench_cover.toml (examples from published standards).
@dataclass(frozen=True, slots=True)
class CoverRequirement:
    label: str
    min_cover_mm: float
    source: str


COVER_REQUIREMENTS = {
    row["slug"]: CoverRequirement(
        row["label"], data.required(row, "min_cover", data.LENGTH_MM), row["source"]
    )  # fmt: skip
    for row in data.rows("microtrench_cover", "cover")
}
_JET = data.load("duraline")["jetting"]
JETTING_RATIO = (_JET["min_ratio"], _JET["max_ratio"])  # cable OD / MicroDuct ID
JETTING_SOURCE = _JET["source"]


@dataclass(frozen=True, slots=True)
class MicroCableType:
    """A typical micro cable, from data/micro_cables.toml."""

    label: str
    fibers: int
    od_mm: float
    weight_kg_per_m: float
    max_tension_n: float  # short-term, installation
    source: str


MICRO_CABLES = {
    row["slug"]: MicroCableType(
        row["label"],
        int(row["fibers"]),
        data.required(row, "od", data.LENGTH_MM),
        data.required(row, "weight", data.WEIGHT_KG_PER_M),
        data.required(row, "max_tension", data.FORCE_N),
        row["source"],
    )
    for row in data.rows("micro_cables", "micro_cable")
}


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
    cover_requirement: str | None = None  # a key of COVER_REQUIREMENTS; None: cover_mm
    cables: tuple[MicroCable, ...] = ()  # at most one in each MicroDuct

    @property
    def required_cover_mm(self) -> float:
        if self.cover_requirement is None:
            return self.cover_mm
        return COVER_REQUIREMENTS[self.cover_requirement].min_cover_mm

    @property
    def cover_source(self) -> str:
        if self.cover_requirement is None:
            return "As entered"
        return COVER_REQUIREMENTS[self.cover_requirement].source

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
        if self.cover_requirement is not None and self.cover_requirement not in COVER_REQUIREMENTS:
            raise FillError(
                f"“{self.cover_requirement}” is not a cover requirement; use "
                f"{', '.join(COVER_REQUIREMENTS)}."
            )
        seen = set()
        for cable in self.cables:
            if not 1 <= cable.product <= len(self.products):
                raise FillError(f"There is no product {cable.product} to put a cable in.")
            ways = self.products[cable.product - 1].microducts
            if not 1 <= cable.way <= ways:
                raise FillError(
                    f"Product {cable.product} has MicroDucts 1 to {ways}; there is no {cable.way}."
                )
            if (cable.product, cable.way) in seen:
                raise FillError(
                    f"Product {cable.product}, MicroDuct {cable.way} already has a cable; "
                    "one cable per MicroDuct."
                )
            seen.add((cable.product, cable.way))


@dataclass(frozen=True, slots=True)
class MicroCable:
    """A cable jetted into MicroDuct ``way`` (1, 2, …, across the stacked copies too) of the
    ``product``-th product (1, 2, … in input order)."""

    product: int
    way: int
    od_mm: float
    label: str = ""
    fibers: int | None = None
    cable_type: str | None = None  # a key of MICRO_CABLES, or None for a custom cable

    @classmethod
    def of(cls, product: int, way: int, cable_type: str) -> MicroCable:
        """A typical micro cable from MICRO_CABLES, in MicroDuct ``way`` of ``product``."""
        if cable_type not in MICRO_CABLES:
            raise FillError(f"“{cable_type}” is not a micro cable; use {', '.join(MICRO_CABLES)}.")
        t = MICRO_CABLES[cable_type]
        return cls(product, way, t.od_mm, t.label, t.fibers, cable_type)

    @property
    def type(self) -> MicroCableType | None:
        return MICRO_CABLES.get(self.cable_type) if self.cable_type else None

    @property
    def name(self) -> str:
        """For reports: the label, else the fiber count and OD."""
        if self.label:
            return self.label
        fibers = f"{self.fibers}F " if self.fibers else ""
        return f"{fibers}{self.od_mm:g} mm cable"

    @property
    def weight_kg_per_m(self) -> float | None:
        return self.type.weight_kg_per_m if self.type else None

    @property
    def max_tension_n(self) -> float | None:
        return self.type.max_tension_n if self.type else None

    def __post_init__(self):
        if self.cable_type is not None and self.cable_type not in MICRO_CABLES:
            raise FillError(
                f"“{self.cable_type}” is not a micro cable; use {', '.join(MICRO_CABLES)}."
            )
        if not (math.isfinite(self.od_mm) and 1.0 <= self.od_mm <= 30.0):
            raise FillError("A MicroDuct cable's OD must be between 1 and 30 mm.")
        if self.fibers is not None and not 1 <= self.fibers <= 1728:
            raise FillError("A fiber count must be between 1 and 1728.")


@dataclass(frozen=True, slots=True)
class JettingCheck:
    cable: MicroCable
    microduct: str  # key of MICRODUCTS
    ratio: float  # cable OD / MicroDuct ID

    @property
    def id_mm(self) -> float:
        return MICRODUCTS[self.microduct].id_mm

    @property
    def area_ratio(self) -> float:
        """Cable area / MicroDuct inside area: the fill by area, (OD / ID)²."""
        return self.ratio**2

    @property
    def status(self) -> str:
        """ "low", "ok" or "high" against the jetting fill ratio range."""
        low, high = JETTING_RATIO
        if self.ratio < low - 1e-9:
            return "low"
        return "high" if self.ratio > high + 1e-9 else "ok"

    @property
    def passes(self) -> bool:
        return self.status == "ok"


@dataclass(frozen=True, slots=True)
class MicroDuctFill:
    """One MicroDuct of the trench and the cable in it, if any."""

    product: int  # 1, 2, … in input order
    way: int  # 1, 2, … across the product's stacked copies
    microduct: str  # key of MICRODUCTS
    check: JettingCheck | None  # None: empty, a spare

    @property
    def id_mm(self) -> float:
        return MICRODUCTS[self.microduct].id_mm

    @property
    def cable(self) -> MicroCable | None:
        return self.check.cable if self.check else None

    @property
    def status(self) -> str:
        """ "spare", or the jetting check's "low", "ok" or "high"."""
        return self.check.status if self.check else "spare"


@dataclass(frozen=True, slots=True)
class MicroCableLine:
    """Identical cables in the trench, counted: an itemised line for a bill of materials."""

    cable: MicroCable  # the first of them; product and way are not meaningful here
    count: int

    @property
    def fibers_total(self) -> int | None:
        return self.cable.fibers * self.count if self.cable.fibers else None

    def weight_kg(self, length_m: float) -> float | None:
        w = self.cable.weight_kg_per_m
        return w * self.count * length_m if w is not None else None


@dataclass(frozen=True, slots=True)
class Placed:
    product: Product
    x_mm: float  # center, from the trench's left wall
    y_mm: float  # center, below the surface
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
        return self.top_of_ducts_mm < self.inp.required_cover_mm - 1e-9

    @property
    def bottom_of_trench_mm(self) -> float:
        return self.inp.depth_mm

    @property
    def jetting(self) -> list[JettingCheck]:
        """Each cable's fill ratio in its MicroDuct (Dura-Line: 50–75% by diameter)."""
        out = []
        for c in self.inp.cables:
            md = self.inp.products[c.product - 1].microduct
            out.append(JettingCheck(c, md, c.od_mm / MICRODUCTS[md].id_mm))
        return out

    @property
    def microduct_fills(self) -> list[MicroDuctFill]:
        """Every MicroDuct in the trench, product by product, with its cable or as a spare."""
        checks = {(j.cable.product, j.cable.way): j for j in self.jetting}
        out = []
        for i, p in enumerate(self.inp.products, 1):
            for way in range(1, p.microducts + 1):
                out.append(MicroDuctFill(i, way, p.microduct, checks.get((i, way))))
        return out

    @property
    def cable_lines(self) -> list[MicroCableLine]:
        """The cables, counted by kind (type, or OD, fibers and label), in input order."""
        counts: dict[tuple, list] = {}
        for c in self.inp.cables:
            key = (c.cable_type, c.od_mm, c.fibers, c.label)
            counts.setdefault(key, [c, 0])[1] += 1
        return [MicroCableLine(c, n) for c, n in counts.values()]

    @property
    def fibers_total(self) -> int:
        return sum(c.fibers or 0 for c in self.inp.cables)

    @property
    def spares(self) -> int:
        """MicroDucts with no cable."""
        return sum(1 for f in self.microduct_fills if f.check is None)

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
        return not (self.too_wide or self.cover_short or self.into_cap) and all(
            j.passes for j in self.jetting
        )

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
                f"than the {self.inp.required_cover_mm:g} mm minimum cover. Deepen the trench or "
                "place fewer products."
            )
        if self.into_cap:
            out.append("The ducts reach into the surface cap; deepen the trench.")
        low, high = JETTING_RATIO
        for j in self.jetting:
            if j.passes:
                continue
            name = j.cable.label or f"The {j.cable.od_mm:g} mm cable"
            advice = "a smaller MicroDuct" if j.status == "low" else "a larger MicroDuct"
            out.append(
                f"{name} fills {j.ratio:.0%} of its {j.id_mm:g} mm MicroDuct by diameter, outside "
                f"the {low:.0%}–{high:.0%} jetting range; use {advice}."
            )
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
        """Liters of surface sealant or cap material."""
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
