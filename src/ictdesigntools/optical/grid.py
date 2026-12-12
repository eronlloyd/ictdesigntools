"""Wavelength grids for WDM: where channels may sit, and whether a channel plan fits.

* DWDM, ITU-T G.694.1 (10/2020): every grid is anchored at 193.1 THz. A fixed grid puts
  channels at ``193.1 + n × spacing`` THz for a spacing of 12.5, 25, 50 or 100 GHz. The
  flexible grid puts a slot's center at ``193.1 + n × 0.00625`` THz and gives it a width of
  ``m × 12.5`` GHz (n an integer, m a positive integer).
* CWDM, ITU-T G.694.2 (12/2003): 18 nominal center wavelengths from 1271 nm to 1611 nm, 20 nm
  apart.
* Spectral bands O, E, S, C, L and U, as ITU-T G-series Supplement 39 names them.

Frequencies are in THz and wavelengths in nm (in vacuum), converted with c = 299 792 458 m/s.

>>> round(frequency_thz(0, 100), 4), round(frequency_thz(-1, 100), 4)
(193.1, 193.0)
>>> round(wavelength_nm(193.1), 2)
1552.52
>>> s = Slot(0, 4)  # 50 GHz wide, centered on 193.1 THz
>>> round(s.lower_thz, 3), round(s.upper_thz, 3)
(193.075, 193.125)
>>> slot_at(193.1375, 75)
Slot(n=6, m=6)
>>> band(1550)
'C'
>>> cwdm_channels()[:3]
(1271, 1291, 1311)
>>> len(fixed_grid(100, "C"))
42
"""

import math
from dataclasses import dataclass
from itertools import combinations

from ..errors import ICTDesignError

LIGHT = 299_792_458.0  # m/s
ANCHOR_THZ = 193.1
FIXED_SPACINGS_GHZ = (12.5, 25.0, 50.0, 100.0)
FLEX_CENTER_STEP_GHZ = 6.25
FLEX_WIDTH_STEP_GHZ = 12.5
CWDM_FIRST_NM = 1271
CWDM_SPACING_NM = 20
CWDM_COUNT = 18

# Spectral bands, (lower, upper) wavelength in nm (ITU-T G-series Supplement 39).
BANDS: dict[str, tuple[float, float]] = {
    "O": (1260.0, 1360.0),
    "E": (1360.0, 1460.0),
    "S": (1460.0, 1530.0),
    "C": (1530.0, 1565.0),
    "L": (1565.0, 1625.0),
    "U": (1625.0, 1675.0),
}

_TOL = 1e-6  # THz: half a megahertz, well below any grid step


class GridError(ICTDesignError):
    """A frequency, wavelength or slot that is not on its grid."""


def wavelength_nm(frequency_thz: float) -> float:
    """The vacuum wavelength of ``frequency_thz``."""
    if frequency_thz <= 0:
        raise GridError("A frequency must be positive.")
    return LIGHT / (frequency_thz * 1e12) * 1e9


def frequency_thz_at(wavelength_nm_: float) -> float:
    """The frequency of a vacuum wavelength in nm."""
    if wavelength_nm_ <= 0:
        raise GridError("A wavelength must be positive.")
    return LIGHT / (wavelength_nm_ * 1e-9) / 1e12


def spacing_nm(spacing_ghz: float, at_nm: float = 1550.0) -> float:
    """A frequency spacing expressed in nm near ``at_nm`` (Δλ ≈ λ²·Δf / c)."""
    return at_nm**2 * 1e-9 * spacing_ghz * 1e9 / LIGHT


def _check_spacing(spacing_ghz: float) -> None:
    if spacing_ghz not in FIXED_SPACINGS_GHZ:
        raise GridError(
            f"G.694.1 fixed grids have spacings of "
            f"{', '.join(f'{s:g}' for s in FIXED_SPACINGS_GHZ)} GHz, not {spacing_ghz:g}."
        )


def frequency_thz(n: int, spacing_ghz: float = 100.0) -> float:
    """Channel ``n`` of a G.694.1 fixed grid: ``193.1 + n × spacing``."""
    _check_spacing(spacing_ghz)
    return ANCHOR_THZ + n * spacing_ghz / 1000


def channel_number(frequency_thz_: float, spacing_ghz: float = 100.0) -> int:
    """The n of a frequency on a fixed grid; raises GridError when it is off the grid."""
    _check_spacing(spacing_ghz)
    n = round((frequency_thz_ - ANCHOR_THZ) * 1000 / spacing_ghz)
    if abs(frequency_thz(n, spacing_ghz) - frequency_thz_) > _TOL:
        raise GridError(f"{frequency_thz_:g} THz is not on the {spacing_ghz:g} GHz grid.")
    return n


def _band_thz(band_name: str) -> tuple[float, float]:
    try:
        lo_nm, hi_nm = BANDS[band_name.upper()]
    except KeyError:
        raise GridError(f"No band {band_name!r}; use one of {', '.join(BANDS)}.") from None
    return frequency_thz_at(hi_nm), frequency_thz_at(lo_nm)


def band(wavelength_nm_: float) -> str:
    """The spectral band holding a wavelength; a band edge belongs to the band above it."""
    for name, (lo, hi) in BANDS.items():
        if lo <= wavelength_nm_ < hi:
            return name
    raise GridError(f"{wavelength_nm_:g} nm is outside the O to U bands (1260 to 1675 nm).")


def fixed_grid(spacing_ghz: float = 100.0, band_name: str = "C",
               lower_thz: float | None = None,
               upper_thz: float | None = None) -> tuple[float, ...]:  # fmt: skip
    """Every channel frequency of a fixed grid whose whole width, ``spacing_ghz``, fits in a
    band (or between ``lower_thz`` and ``upper_thz``), lowest frequency first."""
    _check_spacing(spacing_ghz)
    lo, hi = _band_thz(band_name)
    lo = lo if lower_thz is None else lower_thz
    hi = hi if upper_thz is None else upper_thz
    half = spacing_ghz / 2000
    first = math.ceil((lo + half - ANCHOR_THZ) * 1000 / spacing_ghz - 1e-9)
    last = math.floor((hi - half - ANCHOR_THZ) * 1000 / spacing_ghz + 1e-9)
    return tuple(frequency_thz(n, spacing_ghz) for n in range(first, last + 1))


@dataclass(frozen=True, slots=True)
class Slot:
    """A G.694.1 flexible-grid frequency slot: center ``193.1 + n × 6.25 GHz``, width
    ``m × 12.5 GHz``."""

    n: int
    m: int

    def __post_init__(self):
        if self.m < 1:
            raise GridError("A slot's m must be at least 1 (12.5 GHz).")

    @property
    def center_thz(self) -> float:
        return ANCHOR_THZ + self.n * FLEX_CENTER_STEP_GHZ / 1000

    @property
    def width_ghz(self) -> float:
        return self.m * FLEX_WIDTH_STEP_GHZ

    @property
    def lower_thz(self) -> float:
        return self.center_thz - self.width_ghz / 2000

    @property
    def upper_thz(self) -> float:
        return self.center_thz + self.width_ghz / 2000

    @property
    def center_nm(self) -> float:
        return wavelength_nm(self.center_thz)

    def overlaps(self, other: Slot) -> bool:
        """Whether two slots share any spectrum (touching edges do not)."""
        return self.lower_thz < other.upper_thz - _TOL and other.lower_thz < self.upper_thz - _TOL


def slot_at(center_thz: float, width_ghz: float) -> Slot:
    """The flexible-grid slot with this center and width; raises GridError when either is not
    a whole number of grid steps."""
    n = round((center_thz - ANCHOR_THZ) * 1000 / FLEX_CENTER_STEP_GHZ)
    m = round(width_ghz / FLEX_WIDTH_STEP_GHZ)
    if abs(n * FLEX_CENTER_STEP_GHZ / 1000 + ANCHOR_THZ - center_thz) > _TOL:
        raise GridError(f"A center of {center_thz:g} THz is not on the 6.25 GHz flexible grid.")
    if m < 1 or abs(m * FLEX_WIDTH_STEP_GHZ - width_ghz) > 1e-6:
        raise GridError(f"A width of {width_ghz:g} GHz is not a multiple of 12.5 GHz.")
    return Slot(n, m)


def fixed_slot(n: int, spacing_ghz: float = 100.0) -> Slot:
    """Channel ``n`` of a fixed grid as the flexible-grid slot it occupies."""
    return slot_at(frequency_thz(n, spacing_ghz), spacing_ghz)


def cwdm_channels() -> tuple[int, ...]:
    """The 18 G.694.2 CWDM nominal center wavelengths, in nm."""
    return tuple(CWDM_FIRST_NM + i * CWDM_SPACING_NM for i in range(CWDM_COUNT))


def cwdm_channel(wavelength_nm_: float) -> int:
    """The G.694.2 nominal center a wavelength belongs to, when it lies within half a spacing;
    raises GridError otherwise."""
    for c in cwdm_channels():
        if abs(wavelength_nm_ - c) < CWDM_SPACING_NM / 2:
            return c
    raise GridError(f"{wavelength_nm_:g} nm is outside the CWDM grid (1261 to 1621 nm).")


def check_plan(slots, band_name: str | None = "C",
               lower_thz: float | None = None,
               upper_thz: float | None = None) -> list[str]:  # fmt: skip
    """Problems with a DWDM channel plan: slots that overlap, or that fall outside the band
    (or the ``lower_thz``/``upper_thz`` limits). An empty list means the plan fits."""
    slots = list(slots)
    lo = hi = None
    if band_name:
        lo, hi = _band_thz(band_name)
    lo = lo if lower_thz is None else lower_thz
    hi = hi if upper_thz is None else upper_thz
    where = f"the {band_name} band" if band_name and lower_thz is upper_thz is None else "limits"
    problems = []
    ordered = sorted(slots, key=lambda s: s.lower_thz)
    for a, b in combinations(ordered, 2):
        if a.overlaps(b):
            problems.append(f"Slots at {a.center_thz:.5f} and {b.center_thz:.5f} THz overlap.")
    for s in ordered:
        below = lo is not None and s.lower_thz < lo - _TOL
        above = hi is not None and s.upper_thz > hi + _TOL
        if below or above:
            problems.append(f"The slot at {s.center_thz:.5f} THz falls outside {where}.")
    return problems
