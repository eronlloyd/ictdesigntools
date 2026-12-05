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
  ``A = alpha * L + n_s * a_s + n_c * a_c + A_other + M_c`` with ``alpha`` the fibre
  attenuation coefficient (dB/km), ``L`` the length, ``a_s`` / ``a_c`` the mean splice and
  connector attenuations, and ``M_c`` the cable margin.

The defaults below are planning values, not figures from a Recommendation: take the numbers
that apply to your fibre, components and equipment from their datasheets. The equipment-class
presets are typical figures for GPON classes B+ and C+ (ITU-T G.984.2) and for common Ethernet
optics (vendor datasheets); check each against the module actually used.
"""

import math
from dataclasses import dataclass


class OpticalError(ValueError):
    """Raised when optical budget inputs cannot be understood."""


def number(text: str | float | None, what: str, low: float, high: float) -> float:
    try:
        value = float(text)
    except TypeError, ValueError:
        raise OpticalError(f"“{text}” is not a valid {what}.") from None
    if not math.isfinite(value) or not low <= value <= high:
        raise OpticalError(f"{what.capitalize()} must be between {low:g} and {high:g}.")
    return round(value, 4)


def optional(text, what: str, low: float, high: float) -> float | None:
    return None if text is None or str(text).strip() == "" else number(text, what, low, high)


def segments(spec: str) -> dict[str, list[str]]:
    """Read ``key:value[:value]`` path segments into {key: [values]}."""
    found: dict[str, list[str]] = {}
    for segment in spec.strip().strip("/").split("/"):
        if not segment.strip():
            continue
        key, _, rest = segment.strip().partition(":")
        key = key.lower()
        if key in found:
            raise OpticalError(f"“{key}” appears more than once.")
        found[key] = [part.strip() for part in rest.split(":")] if rest else []
    return found


def g(value: float) -> str:
    return f"{round(value, 4):g}"


# --- optical loss budget -----------------------------------------------------------------------

# Planning attenuation coefficients for single-mode fibre (ITU-T G.652.D class), dB/km. Cable
# maxima in vendor datasheets run about 0.36-0.40 at 1310 nm and 0.22-0.28 at 1550 nm.
WAVELENGTHS = {
    1310: ("1310 nm (O-band)", 0.40),
    1490: ("1490 nm", 0.30),
    1550: ("1550 nm (C-band)", 0.28),
    1625: ("1625 nm (L-band)", 0.30),
}
CONNECTOR_LOSS = 0.50  # dB per mated connector pair
SPLICE_LOSS = 0.10  # dB per fusion splice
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

KEYS = ("length", "atten", "conn", "splice", "splitter", "other", "margin", "budget")


@dataclass(frozen=True, slots=True)
class LossInput:
    wavelength: int
    length_km: float
    alpha: float | None  # dB/km; None uses the planning value for the wavelength
    connectors: int
    connector_loss: float | None
    splices: int
    splice_loss: float | None
    splitter: str
    other_db: float
    margin_db: float
    budget_db: float | None  # attenuation available from the power budget, if known

    @classmethod
    def make(
        cls, wavelength, length="", atten="", conn="", conn_loss="", splice="", splice_loss="",
        splitter="none", other="", margin="", budget="",
    ):  # fmt: skip
        try:
            wl = int(str(wavelength).strip())
        except ValueError:
            wl = 0
        if wl not in WAVELENGTHS:
            raise OpticalError(
                f"“{wavelength}” is not a supported wavelength "
                f"(use {', '.join(map(str, WAVELENGTHS))})."
            )
        splitter = (splitter or "none").strip().lower()
        if splitter not in SPLITTERS:
            raise OpticalError(
                f"“{splitter}” is not a supported splitter (use {', '.join(SPLITTERS)})."
            )
        return cls(
            wavelength=wl,
            length_km=number(length or 0, "fibre length (km)", 0, 500),
            alpha=optional(atten, "attenuation coefficient (dB/km)", 0.01, 5),
            connectors=int(number(conn or 0, "connector count", 0, 200)),
            connector_loss=optional(conn_loss, "connector loss (dB)", 0, 5),
            splices=int(number(splice or 0, "splice count", 0, 2000)),
            splice_loss=optional(splice_loss, "splice loss (dB)", 0, 5),
            splitter=splitter,
            other_db=number(other or 0, "other loss (dB)", 0, 100),
            margin_db=number(
                DEFAULT_MARGIN if margin in ("", None) else margin, "margin (dB)", 0, 30
            ),
            budget_db=optional(budget, "available budget (dB)", 0.1, 100),
        )

    @property
    def spec(self) -> str:
        parts = [f"length:{g(self.length_km)}"]
        if self.alpha is not None:
            parts.append(f"atten:{g(self.alpha)}")
        if self.connectors or self.connector_loss is not None:
            parts.append(
                f"conn:{self.connectors}"
                + (f":{g(self.connector_loss)}" if self.connector_loss is not None else "")
            )
        if self.splices or self.splice_loss is not None:
            parts.append(
                f"splice:{self.splices}"
                + (f":{g(self.splice_loss)}" if self.splice_loss is not None else "")
            )
        if self.splitter != "none":
            parts.append(f"splitter:{self.splitter}")
        if self.other_db:
            parts.append(f"other:{g(self.other_db)}")
        parts.append(f"margin:{g(self.margin_db)}")
        if self.budget_db is not None:
            parts.append(f"budget:{g(self.budget_db)}")
        return "/".join(parts)

    def form_values(self) -> dict[str, str]:
        def text(value):
            return "" if value is None else g(value)

        return {
            "wl": str(self.wavelength),
            "length": g(self.length_km),
            "atten": text(self.alpha),
            "conn": str(self.connectors),
            "conn_loss": text(self.connector_loss),
            "splice": str(self.splices),
            "splice_loss": text(self.splice_loss),
            "splitter": self.splitter,
            "other": g(self.other_db),
            "margin": g(self.margin_db),
            "budget": text(self.budget_db),
        }


def parse_loss(wavelength: str, spec: str) -> LossInput:
    found = segments(spec)
    unknown = set(found) - set(KEYS)
    if unknown:
        raise OpticalError(
            f"“{sorted(unknown)[0]}” is not a loss budget setting (use {', '.join(KEYS)})."
        )

    def first(key, index=0):
        values = found.get(key, [])
        return values[index] if index < len(values) else ""

    for key in ("conn", "splice"):
        if len(found.get(key, [])) > 2:
            raise OpticalError(f"Use {key}:count or {key}:count:loss.")
    return LossInput.make(
        wavelength,
        length=first("length"),
        atten=first("atten"),
        conn=first("conn"),
        conn_loss=first("conn", 1),
        splice=first("splice"),
        splice_loss=first("splice", 1),
        splitter=first("splitter") or "none",
        other=first("other"),
        margin=first("margin"),
        budget=first("budget"),
    )


@dataclass(frozen=True, slots=True)
class LossItem:
    key: str  # "fibre", "connectors", "splices", "splitter", "other"
    label: str
    quantity: str
    unit: str
    loss: float


@dataclass(frozen=True, slots=True)
class LossResult:
    inp: LossInput
    items: tuple[LossItem, ...]
    alpha: float

    tool_name = "Optical loss budget calculator"

    @property
    def title(self) -> str:
        return f"{WAVELENGTHS[self.inp.wavelength][0]} link, {g(self.inp.length_km)} km"

    @property
    def nominal(self) -> float:
        """Attenuation of the optical path before margin, dB."""
        return sum(item.loss for item in self.items)

    @property
    def margin(self) -> float:
        return self.inp.margin_db

    @property
    def total(self) -> float:
        """Link attenuation, including the cable margin, dB."""
        return self.nominal + self.margin

    @property
    def budget(self) -> float | None:
        return self.inp.budget_db

    @property
    def passes(self) -> bool:
        return self.budget is None or self.total <= self.budget + 1e-9

    @property
    def remaining(self) -> float | None:
        return None if self.budget is None else self.budget - self.total

    @property
    def used_pct(self) -> float | None:
        return None if self.budget is None else self.total / self.budget * 100

    @property
    def formula(self) -> str:
        i = self.inp
        connector = i.connector_loss if i.connector_loss is not None else CONNECTOR_LOSS
        return (
            f"A = α·L + n_s·a_s + n_c·a_c + A_other + M_c = "
            f"{g(self.alpha)}×{g(i.length_km)} + "
            f"{i.splices}×{g(i.splice_loss if i.splice_loss is not None else SPLICE_LOSS)} + "
            f"{i.connectors}×{g(connector)} + "
            f"{g(SPLITTERS[i.splitter] + i.other_db)} + {g(i.margin_db)} = {self.total:.2f} dB"
        )

    @property
    def note(self) -> str:
        return (
            "Terms follow ITU-T G.957/G.959.1 and G.Sup39: the optical path runs from reference "
            "point S to R, and its attenuation is the fibre attenuation (coefficient × length) "
            "plus splice, connector and other component attenuation, plus a cable margin. "
            "Attenuation coefficient, connector, splice and splitter figures are planning "
            "values; replace them with the figures from your fibre, component and equipment "
            "datasheets and the standard you are designing to."
        )


def calculate_loss(inp: LossInput) -> LossResult:
    alpha = inp.alpha if inp.alpha is not None else WAVELENGTHS[inp.wavelength][1]
    conn = inp.connector_loss if inp.connector_loss is not None else CONNECTOR_LOSS
    splice = inp.splice_loss if inp.splice_loss is not None else SPLICE_LOSS
    items = [
        LossItem(
            "fibre", "Fibre", f"{g(inp.length_km)} km", f"{g(alpha)} dB/km", alpha * inp.length_km
        ),
        LossItem(
            "connectors",
            "Connectors (mated pairs)",
            str(inp.connectors),
            f"{g(conn)} dB",
            conn * inp.connectors,
        ),
        LossItem("splices", "Splices", str(inp.splices), f"{g(splice)} dB", splice * inp.splices),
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
    if inp.other_db:
        items.append(LossItem("other", "Other components", "", "", inp.other_db))
    if all(item.loss == 0 for item in items):
        raise OpticalError("Add a fibre length or at least one component.")
    return LossResult(inp, tuple(items), alpha)


# --- optical power budget ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PowerPreset:
    label: str
    pmin: float  # mean launched power at S, dBm
    pmax: float
    sens: float  # receiver sensitivity at R, dBm
    ovl: float  # receiver overload at R, dBm
    penalty: float = 0.0  # maximum optical path penalty, dB
    margin: float = 0.0  # system margin, dB
    spec_range: tuple[float, float] | None = None  # attenuation range the class specifies, dB
    family: str = ""


ITU = "ITU-T G.984.2 GPON"
ETHERNET = "Ethernet optics (typical module datasheet values)"
OTHER = "Other"
# The IEEE 802.3 / module values below are typical figures from vendor datasheets (average
# launched power, sensitivity, overload); products vary, so confirm them against the module's
# datasheet and the clause it is built to.
POWER_PRESETS = {
    "gpon-b-plus": PowerPreset(
        "GPON Class B+ downstream, 1490 nm", 1.5, 5, -28, -8, spec_range=(13, 28), family=ITU
    ),
    "gpon-b-plus-up": PowerPreset(
        "GPON Class B+ upstream, 1310 nm (check launch power)",
        0.5,
        5,
        -28,
        -8,
        spec_range=(13, 28),
        family=ITU,
    ),  # fmt: skip
    "gpon-c-plus": PowerPreset(
        "GPON Class C+ downstream, 1490 nm", 3, 7, -32, -12, spec_range=(17, 32), family=ITU
    ),
    "gpon-c-plus-up": PowerPreset(
        "GPON Class C+ upstream, 1310 nm (check launch power)",
        0.5,
        5,
        -32,
        -12,
        spec_range=(17, 32),
        family=ITU,
    ),  # fmt: skip
    "1000base-lx": PowerPreset("1000BASE-LX, 1310 nm, 10 km", -9.5, -3, -19, -3, family=ETHERNET),
    "1000base-bx10-d": PowerPreset(
        "1000BASE-BX10-D, 1490 nm (downstream), 10 km", -9, -3, -19.5, -3, family=ETHERNET
    ),
    "1000base-bx10-u": PowerPreset(
        "1000BASE-BX10-U, 1310 nm (upstream), 10 km", -9, -3, -19.5, -3, family=ETHERNET
    ),
    "1000base-zx": PowerPreset("1000BASE-ZX, 1550 nm, 70 km", 0, 5, -22.5, -3, family=ETHERNET),
    "10gbase-lr": PowerPreset("10GBASE-LR, 1310 nm, 10 km", -8.2, 0.5, -14.4, 0.5, family=ETHERNET),
    "10gbase-er": PowerPreset("10GBASE-ER, 1550 nm, 40 km", -4.7, 4, -15.8, -1, family=ETHERNET),
    "10gbase-zr": PowerPreset("10GBASE-ZR, 1550 nm, 80 km", 0, 4, -24, -7, family=ETHERNET),
    "custom": PowerPreset("Custom equipment", 0, 3, -20, -3, family=OTHER),
}
POWER_KEYS = ("pmin", "pmax", "sens", "ovl", "penalty", "margin", "atten", "attenmin")


@dataclass(frozen=True, slots=True)
class PowerInput:
    preset: str
    pmin: float
    pmax: float
    sens: float
    ovl: float
    penalty: float
    margin: float
    atten: float | None  # worst-case (largest) path attenuation, dB
    atten_min: float | None  # best-case (smallest) path attenuation; defaults to atten

    @classmethod
    def make(
        cls, preset, pmin="", pmax="", sens="", ovl="", penalty="", margin="", atten="", attenmin=""
    ):
        base = POWER_PRESETS.get((preset or "").strip().lower())
        if base is None:
            raise OpticalError(
                f"“{preset}” is not a supported equipment preset (use {', '.join(POWER_PRESETS)})."
            )

        def pick(text, default, what, low, high):
            return number(default if text in ("", None) else text, what, low, high)

        inp = cls(
            preset=preset.strip().lower(),
            pmin=pick(pmin, base.pmin, "minimum mean launched power (dBm)", -60, 30),
            pmax=pick(pmax, base.pmax, "maximum mean launched power (dBm)", -60, 30),
            sens=pick(sens, base.sens, "receiver sensitivity (dBm)", -70, 30),
            ovl=pick(ovl, base.ovl, "receiver overload (dBm)", -70, 30),
            penalty=pick(penalty, base.penalty, "maximum optical path penalty (dB)", 0, 20),
            margin=pick(margin, base.margin, "margin (dB)", 0, 30),
            atten=optional(atten, "path attenuation (dB)", 0, 100),
            atten_min=optional(attenmin, "minimum path attenuation (dB)", 0, 100),
        )
        if inp.pmin > inp.pmax:
            raise OpticalError("Minimum mean launched power cannot exceed the maximum.")
        if inp.ovl <= inp.sens:
            raise OpticalError("Receiver overload must be higher than receiver sensitivity.")
        if inp.atten is not None and inp.atten_min is not None and inp.atten_min > inp.atten:
            raise OpticalError("Minimum path attenuation cannot exceed the maximum.")
        return inp

    @property
    def spec(self) -> str:
        parts = [
            f"pmin:{g(self.pmin)}", f"pmax:{g(self.pmax)}", f"sens:{g(self.sens)}",
            f"ovl:{g(self.ovl)}", f"penalty:{g(self.penalty)}", f"margin:{g(self.margin)}",
        ]  # fmt: skip
        if self.atten is not None:
            parts.append(f"atten:{g(self.atten)}")
        if self.atten_min is not None:
            parts.append(f"attenmin:{g(self.atten_min)}")
        return "/".join(parts)

    def form_values(self) -> dict[str, str]:
        def text(value):
            return "" if value is None else g(value)

        return {
            "preset": self.preset, "pmin": g(self.pmin), "pmax": g(self.pmax),
            "sens": g(self.sens), "ovl": g(self.ovl), "penalty": g(self.penalty),
            "margin": g(self.margin), "atten": text(self.atten), "attenmin": text(self.atten_min),
        }  # fmt: skip


def parse_power(preset: str, spec: str) -> PowerInput:
    found = segments(spec)
    unknown = set(found) - set(POWER_KEYS)
    if unknown:
        raise OpticalError(
            f"“{sorted(unknown)[0]}” is not a power budget setting (use {', '.join(POWER_KEYS)})."
        )
    values = {key: (found[key][0] if found.get(key) else "") for key in POWER_KEYS}
    return PowerInput.make(preset, **values)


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
    def max_attenuation(self) -> float:
        """Largest attenuation the link may have: P_min - S_rx - P_pen - M."""
        i = self.inp
        return i.pmin - i.sens - i.penalty - i.margin

    @property
    def min_attenuation(self) -> float:
        """Smallest attenuation that keeps the receiver out of overload: P_max - P_ovl."""
        return self.inp.pmax - self.inp.ovl

    @property
    def range_valid(self) -> bool:
        return self.max_attenuation >= self.min_attenuation - 1e-9

    @property
    def has_link(self) -> bool:
        return self.inp.atten is not None

    @property
    def best_attenuation(self) -> float | None:
        i = self.inp
        return None if i.atten is None else (i.atten if i.atten_min is None else i.atten_min)

    @property
    def rx_min(self) -> float | None:
        """Lowest mean received power at R: P_min - A_max."""
        return None if self.inp.atten is None else self.inp.pmin - self.inp.atten

    @property
    def rx_max(self) -> float | None:
        """Highest mean received power at R: P_max - A_min."""
        return None if self.has_link is False else self.inp.pmax - self.best_attenuation

    @property
    def sensitivity_margin(self) -> float | None:
        """Margin above receiver sensitivity at worst case, after the path penalty, dB."""
        return None if self.rx_min is None else self.rx_min - self.inp.penalty - self.inp.sens

    @property
    def overload_headroom(self) -> float | None:
        """How far the highest received power is below the receiver overload, dB."""
        return None if self.rx_max is None else self.inp.ovl - self.rx_max

    @property
    def too_lossy(self) -> bool:
        return self.has_link and self.sensitivity_margin < self.inp.margin - 1e-9

    @property
    def overloaded(self) -> bool:
        return self.has_link and self.overload_headroom < -1e-9

    @property
    def passes(self) -> bool:
        if not self.range_valid:
            return False
        return not (self.too_lossy or self.overloaded)

    @property
    def used_pct(self) -> float | None:
        if self.inp.atten is None or self.max_attenuation <= 0:
            return None
        return self.inp.atten / self.max_attenuation * 100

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
