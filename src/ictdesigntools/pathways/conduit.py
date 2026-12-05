"""Conduit fill calculations (NEC Chapter 9, Tables 1 and 4).

Cables are treated as circles of their outside diameter. Conduit internal areas are the
published NEC Table 4 values (square inches); trade sizes are keyed by decimal inches.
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
)
from . import pull as pulling

# Trade size (decimal inches, used in URLs) -> display label
TRADE_SIZES = {
    "0.5": "1/2",
    "0.75": "3/4",
    "1": "1",
    "1.25": "1-1/4",
    "1.5": "1-1/2",
    "2": "2",
    "2.5": "2-1/2",
    "3": "3",
    "3.5": "3-1/2",
    "4": "4",
}


@dataclass(frozen=True, slots=True)
class ConduitType:
    label: str
    reference: str
    areas: dict[str, float]  # trade size -> total internal area, sq in


def _areas(*values: float) -> dict[str, float]:
    return dict(zip(TRADE_SIZES, values, strict=True))


CONDUIT_TYPES = {
    "emt": ConduitType(
        "EMT",
        "NEC Art. 358",
        _areas(0.304, 0.533, 0.864, 1.496, 2.036, 3.356, 5.858, 8.846, 11.545, 14.753),
    ),
    "rmc": ConduitType(
        "Rigid metal conduit (RMC)",
        "NEC Art. 344",
        _areas(0.314, 0.549, 0.887, 1.526, 2.071, 3.408, 4.866, 7.499, 10.010, 12.882),
    ),
    "pvc40": ConduitType(
        "PVC Schedule 40",
        "NEC Art. 352",
        _areas(0.285, 0.508, 0.832, 1.453, 1.986, 3.291, 4.695, 7.268, 9.737, 12.554),
    ),
    "pvc80": ConduitType(
        "PVC Schedule 80",
        "NEC Art. 352",
        _areas(0.217, 0.409, 0.688, 1.237, 1.711, 2.874, 4.119, 6.442, 8.688, 11.258),
    ),
}


# --- subducts (innerducts) ---------------------------------------------------------------------

SUBDUCT_KEYWORD = "subduct"
DEFAULT_SUBDUCT_LIMIT = 40.0  # percent; configurable per subduct
MAX_SUBDUCTS = 12
MIN_SUBDUCT_ID, MAX_SUBDUCT_OD = 0.25, 6.0  # inches

# Solid HDPE innerduct, ASTM F2160 SDR 13.5, nominal dimensions (inches) from a manufacturer
# table; real products vary within tolerance, so use the custom sizes for exact values.
HDPE_SUBDUCTS = {
    "hdpe-1": ('HDPE 1" SDR 13.5', 1.101, 1.315),
    "hdpe-1.25": ('HDPE 1-1/4" SDR 13.5', 1.394, 1.660),
    "hdpe-1.5": ('HDPE 1-1/2" SDR 13.5', 1.598, 1.900),
    "hdpe-2": ('HDPE 2" SDR 13.5', 2.002, 2.375),
}
CUSTOM_SUBDUCTS = {"solid": "Solid (polymer), custom size", "mesh": "Mesh fabric, custom size"}


@dataclass(frozen=True, slots=True)
class SubductSpec:
    """A subduct, modelled as a round tube of the given inside and outside diameters.

    Mesh fabric ducts (for example MaxCell) are flat when empty and open as cables are pulled
    in, so the inside diameter is the size the loaded duct is expected to open to; their
    wall is very thin, so the outside diameter defaults to the inside diameter.
    """

    type_slug: str  # a preset slug, "solid" or "mesh"
    kind: str  # "solid" or "mesh"
    label: str
    inner: float
    outer: float
    limit_pct: float
    name: str = ""  # optional name given by the user

    @property
    def is_preset(self) -> bool:
        return self.type_slug in HDPE_SUBDUCTS

    @property
    def header(self) -> str:
        """The path segment that stands for this subduct, e.g. ``subduct:solid:1.1:1.3:40``."""
        limit = f"{self.limit_pct:g}"
        if self.is_preset:
            head = f"{SUBDUCT_KEYWORD}:{self.type_slug}:{limit}"
        else:
            head = f"{SUBDUCT_KEYWORD}:{self.type_slug}:{self.inner:g}:{self.outer:g}:{limit}"
        return f"{head}:{NAME_PREFIX}{self.name}" if self.name else head

    @property
    def detail(self) -> str:
        if self.kind == "mesh" and math.isclose(self.outer, self.inner):
            return f'{self.label} · {self.inner:g}" ID'
        return f'{self.label} · {self.inner:g}" ID × {self.outer:g}" OD'

    @property
    def area(self) -> float:
        """Inside (cable-carrying) area, sq in."""
        return math.pi / 4 * self.inner**2

    @property
    def outer_area(self) -> float:
        return math.pi / 4 * self.outer**2

    def form_header(self) -> dict[str, str]:
        custom = not self.is_preset
        return {
            "sub_name": self.name,
            "sub_type": self.type_slug,
            "sub_id": f"{self.inner:g}" if custom else "",
            "sub_od": f"{self.outer:g}" if custom and self.outer != self.inner else "",
            "sub_limit": f"{self.limit_pct:g}",
        }


def _number(text: str, what: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise FillError(f"“{text}” is not a valid {what}.") from None
    if not math.isfinite(value):
        raise FillError(f"“{text}” is not a valid {what}.")
    return value


def parse_subduct_header(parts: Sequence[str]) -> SubductSpec:
    """Read the parts after ``subduct:``: ``hdpe-2[:limit]`` or ``solid|mesh:ID[:OD[:limit]]``."""
    name = ""
    kept = []
    for part in parts:
        if part.lower().startswith(NAME_PREFIX):
            name = clean_name(part[len(NAME_PREFIX) :])
        else:
            kept.append(part)
    parts = kept
    slug = parts[0].lower() if parts else ""
    if slug in HDPE_SUBDUCTS:
        if len(parts) > 2:
            raise FillError(f"A {slug} subduct takes only a fill limit, e.g. subduct:{slug}:40.")
        label, inner, outer = HDPE_SUBDUCTS[slug]
        kind, limit_text = "solid", parts[1] if len(parts) > 1 else ""
    elif slug in CUSTOM_SUBDUCTS:
        kind = slug
        if len(parts) < 2 or not parts[1]:
            raise FillError("Enter an inside diameter for each custom subduct.")
        if len(parts) > 4:
            raise FillError(f"Too many values in the {slug} subduct.")
        inner = _number(parts[1], "subduct inside diameter")
        outer_text = parts[2] if len(parts) > 2 else ""
        if outer_text:
            outer = _number(outer_text, "subduct outside diameter")
        elif kind == "mesh":
            outer = inner
        else:
            raise FillError("Enter an outside diameter for each solid subduct.")
        limit_text = parts[3] if len(parts) > 3 else ""
        label = "Solid subduct" if kind == "solid" else "Mesh fabric subduct"
        if not MIN_SUBDUCT_ID <= inner <= MAX_SUBDUCT_OD:
            raise FillError(
                f"Subduct inside diameter must be between {MIN_SUBDUCT_ID:g} and "
                f"{MAX_SUBDUCT_OD:g} inches."
            )
        if outer < inner or (kind == "solid" and outer <= inner) or outer > MAX_SUBDUCT_OD + 1:
            raise FillError(
                "A subduct’s outside diameter must be larger than its inside diameter "
                f"(and at most {MAX_SUBDUCT_OD + 1:g} inches)."
            )
    else:
        raise FillError(
            f"“{slug}” is not a known subduct type; use solid, mesh or one of "
            f"{', '.join(HDPE_SUBDUCTS)}."
        )
    limit = _number(limit_text, "subduct fill limit") if limit_text else DEFAULT_SUBDUCT_LIMIT
    if not 1 <= limit <= 100:
        raise FillError("A subduct’s fill limit must be between 1 and 100 percent.")
    return SubductSpec(slug, kind, label, inner, outer, limit, name)


def subduct_segment(header: dict[str, str]) -> str:
    """Path segment for a submitted subduct form group."""
    slug = header.get("sub_type", "solid").strip().lower()
    limit = header.get("sub_limit", "").strip()
    if slug in HDPE_SUBDUCTS:
        parts = [slug, limit]
    else:
        parts = [slug, header.get("sub_id", "").strip(), header.get("sub_od", "").strip(), limit]
    segment = f"{SUBDUCT_KEYWORD}:" + ":".join(parts).rstrip(":")
    name = clean_name(header.get("sub_name", ""))
    return f"{segment}:{NAME_PREFIX}{name}" if name else segment


@dataclass(frozen=True, slots=True)
class Subduct:
    spec: SubductSpec
    lines: list[CableLine]


@dataclass(frozen=True, slots=True)
class ConduitInput:
    """What a conduit URL describes: cables lying loose in the conduit, and subducts."""

    loose: list[CableLine]
    subducts: list[Subduct]
    run: pulling.Run | None = None

    @property
    def spec(self) -> str:
        parts = [self.run.segment] if self.run else []
        if self.loose:
            parts.append(lines_spec(self.loose))
        for sub in self.subducts:
            parts.append(sub.spec.header)
            if sub.lines:
                parts.append(lines_spec(sub.lines))
        return "/".join(parts)

    def form_groups(self) -> list[dict]:
        from ..cabling.cables import rows_from_lines

        groups = [{"header": None, "rows": rows_from_lines(self.loose)}]
        groups += [
            {"header": sub.spec.form_header(), "rows": rows_from_lines(sub.lines)}
            for sub in self.subducts
        ]
        return groups


def parse_input(spec: str) -> ConduitInput:
    """Read a conduit path spec: an optional ``run:...`` segment, then the cables and subducts."""
    run = None
    head, _, rest = spec.strip().strip("/").partition("/")
    if head.lower().startswith(f"{pulling.RUN_KEYWORD}:"):
        run = pulling.parse_run(head.split(":")[1:])
        spec = rest
    groups = parse_groups(spec, SUBDUCT_KEYWORD)
    if len(groups) - 1 > MAX_SUBDUCTS:
        raise FillError(f"Use at most {MAX_SUBDUCTS} subducts.")
    if groups[0].lines and len(groups) > 1:
        raise FillError(
            "When subducts are used, cables go inside a subduct, not loose in the conduit."
        )
    return ConduitInput(
        groups[0].lines,
        [Subduct(parse_subduct_header(g.header or ()), g.lines) for g in groups[1:]],
        run,
    )


@dataclass(frozen=True, slots=True)
class ConduitFillResult:
    conduit_slug: str
    conduit_label: str
    reference: str
    size: str
    size_label: str
    conduit_area: float
    lines: list[CableLine]  # cables lying loose in the conduit
    subducts: list[Compartment]
    subduct_specs: list[SubductSpec]
    all_lines: list[CableLine]  # every cable, merged by type (for the legend)
    total_count: int  # all cables, including those inside subducts
    total_area: float  # cross-section of all cables
    occupied_area: float  # loose cables plus the outside of each subduct
    fill_pct: float  # occupied_area / conduit_area
    limit_pct: float
    outer_passes: bool
    passes: bool  # the conduit and every subduct are within their limits
    max_area: float
    remaining_area: float
    min_size_label: str | None  # smallest size of this conduit type that passes
    pull: pulling.PullSummary | None = None  # pulling tension, when a run was given

    @property
    def bar_pct(self) -> float:
        return min(self.fill_pct, 100.0)

    @property
    def bar_passes(self) -> bool:
        return self.outer_passes

    @property
    def container_area(self) -> float:
        return self.conduit_area

    @property
    def subduct_area(self) -> float:
        return sum(spec.outer_area for spec in self.subduct_specs)

    @property
    def loose_count(self) -> int:
        return sum(line.count for line in self.lines)

    area_label = "Conduit area"
    tool_name = "Conduit fill calculator"

    @property
    def title(self) -> str:
        return f'{self.size_label}" {self.conduit_label}'

    @property
    def note(self) -> str:
        text = (
            "Limits per NEC Chapter 9, Table 1 (53% for one cable, 31% for two, 40% for three "
            f"or more); conduit areas from Table 4 ({self.reference}). Cable diameters are "
            "typical nominal values, so use the manufacturer’s figure for final design, and "
            "confirm against the code edition your jurisdiction has adopted."
        )
        if self.subducts:
            text += (
                " Each subduct counts as one cable (its outside diameter) toward the conduit "
                "limit. Subduct fill limits are set by you, since no code limit was applied; "
                "follow the subduct manufacturer’s guidance. Mesh fabric ducts open as cables "
                "are pulled in, so the diagram shows them at their entered inside diameter."
            )
        return text

    @property
    def pull_passes(self) -> bool:
        return self.pull is None or self.pull.passes

    @property
    def smallest_label(self) -> str:
        return f"Smallest {self.conduit_label}"

    @property
    def smallest_value(self) -> str:
        return f'{self.min_size_label}"' if self.min_size_label else 'None up to 4"'


def fill_limit(cable_count: int) -> float:
    """Maximum fill fraction per NEC Chapter 9, Table 1."""
    if cable_count == 1:
        return 0.53
    if cable_count == 2:
        return 0.31
    return 0.40


def calculate(
    conduit_slug: str,
    size: str,
    lines: Sequence[CableLine],
    subducts: Sequence[Subduct] = (),
    run: pulling.Run | None = None,
) -> ConduitFillResult:
    conduit = CONDUIT_TYPES.get(conduit_slug)
    if conduit is None:
        raise FillError(f"“{conduit_slug}” is not a supported conduit type.")
    if size not in TRADE_SIZES:
        raise FillError(f"“{size}” is not a supported trade size.")
    if not lines and not any(sub.lines for sub in subducts):
        raise FillError("Add at least one cable.")

    conduit_area = conduit.areas[size]
    loose_count = sum(line.count for line in lines)
    loose_area = sum(line.area_total for line in lines)
    # Each subduct is one "cable" (its outside diameter) as far as the conduit is concerned.
    outer_count = loose_count + len(subducts)
    occupied = loose_area + sum(sub.spec.outer_area for sub in subducts)
    limit = fill_limit(outer_count)
    fill = occupied / conduit_area

    min_size_label = None
    for candidate, candidate_area in conduit.areas.items():
        if occupied / candidate_area <= fill_limit(outer_count) + 1e-9:
            min_size_label = TRADE_SIZES[candidate]
            break

    compartments = [
        Compartment(
            label=sub.spec.name or f"Subduct {i}",
            detail=sub.spec.detail,
            lines=list(sub.lines),
            container_area=sub.spec.area,
            limit_pct=sub.spec.limit_pct,
            kind=sub.spec.kind,
            inner=sub.spec.inner,
            outer=sub.spec.outer,
        )
        for i, sub in enumerate(subducts, 1)
    ]
    merged, _ = merge_lines([lines, *(c.lines for c in compartments)])
    outer_passes = fill <= limit + 1e-9
    pulls = None
    if run is not None:
        bore = math.sqrt(4 * conduit_area / math.pi)
        groups = [("Cables in the conduit", list(lines), bore)] if lines else []
        groups += [(c.label, c.lines, c.inner) for c in compartments if c.lines]
        pulls = pulling.PullSummary(run, [pulling.pull(*group, run) for group in groups])
    return ConduitFillResult(
        conduit_slug=conduit_slug,
        conduit_label=conduit.label,
        reference=conduit.reference,
        size=size,
        size_label=TRADE_SIZES[size],
        conduit_area=conduit_area,
        lines=list(lines),
        subducts=compartments,
        subduct_specs=[sub.spec for sub in subducts],
        all_lines=merged,
        total_count=sum(line.count for line in merged),
        total_area=sum(line.area_total for line in merged),
        occupied_area=occupied,
        fill_pct=fill * 100,
        limit_pct=limit * 100,
        outer_passes=outer_passes,
        passes=outer_passes and all(c.passes for c in compartments),
        max_area=conduit_area * limit,
        remaining_area=conduit_area * limit - occupied,
        min_size_label=min_size_label,
        pull=pulls,
    )
