"""Optical transmission media: fiber categories and their limits, from ``data/fibers.toml``.

``copper.media`` holds the copper cable categories the same way.

Single-mode categories follow the ITU-T Recommendations (G.652, G.653, G.654, G.655, G.656 and
G.657); multimode follows G.651.1 and the ISO/IEC 11801 / TIA OM categories. Each value is the
category's limit for cabled fiber (a maximum attenuation, a dispersion bound, a PMD link design
value), so a design that meets it meets the category; a product's datasheet is usually better.

>>> f = fiber("G.652.D")
>>> f.attenuation_db_per_km(1310), f.attenuation_db_per_km(1550)
(0.4, 0.3)
>>> f.pmd_ps(100)
2.0
>>> fiber("g657b3").min_bend_radius_mm
5

Each category also carries its name in the IEC sectional specifications (IEC 60793-2-50 for
single-mode, IEC 60793-2-10 for multimode), and ``fiber()`` finds it by either name or by
the one the IEC used before:

>>> f.iec, f.iec_former
('B-652.D', 'B1.3')
>>> fiber("B6_a2").name, fiber("A1-OM4").name
('ITU-T G.657.A2', 'OM4')
>>> [round(d, 2) for d in fiber("g656").dispersion_ps_per_nm_km(1550)]
[3.6, 9.28]

A structured-cabling design budgets with the ANSI/TIA-568.3 maxima for its cable family
instead, which ``cabling_attenuation_db_per_km`` gives (``cabling.channels`` uses them):

>>> cabling_attenuation_db_per_km("smf", 1310), cabling_attenuation_db_per_km("mmf", 850)
(1.0, 3.5)

Dispersion is a range, not one number, because a category allows any fiber inside its limits.
Where a category gives a zero-dispersion wavelength range and a maximum slope there, the range
comes from the usual approximation for standard single-mode fiber,
``D(λ) = S0/4 · (λ - λ0⁴/λ³)`` ps/(nm·km), taken at the ends of the λ0 range with the slope
between zero and its maximum. Where it gives bounding curves, those are used.
"""

import math
import re
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

from ..data import rows
from ..errors import ICTDesignError

MODES = ("single", "multi")


class FiberError(ICTDesignError):
    """An unknown fiber category, or a wavelength the category does not cover."""


@dataclass(frozen=True, slots=True)
class Band:
    """A maximum attenuation coefficient over a wavelength range (from == to for one)."""

    from_nm: float
    to_nm: float
    db_per_km: float

    def holds(self, nm: float) -> bool:
        return self.from_nm <= nm <= self.to_nm


@dataclass(frozen=True, slots=True)
class Bend:
    """A macrobending loss limit: at most ``max_db`` for ``turns`` turns at ``radius_mm``."""

    radius_mm: float
    turns: int
    nm: float
    max_db: float


@dataclass(frozen=True, slots=True)
class Fiber:
    slug: str
    name: str
    mode: str
    source: str
    attenuation: tuple[Band, ...]
    macrobend: tuple[Bend, ...] = ()
    mfd_nm: float = 0.0
    mfd_um: tuple[float, float] | None = None
    mfd_tolerance_um: float = 0.0
    cutoff_nm: float = 0.0
    core_um: float = 0.0
    lambda0_nm: tuple[float, float] | None = None
    s0_max_ps_per_nm2_km: float = 0.0
    s1550_max_ps_per_nm2_km: float = 0.0
    d_min: tuple[tuple[float, float], ...] = ()
    d_max: tuple[tuple[float, float], ...] = ()
    dispersion_sign: str = ""  # "either" when the bounds hold for D or -D (G.655.C)
    pmdq_ps_per_sqrt_km: float = 0.0
    obw_850_mhz_km: float = 0.0
    obw_1300_mhz_km: float = 0.0
    emb_850_mhz_km: float = 0.0
    emb_953_mhz_km: float = 0.0
    iec: str = ""  # IEC 60793-2-50 / 60793-2-10 name: B-652.D, A1-OM4
    iec_former: str = ""  # its name before the current edition: B1.3, A1a.3
    iec_source: str = ""

    @property
    def single_mode(self) -> bool:
        return self.mode == "single"

    def attenuation_db_per_km(self, nm: float) -> float:
        """The maximum cable attenuation coefficient at ``nm``: the narrowest range that holds
        it. Raises ``FiberError`` when the category sets none there."""
        held = [b for b in self.attenuation if b.holds(nm)]
        if not held:
            covered = ", ".join(
                f"{b.from_nm:g}" if b.from_nm == b.to_nm else f"{b.from_nm:g}-{b.to_nm:g}"
                for b in self.attenuation
            )
            raise FiberError(f"{self.name} sets no attenuation at {nm:g} nm (only {covered} nm).")
        return min(held, key=lambda b: (b.to_nm - b.from_nm, b.db_per_km)).db_per_km

    def dispersion_ps_per_nm_km(self, nm: float) -> tuple[float, float] | None:
        """The (lowest, highest) chromatic dispersion coefficient the category allows at ``nm``,
        ps/(nm·km), or None when it sets no limit there. A category whose bounds hold for
        either sign (G.655.C) returns the positive range."""
        lo, hi = _along(self.d_min, nm), _along(self.d_max, nm)
        if (lo is None or hi is None) and self.lambda0_nm and self.s0_max_ps_per_nm2_km:
            ends = [_slope_model(self.s0_max_ps_per_nm2_km, l0, nm) for l0 in self.lambda0_nm]
            lo = min([*ends, 0.0]) if lo is None else lo
            hi = max([*ends, 0.0]) if hi is None else hi
        if lo is None and hi is None:
            return None
        if lo is None:  # a maximum only (G.654.A to D)
            lo = min(0.0, hi)
        if hi is None:
            hi = lo
        return (lo, hi)

    def max_dispersion_ps_per_nm_km(self, nm: float) -> float | None:
        """The largest dispersion magnitude allowed at ``nm``: the worst case for a link."""
        found = self.dispersion_ps_per_nm_km(nm)
        return None if found is None else max(abs(found[0]), abs(found[1]))

    def pmd_ps(self, length_km: float) -> float:
        """The PMD link design value for ``length_km``: PMDQ grows with the square root of the
        length, as the differential group delay of concatenated sections adds in quadrature."""
        if length_km < 0:
            raise FiberError("Length cannot be negative.")
        return self.pmdq_ps_per_sqrt_km * math.sqrt(length_km)

    @property
    def min_bend_radius_mm(self) -> float | None:
        """The smallest radius the category sets a macrobending limit at."""
        return min((b.radius_mm for b in self.macrobend), default=None)

    def bend_limits(self, radius_mm: float) -> tuple[Bend, ...]:
        """The macrobending limits that apply at ``radius_mm``: those set at the smallest
        specified radius not below it. Empty when ``radius_mm`` is tighter than any."""
        radii = sorted({b.radius_mm for b in self.macrobend if b.radius_mm <= radius_mm})
        if not radii:
            return ()
        return tuple(b for b in self.macrobend if b.radius_mm == radii[-1])


def _slope_model(s0: float, lambda0: float, nm: float) -> float:
    return s0 / 4 * (nm - lambda0**4 / nm**3)


def _along(points: tuple[tuple[float, float], ...], nm: float) -> float | None:
    """The straight-line value along ``points`` at ``nm``, or None outside them."""
    if not points:
        return None
    if len(points) == 1:
        return points[0][1] if points[0][0] == nm else None
    for (x0, y0), (x1, y1) in pairwise(points):
        if x0 <= nm <= x1:
            return y0 if x1 == x0 else y0 + (y1 - y0) * (nm - x0) / (x1 - x0)
    return None


def _pair(v) -> tuple[float, float] | None:
    return None if v is None else (float(v[0]), float(v[1]))


@cache
def _all() -> dict[str, Fiber]:
    out = {}
    for row in rows("fibers", "fiber"):
        r = dict(row)
        bands = tuple(Band(b["nm"][0], b["nm"][1], b["db_per_km"]) for b in r.pop("attenuation"))
        bends = tuple(Bend(**b) for b in r.pop("macrobend", ()))
        f = Fiber(
            attenuation=bands,
            macrobend=bends,
            mfd_um=_pair(r.pop("mfd_um", None)),
            lambda0_nm=_pair(r.pop("lambda0_nm", None)),
            d_min=tuple(_pair(p) for p in r.pop("d_min", ())),
            d_max=tuple(_pair(p) for p in r.pop("d_max", ())),
            **r,
        )
        if f.mode not in MODES:
            raise FiberError(f"{f.slug}: mode must be one of {MODES}.")
        out[f.slug] = f
    return out


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower().removeprefix("itu-t").strip())


@cache
def _index() -> dict[str, str]:
    found = {}
    for f in _all().values():
        found[_key(f.slug)] = f.slug
        found[_key(f.name)] = f.slug
        for alias in (f.iec, f.iec_former):
            if alias:
                found[_key(alias)] = f.slug
    return found


def fibers(mode: str = "") -> tuple[Fiber, ...]:
    """Every category, or only ``mode`` ("single" or "multi")."""
    return tuple(f for f in _all().values() if not mode or f.mode == mode)


def fiber(name: str) -> Fiber:
    """A category by slug or name, written any common way: ``g652d``, ``G.652.D``,
    ``ITU-T G.652.D``, ``OM4``, or by its IEC name, current or former: ``B-652.D``, ``B1.3``,
    ``A1-OM4``."""
    slug = _index().get(_key(name))
    if slug is None:
        known = ", ".join(f.name for f in _all().values())
        raise FiberError(f"“{name}” is not a known fiber category (use {known}).")
    return _all()[slug]


def for_bend_radius(radius_mm: float) -> tuple[Fiber, ...]:
    """The single-mode categories with a macrobending limit at ``radius_mm`` or tighter, so
    rated for bends that tight."""
    return tuple(
        f for f in fibers("single")
        if f.min_bend_radius_mm is not None and f.min_bend_radius_mm <= radius_mm
    )  # fmt: skip


# --- cabling design maxima -----------------------------------------------------------------

CABLE_FAMILIES = ("mmf", "smf", "smf-osp")


@cache
def _cabling() -> dict[tuple[str, int], float]:
    return {(r["family"], r["nm"]): r["db_per_km"] for r in rows("fibers", "cabling")}


def cabling_attenuation_db_per_km(family: str, nm: float) -> float:
    """The ANSI/TIA-568.3 maximum cabled attenuation a design budgets with, for a cable
    ``family`` (``mmf``, ``smf`` for premises single-mode, ``smf-osp`` for outside plant), at
    the tabulated wavelength nearest ``nm``."""
    table = _cabling()
    bands = [w for f, w in table if f == family]
    if not bands:
        raise FiberError(f"“{family}” is not a cable family (use {', '.join(CABLE_FAMILIES)}).")
    return table[(family, min(bands, key=lambda w: abs(w - nm)))]
