"""Optical loss budget and optical power budget, using ITU-T terminology.

Terms follow ITU-T G.957 / G.959.1 / G.984.2 and the system-design guidance in G.Sup39:

* Reference points: **S** (just after the transmitter's optical connector) and **R** (just
  before the receiver's); the *optical path* is everything between them.
* **Mean launched power** (``P_min`` .. ``P_max``) at S, **receiver sensitivity** (``S_rx``, the
  minimum mean received power) and **receiver overload** (``P_ovl``, the maximum) at R.
* **Attenuation** of the optical path, in dB. The *attenuation range* a system supports is
  ``A_min = P_max - P_ovl`` to ``A_max = P_min - S_rx - P_pen - M``, with ``P_pen`` the maximum
  optical path penalty and ``M`` a margin.
* **Link (path) attenuation**, the worst-case sum for a planned link (G.Sup39):
  ``A = alpha * L + n_s * a_s + n_c * a_c + A_other + M_c`` with ``alpha`` the fiber
  attenuation coefficient (dB/km), ``L`` the length, ``a_s`` / ``a_c`` the mean splice and
  connector attenuations, and ``M_c`` the cable margin.

The defaults below are planning values, not figures from a Recommendation: take the numbers
that apply to your fiber, components and equipment from their datasheets. The equipment-class
presets are typical figures for GPON classes B+ and C+ (ITU-T G.984.2) and for common Ethernet
optics (vendor datasheets); check each against the module actually used.
"""

import math
from dataclasses import dataclass
from typing import Literal

from ..errors import ICTDesignError
from .components import PLANNING_CONNECTION_DB, PLANNING_SPLICE_DB
from .media import FiberError, fiber


class OpticalError(ICTDesignError):
    """Raised when optical budget inputs are out of range or inconsistent."""


def check(value: float, what: str, low: float, high: float) -> float:
    """Return ``value`` if it is a finite number from ``low`` to ``high``, else raise."""
    if not math.isfinite(value) or not low <= value <= high:
        raise OpticalError(f"{what.capitalize()} must be between {low:g} and {high:g}.")
    return value


def g(value: float) -> str:
    return f"{round(value, 4):g}"


# --- optical loss budget -----------------------------------------------------------------------

# Planning attenuation coefficients for single-mode fiber (ITU-T G.652.D class), dB/km. Cable
# maxima in vendor datasheets run about 0.36-0.40 at 1310 nm and 0.22-0.28 at 1550 nm.
WAVELENGTHS = {
    1310: ("1310 nm (O-band)", 0.40),
    1490: ("1490 nm", 0.30),
    1550: ("1550 nm (C-band)", 0.28),
    1625: ("1625 nm (L-band)", 0.30),
}
# Deprecated aliases of optical.components.PLANNING_CONNECTION_DB and PLANNING_SPLICE_DB, kept
# for one release.
CONNECTOR_LOSS = PLANNING_CONNECTION_DB
SPLICE_LOSS = PLANNING_SPLICE_DB
DEFAULT_MARGIN = 3.0  # dB cable margin M_c
# Typical maximum insertion loss of planar (PLC) splitters, dB.
SPLITTERS = {
    "none": 0.0,
    "1x2": 4.0,
    "1x4": 7.4,
    "1x8": 10.7,
    "1x16": 14.0,
    "1x32": 17.4,
    "1x64": 21.0,
}


@dataclass(frozen=True, slots=True)
class LossInput:
    """A planned link. ``None`` coefficients and losses take the planning values above."""

    wavelength_nm: int
    length_km: float = 0.0
    attenuation_db_per_km: float | None = None
    connector_count: int = 0
    connector_loss_db: float | None = None
    splice_count: int = 0
    splice_loss_db: float | None = None
    splitter: str = "none"
    other_loss_db: float = 0.0
    margin_db: float = DEFAULT_MARGIN
    budget_db: float | None = None  # attenuation available from the power budget, if known
    fiber: str = ""  # an optical.media category; its maximum coefficient replaces the default

    def __post_init__(self):
        if self.wavelength_nm not in WAVELENGTHS:
            raise OpticalError(
                f"“{self.wavelength_nm}” is not a supported wavelength "
                f"(use {', '.join(map(str, WAVELENGTHS))})."
            )
        if self.splitter not in SPLITTERS:
            raise OpticalError(
                f"“{self.splitter}” is not a supported splitter (use {', '.join(SPLITTERS)})."
            )
        check(self.length_km, "fiber length (km)", 0, 500)
        if self.fiber:
            try:
                fiber(self.fiber).attenuation_db_per_km(self.wavelength_nm)
            except FiberError as e:
                raise OpticalError(str(e)) from None
        if self.attenuation_db_per_km is not None:
            check(self.attenuation_db_per_km, "attenuation coefficient (dB/km)", 0.01, 5)
        check(self.connector_count, "connector count", 0, 200)
        if self.connector_loss_db is not None:
            check(self.connector_loss_db, "connector loss (dB)", 0, 5)
        check(self.splice_count, "splice count", 0, 2000)
        if self.splice_loss_db is not None:
            check(self.splice_loss_db, "splice loss (dB)", 0, 5)
        check(self.other_loss_db, "other loss (dB)", 0, 100)
        check(self.margin_db, "margin (dB)", 0, 30)
        if self.budget_db is not None:
            check(self.budget_db, "available budget (dB)", 0.1, 100)


@dataclass(frozen=True, slots=True)
class LossItem:
    key: Literal["fiber", "connectors", "splices", "splitter", "other"]
    label: str
    quantity: str
    unit: str
    loss_db: float


@dataclass(frozen=True, slots=True)
class LossResult:
    inp: LossInput
    items: tuple[LossItem, ...]
    attenuation_db_per_km: float

    tool_name = "Optical loss budget calculator"

    @property
    def title(self) -> str:
        return f"{WAVELENGTHS[self.inp.wavelength_nm][0]} link, {g(self.inp.length_km)} km"

    @property
    def nominal_db(self) -> float:
        """Attenuation of the optical path before margin."""
        return sum(item.loss_db for item in self.items)

    @property
    def margin_db(self) -> float:
        return self.inp.margin_db

    @property
    def total_db(self) -> float:
        """Link attenuation, including the cable margin."""
        return self.nominal_db + self.margin_db

    @property
    def budget_db(self) -> float | None:
        return self.inp.budget_db

    @property
    def passes(self) -> bool:
        return self.budget_db is None or self.total_db <= self.budget_db + 1e-9

    @property
    def remaining_db(self) -> float | None:
        return None if self.budget_db is None else self.budget_db - self.total_db

    @property
    def used_pct(self) -> float | None:
        return None if self.budget_db is None else self.total_db / self.budget_db * 100

    @property
    def formula(self) -> str:
        i = self.inp
        connector = PLANNING_CONNECTION_DB if i.connector_loss_db is None else i.connector_loss_db
        splice = i.splice_loss_db if i.splice_loss_db is not None else PLANNING_SPLICE_DB
        return (
            f"A = α·L + n_s·a_s + n_c·a_c + A_other + M_c = "
            f"{g(self.attenuation_db_per_km)}×{g(i.length_km)} + "
            f"{i.splice_count}×{g(splice)} + "
            f"{i.connector_count}×{g(connector)} + "
            f"{g(SPLITTERS[i.splitter] + i.other_loss_db)} + {g(i.margin_db)} = "
            f"{self.total_db:.2f} dB"
        )

    @property
    def note(self) -> str:
        return (
            "Terms follow ITU-T G.957/G.959.1 and G.Sup39: the optical path runs from reference "
            "point S to R, and its attenuation is the fiber attenuation (coefficient × length) "
            "plus splice, connector and other component attenuation, plus a cable margin. "
            "Attenuation coefficient, connector, splice and splitter figures are planning "
            "values; replace them with the figures from your fiber, component and equipment "
            "datasheets and the standard you are designing to."
        )


def calculate_loss(inp: LossInput) -> LossResult:
    if inp.attenuation_db_per_km is not None:
        alpha = inp.attenuation_db_per_km
    elif inp.fiber:
        alpha = fiber(inp.fiber).attenuation_db_per_km(inp.wavelength_nm)
    else:
        alpha = WAVELENGTHS[inp.wavelength_nm][1]
    conn = inp.connector_loss_db if inp.connector_loss_db is not None else PLANNING_CONNECTION_DB
    splice = inp.splice_loss_db if inp.splice_loss_db is not None else PLANNING_SPLICE_DB
    items = [
        LossItem(
            "fiber", "Fiber", f"{g(inp.length_km)} km", f"{g(alpha)} dB/km", alpha * inp.length_km
        ),
        LossItem(
            "connectors",
            "Connectors (mated pairs)",
            str(inp.connector_count),
            f"{g(conn)} dB",
            conn * inp.connector_count,
        ),
        LossItem(
            "splices",
            "Splices",
            str(inp.splice_count),
            f"{g(splice)} dB",
            splice * inp.splice_count,
        ),  # fmt: skip
    ]
    if inp.splitter != "none":
        items.append(
            LossItem(
                "splitter",
                f"Splitter {inp.splitter.replace('x', ':')}",
                "1",
                f"{g(SPLITTERS[inp.splitter])} dB",
                SPLITTERS[inp.splitter],
            )
        )
    if inp.other_loss_db:
        items.append(LossItem("other", "Other components", "", "", inp.other_loss_db))
    if all(item.loss_db == 0 for item in items):
        raise OpticalError("Add a fiber length or at least one component.")
    return LossResult(inp, tuple(items), alpha)


# --- optical power budget ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PowerPreset:
    label: str
    launch_power_min_dbm: float  # mean launched power at S
    launch_power_max_dbm: float
    rx_sensitivity_dbm: float  # minimum mean received power at R
    rx_overload_dbm: float  # maximum mean received power at R
    path_penalty_db: float = 0.0  # maximum optical path penalty
    margin_db: float = 0.0  # system margin
    attenuation_range_db: tuple[float, float] | None = None  # range the class specifies
    family: str = ""
    wavelength_nm: int | None = None  # the transmitter's nominal wavelength


ITU = "ITU-T G.984.2 GPON"
ETHERNET = "Ethernet optics (typical module datasheet values)"
OTHER = "Other"
# The IEEE 802.3 / module values below are typical figures from vendor datasheets (average
# launched power, sensitivity, overload); products vary, so confirm them against the module's
# datasheet and the clause it is built to.
POWER_PRESETS = {
    "gpon-b-plus": PowerPreset(
        "GPON Class B+ downstream, 1490 nm",
        1.5,
        5,
        -28,
        -8,
        attenuation_range_db=(13, 28),
        family=ITU,
        wavelength_nm=1490,
    ),
    "gpon-b-plus-up": PowerPreset(
        "GPON Class B+ upstream, 1310 nm (check launch power)",
        0.5,
        5,
        -28,
        -8,
        attenuation_range_db=(13, 28),
        family=ITU,
        wavelength_nm=1310,
    ),  # fmt: skip
    "gpon-c-plus": PowerPreset(
        "GPON Class C+ downstream, 1490 nm",
        3,
        7,
        -32,
        -12,
        attenuation_range_db=(17, 32),
        family=ITU,
        wavelength_nm=1490,
    ),
    "gpon-c-plus-up": PowerPreset(
        "GPON Class C+ upstream, 1310 nm (check launch power)",
        0.5,
        5,
        -32,
        -12,
        attenuation_range_db=(17, 32),
        family=ITU,
        wavelength_nm=1310,
    ),  # fmt: skip
    "1000base-lx": PowerPreset(
        "1000BASE-LX, 1310 nm, 10 km", -9.5, -3, -19, -3, family=ETHERNET, wavelength_nm=1310
    ),
    "1000base-bx10-d": PowerPreset(
        "1000BASE-BX10-D, 1490 nm (downstream), 10 km",
        -9,
        -3,
        -19.5,
        -3,
        family=ETHERNET,
        wavelength_nm=1490,
    ),
    "1000base-bx10-u": PowerPreset(
        "1000BASE-BX10-U, 1310 nm (upstream), 10 km",
        -9,
        -3,
        -19.5,
        -3,
        family=ETHERNET,
        wavelength_nm=1310,
    ),
    "1000base-zx": PowerPreset(
        "1000BASE-ZX, 1550 nm, 70 km", 0, 5, -22.5, -3, family=ETHERNET, wavelength_nm=1550
    ),
    "10gbase-lr": PowerPreset(
        "10GBASE-LR, 1310 nm, 10 km", -8.2, 0.5, -14.4, 0.5, family=ETHERNET, wavelength_nm=1310
    ),
    "10gbase-er": PowerPreset(
        "10GBASE-ER, 1550 nm, 40 km", -4.7, 4, -15.8, -1, family=ETHERNET, wavelength_nm=1550
    ),
    "10gbase-zr": PowerPreset(
        "10GBASE-ZR, 1550 nm, 80 km", 0, 4, -24, -7, family=ETHERNET, wavelength_nm=1550
    ),
    "custom": PowerPreset("Custom equipment", 0, 3, -20, -3, family=OTHER),
}


@dataclass(frozen=True, slots=True)
class PowerInput:
    """Equipment figures at reference points S and R, and the planned path attenuation."""

    preset: str
    launch_power_min_dbm: float
    launch_power_max_dbm: float
    rx_sensitivity_dbm: float
    rx_overload_dbm: float
    path_penalty_db: float = 0.0
    margin_db: float = 0.0
    attenuation_max_db: float | None = None  # worst-case (largest) path attenuation
    attenuation_min_db: float | None = None  # best-case (smallest); defaults to the maximum

    def __post_init__(self):
        if self.preset not in POWER_PRESETS:
            raise OpticalError(
                f"“{self.preset}” is not a supported equipment preset "
                f"(use {', '.join(POWER_PRESETS)})."
            )
        check(self.launch_power_min_dbm, "minimum mean launched power (dBm)", -60, 30)
        check(self.launch_power_max_dbm, "maximum mean launched power (dBm)", -60, 30)
        check(self.rx_sensitivity_dbm, "receiver sensitivity (dBm)", -70, 30)
        check(self.rx_overload_dbm, "receiver overload (dBm)", -70, 30)
        check(self.path_penalty_db, "maximum optical path penalty (dB)", 0, 20)
        check(self.margin_db, "margin (dB)", 0, 30)
        if self.attenuation_max_db is not None:
            check(self.attenuation_max_db, "path attenuation (dB)", 0, 100)
        if self.attenuation_min_db is not None:
            check(self.attenuation_min_db, "minimum path attenuation (dB)", 0, 100)
        if self.launch_power_min_dbm > self.launch_power_max_dbm:
            raise OpticalError("Minimum mean launched power cannot exceed the maximum.")
        if self.rx_overload_dbm <= self.rx_sensitivity_dbm:
            raise OpticalError("Receiver overload must be higher than receiver sensitivity.")
        if (
            self.attenuation_max_db is not None
            and self.attenuation_min_db is not None
            and self.attenuation_min_db > self.attenuation_max_db
        ):
            raise OpticalError("Minimum path attenuation cannot exceed the maximum.")

    @classmethod
    def from_preset(cls, preset: str, **overrides: float | None) -> PowerInput:
        """The preset's figures, with any given (not ``None``) values in their place."""
        base = POWER_PRESETS.get(preset)
        if base is None:
            raise OpticalError(
                f"“{preset}” is not a supported equipment preset (use {', '.join(POWER_PRESETS)})."
            )
        values = {
            "launch_power_min_dbm": base.launch_power_min_dbm,
            "launch_power_max_dbm": base.launch_power_max_dbm,
            "rx_sensitivity_dbm": base.rx_sensitivity_dbm,
            "rx_overload_dbm": base.rx_overload_dbm,
            "path_penalty_db": base.path_penalty_db,
            "margin_db": base.margin_db,
        }
        values.update({key: value for key, value in overrides.items() if value is not None})
        return cls(preset=preset, **values)


@dataclass(frozen=True, slots=True)
class PowerResult:
    inp: PowerInput

    tool_name = "Optical power budget calculator"

    @property
    def preset(self) -> PowerPreset:
        return POWER_PRESETS[self.inp.preset]

    @property
    def title(self) -> str:
        return self.preset.label

    @property
    def max_attenuation_db(self) -> float:
        """Largest attenuation the link may have: P_min - S_rx - P_pen - M."""
        i = self.inp
        return i.launch_power_min_dbm - i.rx_sensitivity_dbm - i.path_penalty_db - i.margin_db

    @property
    def min_attenuation_db(self) -> float:
        """Smallest attenuation that keeps the receiver out of overload: P_max - P_ovl."""
        return self.inp.launch_power_max_dbm - self.inp.rx_overload_dbm

    @property
    def range_valid(self) -> bool:
        return self.max_attenuation_db >= self.min_attenuation_db - 1e-9

    @property
    def has_link(self) -> bool:
        return self.inp.attenuation_max_db is not None

    @property
    def best_attenuation_db(self) -> float | None:
        i = self.inp
        if i.attenuation_max_db is None:
            return None
        return i.attenuation_max_db if i.attenuation_min_db is None else i.attenuation_min_db

    @property
    def rx_power_min_dbm(self) -> float | None:
        """Lowest mean received power at R: P_min - A_max."""
        i = self.inp
        return (
            None if i.attenuation_max_db is None else i.launch_power_min_dbm - i.attenuation_max_db
        )

    @property
    def rx_power_max_dbm(self) -> float | None:
        """Highest mean received power at R: P_max - A_min."""
        return (
            None if not self.has_link else self.inp.launch_power_max_dbm - self.best_attenuation_db
        )

    @property
    def sensitivity_margin_db(self) -> float | None:
        """Margin above receiver sensitivity at worst case, after the path penalty."""
        if self.rx_power_min_dbm is None:
            return None
        return self.rx_power_min_dbm - self.inp.path_penalty_db - self.inp.rx_sensitivity_dbm

    @property
    def overload_headroom_db(self) -> float | None:
        """How far the highest received power is below the receiver overload."""
        if self.rx_power_max_dbm is None:
            return None
        return self.inp.rx_overload_dbm - self.rx_power_max_dbm

    @property
    def too_lossy(self) -> bool:
        return self.has_link and self.sensitivity_margin_db < self.inp.margin_db - 1e-9

    @property
    def overloaded(self) -> bool:
        return self.has_link and self.overload_headroom_db < -1e-9

    @property
    def passes(self) -> bool:
        if not self.range_valid:
            return False
        return not (self.too_lossy or self.overloaded)

    @property
    def used_pct(self) -> float | None:
        if self.inp.attenuation_max_db is None or self.max_attenuation_db <= 0:
            return None
        return self.inp.attenuation_max_db / self.max_attenuation_db * 100

    @property
    def problem(self) -> str | None:
        if not self.range_valid:
            return (
                "These equipment values leave no usable attenuation range: the transmitter's "
                "lowest launched power minus penalty and margin is too weak to stay above the "
                "receiver sensitivity at the attenuation needed to stay below overload."
            )
        if self.too_lossy:
            return (
                "The path attenuation exceeds the power budget: the receiver would see too "
                "little power."
            )
        if self.overloaded:
            return (
                "The path attenuation is below the minimum: the receiver would be overloaded. "
                "Add an attenuator."
            )
        return None

    @property
    def note(self) -> str:
        return (
            "Terms follow ITU-T G.957/G.959.1/G.984.2: mean launched power at reference point S, "
            "receiver sensitivity and overload at R, maximum optical path penalty, and the "
            "attenuation range between them. Enter the figures for your equipment's optics class "
            "from its datasheet or the Recommendation. The GPON presets are the values tabulated "
            "in G.984.2; the upstream launch power in particular should be checked against the "
            "Recommendation. The Ethernet presets are typical module datasheet figures. "
            "Put any cable margin on the loss budget, not here, so it is not counted twice."
        )


def calculate_power(inp: PowerInput) -> PowerResult:
    return PowerResult(inp)
