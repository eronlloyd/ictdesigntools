"""Cable list handling shared by the fill calculators (conduit, cable tray).

A cable list is a path-friendly string such as ``cat6:12/cat6a:4/0.28:3``: each item is a
preset name or an outside diameter in inches, a colon, and a count. An item may end with
``:w=`` and a weight in pounds per foot of one cable, e.g. ``cat6:12:w=0.03``, which overrides
the preset's typical weight (custom cables have none unless one is given), and with ``:t=`` and
the most one cable may be pulled with, in pounds-force, e.g. ``cat6:12:t=25``.
"""

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from urllib.parse import parse_qsl

MAX_LINES = 20
MAX_COUNT = 1000
MIN_OD, MAX_OD = 0.05, 2.0  # inches
WEIGHT_PREFIX = "w="
MAX_WEIGHT = 5.0  # lb/ft of one cable
TENSION_PREFIX = "t="
MAX_TENSION = 10000.0  # lbf, one cable

CUSTOM = "custom"


NAME_PREFIX = "n="
MAX_NAME_LENGTH = 40
_NAME_FORBIDDEN = str.maketrans("", "", '/:\\?#%&<>"')


def clean_name(text: str) -> str:
    """A subduct name made safe for a URL path segment and for report text."""
    return " ".join(text.translate(_NAME_FORBIDDEN).split())[:MAX_NAME_LENGTH].strip()


class FillError(ValueError):
    """Raised when a conduit, tray, size or cable list cannot be understood."""


@dataclass(frozen=True, slots=True)
class CableType:
    label: str
    od: float  # nominal outside diameter, inches
    weight: float  # typical weight, lb per foot of one cable
    max_tension: float  # most one cable may be pulled with, lbf


# Typical nominal diameters and weights (from manufacturers' data sheets, rounded); real
# cables vary by manufacturer and jacket, so custom ODs and weights are supported. Pulling
# limits: 25 lbf (110 N) for 4-pair balanced twisted-pair cable per ANSI/TIA-568; the coax
# figures are at the low end of manufacturers' ratings, which vary widely.
CABLE_TYPES = {
    "cat5e": CableType("Cat 5e UTP", 0.20, 0.022, 25),
    "cat6": CableType("Cat 6 UTP", 0.23, 0.026, 25),
    "cat6a": CableType("Cat 6A UTP", 0.30, 0.040, 25),
    "cat6a-s": CableType("Cat 6A shielded", 0.33, 0.045, 25),
    "rg59": CableType("RG-59 coax", 0.24, 0.022, 50),
    "rg6": CableType("RG-6 coax", 0.27, 0.030, 65),
    "rg11": CableType("RG-11 coax", 0.41, 0.062, 140),
}


@dataclass(frozen=True, slots=True)
class CableLine:
    token: str  # preset slug, or the OD as text for custom cables
    label: str
    od: float
    count: int
    weight: float | None = None  # lb/ft of one cable; None when unknown
    weight_set: bool = False  # the weight was given in the cable list, not a preset default
    max_tension: float | None = None  # most one cable may be pulled with, lbf
    tension_set: bool = False  # the pulling limit was given in the cable list

    @property
    def options(self) -> str:
        """The ``:w=…:t=…`` part of the spec, for values given rather than taken from a preset."""
        text = f":{WEIGHT_PREFIX}{self.weight:g}" if self.weight_set else ""
        if self.tension_set:
            text += f":{TENSION_PREFIX}{self.max_tension:g}"
        return text

    @property
    def key(self) -> str:
        """What makes two lines the same cable: the type and any values given for it."""
        return self.token + self.options

    @property
    def spec(self) -> str:
        return f"{self.token}:{self.count}{self.options}"

    @property
    def weight_total(self) -> float | None:
        return None if self.weight is None else self.weight * self.count

    @property
    def area_each(self) -> float:
        return math.pi / 4 * self.od**2

    @property
    def area_total(self) -> float:
        return self.area_each * self.count


def parse_cables(spec: str) -> list[CableLine]:
    """Parse ``cat6:12/cat6a:4/0.28:3`` into cable lines.

    The part before the colon is a preset name or an outside diameter in inches.
    """
    tokens = [t for t in spec.strip().strip("/").split("/") if t]
    if not tokens:
        raise FillError("Add at least one cable.")
    if len(tokens) > MAX_LINES:
        raise FillError(f"Use at most {MAX_LINES} cable lines.")

    lines = []
    for item in tokens:
        name, sep, rest = item.partition(":")
        if not sep:
            raise FillError(f"“{item}” needs a count, e.g. {item}:4.")
        count_text, *options = rest.split(":")
        weight = tension = None
        for option in options:
            if option.lower().startswith(TENSION_PREFIX):
                tension = parse_tension(option)
            else:
                weight = parse_weight(option)
        try:
            count = int(count_text)
        except ValueError:
            raise FillError(f"“{count_text}” is not a valid cable count.") from None
        if not 1 <= count <= MAX_COUNT:
            raise FillError(f"Cable count must be between 1 and {MAX_COUNT}.")

        name = name.strip().lower()
        extras = ([f"{weight:g} lb/ft"] if weight is not None else []) + (
            [f"{tension:g} lbf max pull"] if tension is not None else []
        )
        if name in CABLE_TYPES:
            cable = CABLE_TYPES[name]
            label = ", ".join([cable.label, *extras])
            lines.append(
                CableLine(name, label, cable.od, count,
                          cable.weight if weight is None else weight, weight is not None,
                          cable.max_tension if tension is None else tension, tension is not None)
            )  # fmt: skip
            continue
        try:
            od = float(name)
        except ValueError:
            raise FillError(
                f"“{name}” is not a known cable type or an outside diameter in inches."
            ) from None
        if not (math.isfinite(od) and MIN_OD <= od <= MAX_OD):
            raise FillError(f"Outside diameter must be between {MIN_OD} and {MAX_OD} inches.")
        lines.append(
            CableLine(f"{od:g}", f"Custom {od:g} in OD", od, count, weight, weight is not None,
                      tension, tension is not None)
        )  # fmt: skip
    return lines


def parse_weight(text: str) -> float:
    """Read ``w=0.03`` (lb/ft of one cable)."""
    if not text.lower().startswith(WEIGHT_PREFIX):
        raise FillError(f"“{text}” is not understood; give a cable weight as w=0.03 (lb/ft).")
    value = text[len(WEIGHT_PREFIX) :]
    try:
        weight = float(value)
    except ValueError:
        raise FillError(f"“{value}” is not a valid cable weight in lb/ft.") from None
    if not (math.isfinite(weight) and 0 < weight <= MAX_WEIGHT):
        raise FillError(f"Cable weight must be more than 0 and at most {MAX_WEIGHT:g} lb/ft.")
    return weight


def parse_tension(text: str) -> float:
    """Read ``t=25`` (the most one cable may be pulled with, lbf)."""
    value = text[len(TENSION_PREFIX) :]
    try:
        tension = float(value)
    except ValueError:
        raise FillError(f"“{value}” is not a valid pulling limit in lbf.") from None
    if not (math.isfinite(tension) and 0 < tension <= MAX_TENSION):
        raise FillError(
            f"A cable’s pulling limit must be more than 0 and at most {MAX_TENSION:g} lbf."
        )
    return tension


def build_spec(rows: Iterable[dict[str, str]]) -> str:
    """Turn submitted form rows (cable, od, count) into a path spec; blank counts are skipped."""
    parts = []
    for row in rows:
        count = row.get("count", "").strip()
        if not count:
            continue
        cable = row.get("cable", "").strip()
        if cable == CUSTOM:
            od = row.get("od", "").strip()
            if not od:
                raise FillError("Enter an outside diameter for each custom cable.")
            cable = od
        weight = row.get("weight", "").strip()
        tension = row.get("tension", "").strip()
        part = f"{cable}:{count}"
        if weight:
            part += f":{WEIGHT_PREFIX}{weight}"
        if tension:
            part += f":{TENSION_PREFIX}{tension}"
        parts.append(part)
    return "/".join(parts)


def rows_from_lines(lines: Sequence[CableLine]) -> list[dict[str, str]]:
    return [
        {
            "cable": line.token if line.token in CABLE_TYPES else CUSTOM,
            "od": "" if line.token in CABLE_TYPES else line.token,
            "count": str(line.count),
            "weight": f"{line.weight:g}" if line.weight_set else "",
            "tension": f"{line.max_tension:g}" if line.tension_set else "",
        }
        for line in lines
    ]


# --- groups: lanes of a tray, subducts of a conduit -------------------------------------------

MAX_GROUPS = 12


@dataclass(frozen=True, slots=True)
class Group:
    """Cables belonging to one lane or subduct. ``header`` holds the colon-separated parts of
    the group's path segment (``subduct:solid:1.1:1.3`` gives ("solid", "1.1", "1.3")), or is
    None for the cables listed before the first header."""

    header: tuple[str, ...] | None
    lines: list[CableLine]


def parse_groups(spec: str, keyword: str) -> list[Group]:
    """Split a path spec at ``keyword:...`` segments. The first group (before any header) is
    always returned, empty or not; groups may be empty."""
    chunks: list[tuple[tuple[str, ...] | None, list[str]]] = [(None, [])]
    for segment in (s.strip() for s in spec.strip().strip("/").split("/")):
        if not segment:
            continue
        if segment.lower().startswith(f"{keyword}:"):
            chunks.append((tuple(part.strip() for part in segment.split(":")[1:]), []))
        else:
            chunks[-1][1].append(segment)
    if len(chunks) - 1 > MAX_GROUPS:
        raise FillError(f"Use at most {MAX_GROUPS} {keyword}s.")
    return [
        Group(header, parse_cables("/".join(segments)) if segments else [])
        for header, segments in chunks
    ]


def merge_lines(groups: Sequence[Sequence[CableLine]]) -> tuple[list[CableLine], list[list[int]]]:
    """Combine the cable lines of several groups into one list (for colours and the legend).

    Lines of the same cable type are merged and their counts added. Returns the merged lines
    and, for each group, the merged index of each of its lines.
    """
    merged: list[CableLine] = []
    positions: dict[str, int] = {}
    maps: list[list[int]] = []
    for lines in groups:
        mapping = []
        for line in lines:
            if line.key in positions:
                i = positions[line.key]
                merged[i] = replace(merged[i], count=merged[i].count + line.count)
            else:
                i = positions[line.key] = len(merged)
                merged.append(line)
            mapping.append(i)
        maps.append(mapping)
    return merged, maps


def _columns() -> dict[str, list[str]]:
    return {"cable": [], "od": [], "count": [], "weight": [], "tension": []}


def groups_from_query(query_string: str, header_keys: Sequence[str]) -> list[dict]:
    """Read a submitted form in document order into groups of cable rows.

    A form lists, for each group, its header fields (``header_keys``; the first starts a new
    group) followed by its cable rows (``cable``, ``od``, ``count``). Cables before the first
    header belong to the implicit first group, whose ``header`` is None.
    """
    columns: list[dict[str, list[str]]] = [_columns()]
    groups: list[dict] = [{"header": None}]
    for key, value in parse_qsl(query_string, keep_blank_values=True):
        if key == header_keys[0]:
            groups.append({"header": {key: value}})
            columns.append(_columns())
        elif key in header_keys:
            if groups[-1]["header"] is not None:
                groups[-1]["header"][key] = value
        elif key in columns[-1]:
            columns[-1][key].append(value)
    for group, cols in zip(groups, columns, strict=True):
        n = len(cols["cable"])
        weights = cols["weight"] + [""] * (n - len(cols["weight"]))  # optional columns
        tensions = cols["tension"] + [""] * (n - len(cols["tension"]))
        group["rows"] = [
            {"cable": cable, "od": od, "count": count, "weight": weight, "tension": tension}
            for cable, od, count, weight, tension in zip(
                cols["cable"], cols["od"], cols["count"], weights, tensions, strict=False
            )
        ]
    if len(groups) - 1 > MAX_GROUPS:
        raise FillError(f"Use at most {MAX_GROUPS} {header_keys[0].split('_')[0]}s.")
    return groups


def groups_spec(groups: Sequence[dict], header_segment: Callable[[dict], str]) -> str:
    """Turn submitted groups into a path spec (see ``parse_groups``)."""
    parts = []
    for group in groups:
        if group["header"] is not None:
            parts.append(header_segment(group["header"]))
        cables = build_spec(group["rows"])
        if cables:
            parts.append(cables)
    return "/".join(parts)


def lines_spec(lines: Sequence[CableLine]) -> str:
    return "/".join(line.spec for line in lines)


@dataclass(frozen=True)
class Compartment:
    """One separately checked space: a tray lane or a subduct."""

    label: str
    detail: str
    lines: list[CableLine]
    container_area: float  # sq in
    limit_pct: float
    target_pct: float | None = None
    kind: str = ""  # "lane", "solid" or "mesh"
    inner: float = 0.0  # lane width, or subduct inside diameter (in)
    outer: float = 0.0  # subduct outside diameter (in)

    @property
    def total_count(self) -> int:
        return sum(line.count for line in self.lines)

    @property
    def cable_area(self) -> float:
        return sum(line.area_total for line in self.lines)

    @property
    def fill_pct(self) -> float:
        return self.cable_area / self.container_area * 100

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
    def max_area(self) -> float:
        return self.container_area * self.limit_pct / 100

    @property
    def remaining_area(self) -> float:
        return self.max_area - self.cable_area

    @property
    def contents(self) -> str:
        if not self.lines:
            return "empty"
        return ", ".join(f"{line.label} × {line.count}" for line in self.lines)
