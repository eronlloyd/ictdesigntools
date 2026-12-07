"""Clear space around racks, cabinets and electrical equipment.

A ``Clearance`` is the space kept in front of, behind and beside a rack, measured from its outer
faces. Published ones come from ``data/clearances.toml`` (``clearance(slug)``); custom ones are
made directly. ``working_space`` gives the NFPA 70 (NEC) 110.26(A) working space in front of
electrical equipment (a rack-mounted UPS or a PDU panel with live parts) as a ``Clearance``.

``zones(width, depth, clearance)`` turns a clearance into rectangles around a footprint, so the
plan drawings can tint them and the layout checks can test them for overlaps.

>>> c = clearance("tia-569-equipment-room")
>>> c.front_mm, c.rear_mm
(900.0, 600.0)
>>> working_space(277, condition=2).front_mm
1000.0
"""

from dataclasses import dataclass
from functools import cache

from ..data import LENGTH_MM, rows, value

SIDES = ("front", "rear", "left", "right")


@dataclass(frozen=True, slots=True)
class Clearance:
    """Clear space in mm on each side of a rack: ``front`` is the side the equipment faces, and
    ``left`` and ``right`` are as seen from the front. ``width_mm`` and ``height_mm`` are the
    least width and height of the front space (NEC working space), when the source sets one."""

    front_mm: float = 0.0
    rear_mm: float = 0.0
    left_mm: float = 0.0
    right_mm: float = 0.0
    name: str = ""
    slug: str = ""
    source: str = ""
    width_mm: float | None = None
    height_mm: float | None = None

    def __post_init__(self):
        if min(self.front_mm, self.rear_mm, self.left_mm, self.right_mm) < 0:
            raise ValueError("A clearance cannot be negative.")

    def side(self, name: str) -> float:
        if name not in SIDES:
            raise ValueError(f"Side must be one of {', '.join(SIDES)}, not “{name}”.")
        return getattr(self, f"{name}_mm")

    def union(self, other: Clearance) -> Clearance:
        """The larger of the two on every side: what meets both."""
        return Clearance(
            *(max(self.side(s), other.side(s)) for s in SIDES),
            name=" + ".join(n for n in (self.name, other.name) if n),
            slug="+".join(n for n in (self.slug, other.slug) if n),
            source="; ".join(n for n in (self.source, other.source) if n),
            width_mm=max(self.width_mm or 0, other.width_mm or 0) or None,
            height_mm=max(self.height_mm or 0, other.height_mm or 0) or None,
        )  # fmt: skip


@dataclass(frozen=True, slots=True)
class Zone:
    """A clearance rectangle beside a footprint, in the footprint's own frame: x across the
    front (0 at the left as seen from the front), y from the front face (0) to the rear
    (positive), so the front zone has negative y."""

    side: str
    x: float
    y: float
    w: float
    h: float


def zones(width: float, depth: float, c: Clearance) -> list[Zone]:
    """The clearance around a ``width`` × ``depth`` footprint as rectangles, front zone first.
    The front zone is at least ``c.width_mm`` wide (centered), as NEC working space is."""
    out = []
    if c.front_mm:
        w = max(width, c.width_mm or 0)
        out.append(Zone("front", (width - w) / 2, -c.front_mm, w, c.front_mm))
    if c.rear_mm:
        out.append(Zone("rear", 0.0, depth, width, c.rear_mm))
    if c.left_mm:
        out.append(Zone("left", -c.left_mm, 0.0, c.left_mm, depth))
    if c.right_mm:
        out.append(Zone("right", width, 0.0, c.right_mm, depth))
    return out


def _mm(row, key) -> float:
    return value(row, key, LENGTH_MM) or 0.0


@cache
def clearances() -> dict[str, Clearance]:
    """The published and generic clearances in ``data/clearances.toml``, by slug."""
    return {
        r["slug"]: Clearance(_mm(r, "front"), _mm(r, "rear"), _mm(r, "left"), _mm(r, "right"),
                             name=r["name"], slug=r["slug"], source=r["source"])
        for r in rows("clearances", "clearance")
    }  # fmt: skip


def clearance(slug: str) -> Clearance:
    """The clearance ``slug`` from ``data/clearances.toml``."""
    try:
        return clearances()[slug]
    except KeyError:
        raise ValueError(f"Unknown clearance “{slug}”.") from None


def working_space(volts_to_ground: float, condition: int = 1) -> Clearance:
    """NEC 110.26(A) working space in front of electrical equipment at ``volts_to_ground``
    (nominal; 120 for 208Y/120 V, 277 for 480Y/277 V) under ``condition`` 1, 2 or 3."""
    if condition not in (1, 2, 3):
        raise ValueError("The NEC condition is 1, 2 or 3.")
    if volts_to_ground <= 0:
        raise ValueError("The voltage to ground must be positive.")
    for r in sorted(rows("clearances", "working_space"), key=lambda r: r["volts_max"]):
        if volts_to_ground <= r["volts_max"]:
            return Clearance(front_mm=_mm(r, f"condition{condition}"), name=r["name"],
                             slug=r["slug"], source=r["source"], width_mm=_mm(r, "width"),
                             height_mm=_mm(r, "height"))  # fmt: skip
    raise ValueError(f"No NEC 110.26 working space row covers {volts_to_ground:g} V to ground.")


__all__ = ["SIDES", "Clearance", "Zone", "clearance", "clearances", "working_space", "zones"]
