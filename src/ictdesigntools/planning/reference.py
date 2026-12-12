"""The reference data the planning modules read from ``data/planning.toml``: the BICSI 002
availability classes, the compute systems a rack holds, and planning defaults.

>>> c = availability_class("F3")
>>> c.ups_redundancy, c.cooling_redundancy, c.paths, c.fuel_hours
('N+1', 'N+1', 2, 72)
>>> s = system("dgx-b200")
>>> s.node_kw, s.liquid_fraction
(14.3, 0.0)
>>> default("racks-per-row").value
18
"""

from dataclasses import dataclass

from ..data import rows
from ..errors import ICTDesignError

__all__ = ["CLASSES", "PlanningError", "AvailabilityClass", "System", "Default",
           "availability_class", "availability_classes", "system", "systems", "default",
           "defaults"]  # fmt: skip

CLASSES = ("F0", "F1", "F2", "F3", "F4")


class PlanningError(ICTDesignError):
    """A requirement or module that cannot be planned: an unknown class or system, or a
    requirement that does not say how much compute it needs."""


@dataclass(frozen=True, slots=True)
class AvailabilityClass:
    """A BICSI 002 availability class: whether it has a UPS and a standby generator, the
    redundancy of UPS modules, generators and cooling units, its distribution paths, its
    entrance rooms and its on-site fuel in hours. ``verified`` is False until the row is
    checked against the standard."""

    slug: str
    name: str
    ups: bool
    generator: bool
    ups_redundancy: str
    generator_redundancy: str
    cooling_redundancy: str
    paths: int
    entrance_rooms: int
    verified: bool
    source: str
    fuel_hours: float = 0.0

    @property
    def label(self) -> str:
        """The class as BICSI writes it: ``F3``."""
        return self.slug.upper()


@dataclass(frozen=True, slots=True)
class System:
    """A compute system of ``data/superpods.toml`` and what a rack of it takes: one node's
    power and weight, or a rack-scale system's power, the share of its heat removed by
    liquid, and the rack's footprint."""

    slug: str
    name: str
    width_mm: float
    depth_mm: float
    source: str
    liquid_fraction: float = 0.0
    node_kw: float | None = None
    node_weight_kg: float | None = None
    rack_kw: float | None = None


@dataclass(frozen=True, slots=True)
class Default:
    """A planning default: its ``value`` in the unit its slug names, and why."""

    slug: str
    value: float
    source: str


def availability_classes() -> dict[str, AvailabilityClass]:
    """Every availability class, by label (``F0`` to ``F4``)."""
    keys = set(AvailabilityClass.__dataclass_fields__)
    found = [AvailabilityClass(**{k: v for k, v in r.items() if k in keys})
             for r in rows("planning", "availability_class")]  # fmt: skip
    return {c.label: c for c in found}


def availability_class(label: str) -> AvailabilityClass:
    """An availability class by its label, ``F0`` to ``F4`` (``f3`` and ``3`` also work)."""
    key = str(label).upper()
    key = key if key.startswith("F") else f"F{key}"
    found = availability_classes().get(key)
    if found is None:
        raise PlanningError(f"Availability class must be one of {', '.join(CLASSES)}, "
                            f"not “{label}”.")  # fmt: skip
    return found


def systems() -> dict[str, System]:
    """Every compute system with rack data, by slug."""
    keys = set(System.__dataclass_fields__)
    return {r["slug"]: System(**{k: v for k, v in r.items() if k in keys})
            for r in rows("planning", "system")}  # fmt: skip


def system(slug: str) -> System:
    """A compute system's rack data by its slug in ``data/superpods.toml``."""
    found = systems().get(slug)
    if found is None:
        raise PlanningError(f"No rack data for “{slug}” in data/planning.toml; use one of "
                            f"{', '.join(sorted(systems()))}, or give the rack's it_kw to "
                            "Compute.")  # fmt: skip
    return found


def defaults() -> dict[str, Default]:
    """Every planning default, by slug."""
    return {r["slug"]: Default(r["slug"], r["value"], r["source"])
            for r in rows("planning", "default")}  # fmt: skip


def default(slug: str) -> Default:
    """A planning default by its slug."""
    found = defaults().get(slug)
    if found is None:
        raise KeyError(f"No planning default “{slug}” in data/planning.toml.")
    return found
