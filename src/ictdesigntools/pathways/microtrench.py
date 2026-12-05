"""Microtrench layout: Dura-Line MicroDucts and FuturePath bundles in a narrow saw-cut trench.

A microtrench is a narrow cut (typically 0.5–2.25 in wide and 8–16 in deep, per Dura-Line's
MicroTrench installation guidance) with the ducts laid at the bottom on optional sand bedding,
backfilled (flowable fill or grout) and sealed at the surface with a cap.

Products are stacked from the bottom of the trench up. A layout is written in a URL as, e.g.,
``/cabling/microtrench/1.5x12/fp:7:12.7-10/md:12.7-10:x2/bed:1/cap:2/cover:6``: the trench
width × depth (in), then one segment per product (``:x2`` for two of them stacked), then options.

Product data is from Dura-Line's FuturePath (DL.FP-9.21), FuturePath Flex 2-way and FuturePath
Hybrid 10-way data sheets.
"""

import math
from dataclasses import dataclass, field

from ..cabling.cables import FillError
from .ductbank import _number

MM = 1 / 25.4


@dataclass(frozen=True, slots=True)
class MicroDuct:
    od_mm: float
    id_mm: float  # nominal
    min_id: float  # in

    @property
    def label(self) -> str:
        return f"{self.od_mm:g}/{self.id_mm:g} mm"

    @property
    def od(self) -> float:
        return self.od_mm * MM


MICRODUCTS = {
    "5-3.5": MicroDuct(5, 3.5, 0.13),
    "7-5.5": MicroDuct(7, 5.5, 0.22),
    "8.5-6": MicroDuct(8.5, 6, 0.23),
    "10-8": MicroDuct(10, 8, 0.32),
    "12.7-10": MicroDuct(12.7, 10, 0.39),
    "14-10": MicroDuct(14, 10, 0.39),
    "16-12": MicroDuct(16, 12, 0.46),
    "16-13": MicroDuct(16, 13, 0.50),
    "18-14": MicroDuct(18, 14, 0.54),
    "22-16": MicroDuct(22, 16, 0.61),
    "27-20": MicroDuct(27, 20, 0.81),
}


@dataclass(frozen=True, slots=True)
class Spec:
    """Published figures for one bundle: nominal OD (or width), weight, bend radii, SWPS."""

    od: float  # in; the width for flat bundles
    weight: float  # lb/ft
    bend_sup: float  # in, supported (post-installation)
    bend_unsup: float  # in, unsupported (during installation)
    swps: float  # lb, safe working pull strength
    height: float | None = None  # in, flat and web bundles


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
ROUND = {(ways, md): Spec(*v) for ways, sizes in _FP.items() for md, v in sizes.items()}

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
    key: Spec(w, wt, bs, bu, sw, MICRODUCTS[key[1]].od + 2 * sheath)
    for key, (w, wt, bs, bu, sw, sheath) in _FLAT.items()
}
# FuturePath Flex: microducts joined by an HDPE web. FuturePath Flex 2-way data sheet.
FLEX = {(2, "12.7-10"): Spec(1.27, 0.118, 6, 11, 630, 0.57)}
# FuturePath Hybrid 10-way: 2 × 1-1/2" TSDR 11 conduit + 8 × 18/14 mm. DL.FP-HY-10 WAY.6.22.
HYBRID = Spec(4.09, 1.621, 63, 105, 8783, 3.58)
HYBRID_WIDTH = 3.52
HYBRID_CONDUIT = (1.89, 1.48)  # OD, min ID (in)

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
    kind: str  # a key of KINDS
    ways: int
    microduct: str  # a key of MICRODUCTS ("18-14" for the hybrid)
    count: int = 1  # stacked one above another
    on_edge: bool = False  # flat and Flex bundles stood on their long side

    @property
    def token(self) -> str:
        if self.kind == "hybrid":
            parts = ["hybrid", "10"]
        elif self.kind == "md":
            parts = ["md", self.microduct]
        else:
            parts = [self.kind, str(self.ways), self.microduct]
        if self.on_edge:
            parts.append("edge")
        if self.count > 1:
            parts.append(f"x{self.count}")
        return ":".join(parts)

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
    def size(self) -> tuple[float, float]:
        """Width and height as placed in the trench (in)."""
        if self.kind == "md":
            d = MICRODUCTS[self.microduct].od
            return d, d
        spec = self.spec
        assert spec is not None
        if self.kind == "fp":
            return spec.od, spec.od
        width = HYBRID_WIDTH if self.kind == "hybrid" else spec.od
        height = spec.height or spec.od
        return (height, width) if self.on_edge else (width, height)

    @property
    def area(self) -> float:
        """Cross-section it takes up (sq in), for the fill volume."""
        w, h = self.size
        if self.kind in ("md", "fp"):
            return math.pi / 4 * w * h
        if self.kind == "hybrid":
            return math.pi / 4 * w * h  # roughly round
        # a row of round ducts in a stadium-shaped sheath
        short, long = min(w, h), max(w, h)
        return short * (long - short) + math.pi / 4 * short**2

    @property
    def weight(self) -> float | None:
        """lb/ft of one; None for a bare MicroDuct (not in these data sheets)."""
        return self.spec.weight if self.spec else None


def options_for(kind: str) -> dict[int, list[str]]:
    """Ways → microduct sizes available for a bundle kind."""
    table = {"fp": ROUND, "flat": FLAT, "flex": FLEX}.get(kind, {})
    out: dict[int, list[str]] = {}
    for ways, md in table:
        out.setdefault(ways, []).append(md)
    return out


def parse_product(text: str) -> Product:
    parts = [p.strip().lower() for p in text.split(":")]
    kind = parts[0]
    if kind not in KINDS:
        raise FillError(f"“{parts[0]}” is not a product; use {', '.join(KINDS)}.")
    count, on_edge = 1, False
    rest = []
    for part in parts[1:]:
        if part == "edge":
            on_edge = True
        elif part.startswith("x") and part[1:].isdigit():
            count = int(part[1:])
        else:
            rest.append(part)
    if not 1 <= count <= MAX_STACK:
        raise FillError(f"Stack 1 to {MAX_STACK} of one product.")
    if on_edge and kind not in ("flat", "flex"):
        raise FillError("Only flat and Flex bundles can be stood on edge.")
    if kind == "hybrid":
        if rest not in ([], ["10"]):
            raise FillError("The FuturePath Hybrid comes as a 10-way only: hybrid:10.")
        return Product("hybrid", 10, "18-14", count)
    if kind == "md":
        if len(rest) != 1 or rest[0] not in MICRODUCTS:
            raise FillError(f"Give a MicroDuct size: one of {', '.join(MICRODUCTS)} (OD-ID, mm).")
        return Product("md", 1, rest[0], count)
    if len(rest) != 2 or not rest[0].isdigit():
        raise FillError(f"Give ways and a MicroDuct size, e.g. {kind}:3:10-8.")
    ways, md = int(rest[0]), rest[1]
    sizes = options_for(kind)
    if md not in sizes.get(ways, []):
        offered = "; ".join(f"{w}-way: {', '.join(m)}" for w, m in sizes.items())
        raise FillError(f"{KINDS[kind]} does not come as {ways}-way {md}. Offered: {offered}.")
    return Product(kind, ways, md, count, on_edge)


# --- trench ------------------------------------------------------------------------------------

FILLS = {
    "flowable": "Flowable fill (CLSM)",
    "grout": "Cementitious grout",
    "sand": "Clean sand, compacted",
}
DEFAULT_FILL = "flowable"
DEFAULT_BED, DEFAULT_CAP, DEFAULT_COVER = 0.5, 2.0, 6.0
TYPICAL_WIDTH = (0.5, 2.25)  # in, Dura-Line MicroTrench guidance
TYPICAL_DEPTH = (8.0, 16.0)
MIN_WIDTH, MAX_WIDTH = 0.25, 6.0
MIN_DEPTH, MAX_DEPTH = 2.0, 36.0
SIDE_CLEARANCE = 0.0625  # in each side, so a product can be pushed to the bottom
PER = 1000.0  # quantities per this many feet of trench


@dataclass(frozen=True, slots=True)
class TrenchInput:
    width: float
    depth: float
    products: tuple[Product, ...]
    bed: float = DEFAULT_BED
    cap: float = DEFAULT_CAP
    cover: float = DEFAULT_COVER  # minimum, surface to top of the ducts
    fill: str = DEFAULT_FILL

    @property
    def size(self) -> str:
        return f"{self.width:g}x{self.depth:g}"

    @property
    def spec(self) -> str:
        parts = [p.token for p in self.products]
        for name, value, default in (("bed", self.bed, DEFAULT_BED), ("cap", self.cap, DEFAULT_CAP),
                                     ("cover", self.cover, DEFAULT_COVER)):  # fmt: skip
            if value != default:
                parts.append(f"{name}:{value:g}")
        if self.fill != DEFAULT_FILL:
            parts.append(f"fill:{self.fill}")
        return "/".join(parts)


def parse_size(size: str) -> tuple[float, float]:
    width, sep, depth = size.lower().partition("x")
    if not sep:
        raise FillError("Give the trench size as width x depth in inches, e.g. 1.5x12.")
    return (_number(width, "trench width", MIN_WIDTH, MAX_WIDTH),
            _number(depth, "trench depth", MIN_DEPTH, MAX_DEPTH))  # fmt: skip


def parse_input(size: str, spec: str) -> TrenchInput:
    width, depth = parse_size(size)
    products = []
    values = {"bed": DEFAULT_BED, "cap": DEFAULT_CAP, "cover": DEFAULT_COVER}
    fill = DEFAULT_FILL
    for segment in (s.strip() for s in spec.strip().strip("/").split("/")):
        if not segment:
            continue
        name, _, rest = segment.partition(":")
        name = name.lower()
        if name in values:
            low = 0.0 if name in ("bed", "cap") else 1.0
            values[name] = _number(rest, {"bed": "bedding depth", "cap": "surface cap",
                                          "cover": "minimum cover"}[name], low, 24)  # fmt: skip
        elif name == "fill":
            fill = rest.strip().lower()
            if fill not in FILLS:
                raise FillError(f"“{rest}” is not a backfill; use {', '.join(FILLS)}.")
        else:
            products.append(parse_product(segment))
    if not products:
        raise FillError("Add at least one product to the trench.")
    if len(products) > MAX_ITEMS:
        raise FillError(f"Use at most {MAX_ITEMS} products.")
    return TrenchInput(width, depth, tuple(products), values["bed"], values["cap"],
                       values["cover"], fill)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Placed:
    product: Product
    x: float  # centre, in from the trench's left wall
    y: float  # centre, in below the surface
    width: float
    height: float


@dataclass(frozen=True)
class TrenchResult:
    inp: TrenchInput
    placed: list[Placed]
    stack_height: float
    widest: float
    issues: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    tool_name = "Microtrench designer"

    @property
    def title(self) -> str:
        return f'{self.inp.width:g}" × {self.inp.depth:g}" microtrench, {self.pathways} pathways'

    @property
    def fill_label(self) -> str:
        label = FILLS[self.inp.fill]
        return label[0].lower() + label[1:]

    @property
    def pathways(self) -> int:
        return sum(p.pathways * p.count for p in self.inp.products)

    @property
    def top_of_ducts(self) -> float:
        """Depth from the surface to the top of the highest duct (in)."""
        return self.inp.depth - self.inp.bed - self.stack_height

    @property
    def fill_depth(self) -> float:
        """Backfill from the top of the ducts up to the underside of the cap (in)."""
        return self.top_of_ducts - self.inp.cap

    @property
    def passes(self) -> bool:
        return not self.issues

    # quantities per PER feet, cubic yards
    def _cy(self, sq_in: float) -> float:
        return sq_in / 144 * PER / 27

    @property
    def spoil_cy(self) -> float:
        return self._cy(self.inp.width * self.inp.depth)

    @property
    def bed_cy(self) -> float:
        return self._cy(self.inp.width * self.inp.bed)

    @property
    def duct_area(self) -> float:
        return sum(p.area * p.count for p in self.inp.products)

    @property
    def fill_cy(self) -> float:
        """Backfill around and over the ducts, up to the cap."""
        area = self.inp.width * (self.inp.depth - self.inp.bed - self.inp.cap) - self.duct_area
        return self._cy(max(area, 0.0))

    @property
    def cap_gal(self) -> float:
        """US gallons of surface sealant or cap material."""
        return self.inp.width * self.inp.cap * PER * 12 / 231

    @property
    def product_rows(self) -> list[tuple[Product, float | None]]:
        """Each product with its footage per PER feet (and weight, if published)."""
        return [(p, p.weight * p.count * PER if p.weight else None) for p in self.inp.products]


def calculate(inp: TrenchInput) -> TrenchResult:
    issues, notes = [], []
    placed = []
    y = inp.depth - inp.bed  # bottom of the next product
    widest = 0.0
    for product in inp.products:
        w, h = product.size
        widest = max(widest, w)
        for _ in range(product.count):
            placed.append(Placed(product, inp.width / 2, y - h / 2, w, h))
            y -= h
        if w > inp.width - 2 * SIDE_CLEARANCE + 1e-9:
            hint = " Stand it on edge, or widen the trench." if product.kind in ("flat", "flex") \
                and not product.on_edge else " Widen the trench."  # fmt: skip
            issues.append(
                f'{product.label} is {w:.2f}" wide; the {inp.width:g}" trench leaves '
                f'{inp.width - 2 * SIDE_CLEARANCE:.2f}" after {SIDE_CLEARANCE:g}" each side.{hint}'
            )
    stack = inp.depth - inp.bed - y
    top = inp.depth - inp.bed - stack
    if top < inp.cover - 1e-9:
        issues.append(
            f'The top duct is {max(top, 0):.2f}" below the surface, less than the {inp.cover:g}" '
            "minimum cover. Deepen the trench or place fewer products."
        )
    if top < inp.cap + 1e-9:
        issues.append("The ducts reach into the surface cap; deepen the trench.")
    if not TYPICAL_WIDTH[0] <= inp.width <= TYPICAL_WIDTH[1]:
        notes.append(
            f"The width is outside the typical microtrench range of {TYPICAL_WIDTH[0]:g}–"
            f'{TYPICAL_WIDTH[1]:g}" (Dura-Line); check that the saw can cut it.'
        )
    if not TYPICAL_DEPTH[0] <= inp.depth <= TYPICAL_DEPTH[1]:
        notes.append(
            f"The depth is outside the typical microtrench range of {TYPICAL_DEPTH[0]:g}–"
            f'{TYPICAL_DEPTH[1]:g}" (Dura-Line).'
        )
    if any(p.kind == "hybrid" for p in inp.products):
        notes.append("The FuturePath Hybrid is about 3.5 in across, wider than most microtrenches.")
    return TrenchResult(inp, placed, stack, widest, issues, notes)


# --- form --------------------------------------------------------------------------------------

DEFAULT_INPUT = TrenchInput(2.0, 12.0, (Product("fp", 7, "12.7-10"),))


def blank_row() -> dict:
    return {"kind": "fp", "ways": "7", "md": "12.7-10", "count": "1", "edge": False}


def form_rows(inp: TrenchInput) -> list[dict]:
    return [
        {"kind": p.kind, "ways": str(p.ways), "md": p.microduct, "count": str(p.count),
         "edge": p.on_edge}
        for p in inp.products
    ]  # fmt: skip


def form_spec(get) -> tuple[str, str]:
    """Trench size and path spec from the submitted form (a QueryDict)."""
    size = f"{get.get('width', '').strip()}x{get.get('depth', '').strip()}"
    kinds, ways, mds, counts, orients = (
        get.getlist(k) for k in ("kind", "ways", "md", "count", "orient")
    )
    parts = []
    for i, kind in enumerate(kinds):
        count = counts[i].strip() if i < len(counts) else "1"
        if count in ("", "0"):
            continue
        tokens = [kind]
        if kind == "md":
            tokens.append(mds[i] if i < len(mds) else "")
        elif kind == "hybrid":
            tokens.append("10")
        else:
            tokens += [ways[i] if i < len(ways) else "", mds[i] if i < len(mds) else ""]
        if i < len(orients) and orients[i] == "edge" and kind in ("flat", "flex"):
            tokens.append("edge")
        if count != "1":
            tokens.append(f"x{count}")
        parts.append(":".join(tokens))
    for name in ("bed", "cap", "cover"):
        value = get.get(name, "").strip()
        if value:
            parts.append(f"{name}:{value}")
    fill = get.get("fill", "").strip()
    if fill and fill != DEFAULT_FILL:
        parts.append(f"fill:{fill}")
    return size, "/".join(parts)


def form_values(inp: TrenchInput) -> dict:
    return {
        "width": f"{inp.width:g}",
        "depth": f"{inp.depth:g}",
        "rows": form_rows(inp),
        "bed": "" if inp.bed == DEFAULT_BED else f"{inp.bed:g}",
        "cap": "" if inp.cap == DEFAULT_CAP else f"{inp.cap:g}",
        "cover": "" if inp.cover == DEFAULT_COVER else f"{inp.cover:g}",
        "fill": inp.fill,
    }


def catalogue() -> dict:
    """What each product kind comes in, for the form's script: kind -> {ways: [microducts]}."""
    out = {kind: {str(w): mds for w, mds in options_for(kind).items()}
           for kind in ("fp", "flat", "flex")}  # fmt: skip
    out["md"] = {"1": list(MICRODUCTS)}
    out["hybrid"] = {"10": ["18-14"]}
    return out


def raw_form_values(get) -> dict:
    """The submitted form as typed, to show again with an error."""
    kinds, ways, mds, counts, orients = (
        get.getlist(k) for k in ("kind", "ways", "md", "count", "orient")
    )

    def at(values, i, default=""):
        return values[i] if i < len(values) else default

    rows = [
        {"kind": k, "ways": at(ways, i), "md": at(mds, i), "count": at(counts, i, "1"),
         "edge": at(orients, i) == "edge"}
        for i, k in enumerate(kinds)
    ] or [blank_row()]  # fmt: skip
    return {
        "width": get.get("width", ""),
        "depth": get.get("depth", ""),
        "rows": rows,
        **{k: get.get(k, "") for k in ("bed", "cap", "cover")},
        "fill": get.get("fill", DEFAULT_FILL),
    }
