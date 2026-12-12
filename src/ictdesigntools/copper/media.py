"""Copper transmission media: twisted-pair categories and coaxial cables, from
``data/copper_cables.toml``. The copper counterpart of ``optical.media``.

Twisted-pair categories follow ANSI/TIA-568.2-D, with the ISO/IEC 11801-1 class each one
serves. Each value is the category's limit for horizontal cable at 20 °C, so a design that
meets it meets the category; a product's data sheet is usually better. Limits are functions of
frequency, written as the standard writes them:

>>> c = cable("Cat 6A")
>>> c.insertion_loss_db(500)
45.26
>>> c.insertion_loss_db(500, length_m=90, temperature_c=40)
43.99
>>> c.next_db(250), c.return_loss_db(250)
(38.33, 17.32)
>>> cable("Class E") is cable("cat-6"), cable("cat6a").iso_class
(True, 'EA')

A finer-gauge cord loses more per meter than horizontal cable, by the cord's derating factor:

>>> cable("Cat 6").insertion_loss_db(250, length_m=5, cord_awg=26)
2.46

Coaxial cable has no category limits, so each row is one maker's cable, with its published
attenuation interpolated between frequencies:

>>> rg6 = cable("rg6-ccs")
>>> rg6.attenuation_db_per_100m(1000), rg6.insertion_loss_db(1000, length_m=50)
(21.49, 10.74)
>>> [c.slug for c in cables("coax") if c.family == "RG-6"]
['rg6-ccs', 'rg6-bc']

Shielding codes follow ISO/IEC 11801-1 Annex E (overall screen / pair screen, then TP):

>>> shielding("U/FTP")
Shielding(code='U/FTP', overall='', pairs='foil')
"""

import math
import re
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import Literal

from ..data import rows
from ..errors import ICTDesignError
from ..units import ft_to_m

KINDS = ("twisted-pair", "coax")
COPPER_ALPHA_PER_C = 0.00393  # resistance temperature coefficient of annealed copper at 20 °C
_FT_PER_100M = 100 / ft_to_m(100)  # 100 m in units of 100 ft


class CableError(ICTDesignError):
    """An unknown cable, or a frequency, length or limit the cable does not cover."""


@dataclass(frozen=True, slots=True)
class Piece:
    """One piece of a limit across frequency: ``db − slope·log10(f/ref_mhz)`` from ``from_mhz``
    to ``to_mhz``."""

    from_mhz: float
    to_mhz: float
    db: float
    slope: float = 0.0
    ref_mhz: float = 100.0

    def holds(self, mhz: float) -> bool:
        return self.from_mhz <= mhz <= self.to_mhz

    def at(self, mhz: float) -> float:
        return self.db - self.slope * math.log10(mhz / self.ref_mhz)


def _curve(pieces: tuple[Piece, ...], mhz: float) -> float | None:
    held = [p for p in pieces if p.holds(mhz)]
    return held[-1].at(mhz) if held else None


@dataclass(frozen=True, slots=True)
class Shielding:
    """An ISO/IEC 11801-1 shielding code: an ``overall`` screen ("", "foil", "braid" or
    "braid and foil") and a screen on each pair ("" or "foil")."""

    code: str
    overall: str
    pairs: str

    @property
    def screened(self) -> bool:
        return bool(self.overall or self.pairs)


_SCREENS = {"U": "", "F": "foil", "S": "braid", "SF": "braid and foil"}


def shielding(code: str) -> Shielding:
    """Read a shielding code, ``U/UTP``, ``F/UTP``, ``U/FTP``, ``S/FTP`` or ``SF/UTP``; a bare
    ``UTP`` is read as ``U/UTP``."""
    text = code.strip().upper().replace(" ", "")
    if text == "UTP":
        text = "U/UTP"
    m = re.fullmatch(r"(U|F|S|SF)/(U|F)TP", text)
    if not m:
        raise CableError(f"“{code}” is not a shielding code (use U/UTP, F/UTP, U/FTP, S/FTP).")
    return Shielding(text, _SCREENS[m[1]], _SCREENS[m[2]])


@dataclass(frozen=True, slots=True)
class TwistedPair:
    """A balanced twisted-pair category and its limits for horizontal cable, per 100 m at
    20 °C. A category with no ``il_db_per_100m`` has its frequency and lengths only."""

    slug: str
    name: str
    iso_class: str
    max_mhz: float
    awg: tuple[int, int]
    channel_m: float
    permanent_link_m: float
    source: str
    aliases: tuple[str, ...] = ()
    il_db_per_100m: tuple[float, float, float] | None = None
    next: tuple[Piece, ...] = ()
    psnext: tuple[Piece, ...] = ()
    acrf: tuple[Piece, ...] = ()
    psacrf: tuple[Piece, ...] = ()
    return_loss: tuple[Piece, ...] = ()
    delay_ns_per_100m: tuple[float, float] | None = None
    max_skew_ns_per_100m: float = 0.0
    dcr_ohm_per_100m: float = 0.0
    dcr_unbalance_pct: float = 0.0

    kind = "twisted-pair"

    def _mhz(self, mhz: float) -> float:
        if not 1 <= mhz <= self.max_mhz:
            raise CableError(f"{self.name} is specified from 1 to {self.max_mhz:g} MHz.")
        return mhz

    def _limit(self, pieces: tuple[Piece, ...], what: str, mhz: float) -> float:
        self._mhz(mhz)
        found = _curve(pieces, mhz)
        if found is None:
            raise CableError(f"{self.name} has no {what} limit in this library yet.")
        return round(found, 2)

    def insertion_loss_db(
        self,
        mhz: float,
        length_m: float = 100.0,
        temperature_c: float = 20.0,
        screened: bool = False,
        cord_awg: int | None = None,
    ) -> float:
        """The most insertion loss ``length_m`` of the category may have at ``mhz``: at
        ``temperature_c`` (20 to 60 °C), for unscreened or ``screened`` cable, and as stranded
        cord of ``cord_awg`` when given, by that gauge's derating factor."""
        self._mhz(mhz)
        if self.il_db_per_100m is None:
            raise CableError(f"{self.name} has no insertion loss limit in this library yet.")
        if length_m < 0:
            raise CableError("A length cannot be negative.")
        k1, k2, k3 = self.il_db_per_100m
        per_100m = k1 * math.sqrt(mhz) + k2 * mhz + k3 / math.sqrt(mhz)
        factor = temperature_factor(temperature_c, screened)
        if cord_awg is not None:
            factor *= cord_factor(cord_awg)
        return round(per_100m * length_m / 100 * factor, 2)

    def next_db(self, mhz: float) -> float:
        """The least pair-to-pair near-end crosstalk loss at ``mhz``."""
        return self._limit(self.next, "NEXT", mhz)

    def psnext_db(self, mhz: float) -> float:
        """The least power-sum NEXT at ``mhz``."""
        return self._limit(self.psnext, "PSNEXT", mhz)

    def acrf_db(self, mhz: float) -> float:
        """The least pair-to-pair attenuation to crosstalk ratio, far end, at ``mhz`` (100 m)."""
        return self._limit(self.acrf, "ACRF", mhz)

    def psacrf_db(self, mhz: float) -> float:
        """The least power-sum ACRF at ``mhz`` (100 m)."""
        return self._limit(self.psacrf, "PSACRF", mhz)

    def return_loss_db(self, mhz: float) -> float:
        """The least return loss at ``mhz``."""
        return self._limit(self.return_loss, "return loss", mhz)

    def delay_ns(self, mhz: float, length_m: float = 100.0) -> float:
        """The most propagation delay of ``length_m`` at ``mhz``."""
        self._mhz(mhz)
        if self.delay_ns_per_100m is None:
            raise CableError(f"{self.name} has no delay limit in this library yet.")
        a, b = self.delay_ns_per_100m
        return round((a + b / math.sqrt(mhz)) * length_m / 100, 2)

    def max_skew_ns(self, length_m: float = 100.0) -> float:
        """The most delay skew between pairs over ``length_m``."""
        if not self.max_skew_ns_per_100m:
            raise CableError(f"{self.name} has no skew limit in this library yet.")
        return round(self.max_skew_ns_per_100m * length_m / 100, 2)

    def conductor_resistance_ohm(self, length_m: float, temperature_c: float = 20.0) -> float:
        """The most DC resistance of one conductor ``length_m`` long at ``temperature_c``."""
        if not self.dcr_ohm_per_100m:
            raise CableError(f"{self.name} has no DC resistance limit in this library yet.")
        return round(self.dcr_ohm_per_100m * length_m / 100 * _copper(temperature_c), 3)

    def loop_resistance_ohm(self, length_m: float, temperature_c: float = 20.0) -> float:
        """The most DC loop resistance of one pair (out on one conductor, back on the other)."""
        return round(2 * self.conductor_resistance_ohm(length_m, temperature_c), 3)


@dataclass(frozen=True, slots=True)
class Coax:
    """One maker's coaxial cable, with its published attenuation as ``(mhz, db_per_100ft)``
    points."""

    slug: str
    name: str
    family: str
    impedance_ohm: float
    velocity_pct: float
    conductor: str
    shield: str
    od_in: float
    attenuation_basis: Literal["maximum", "nominal"]
    attenuation: tuple[tuple[float, float], ...]
    source: str
    conductor_awg: int = 0
    conductor_in: float = 0.0
    conductor_dcr_ohm_per_kft: float = 0.0
    shield_dcr_ohm_per_kft: float = 0.0

    kind = "coax"

    @property
    def od_mm(self) -> float:
        return round(self.od_in * 25.4, 2)

    def attenuation_db_per_100ft(self, mhz: float) -> float:
        """The published attenuation at ``mhz``, interpolated on a log-log scale between the
        published frequencies. Raises ``CableError`` outside them."""
        pts = self.attenuation
        lo, hi = pts[0][0], pts[-1][0]
        if not lo <= mhz <= hi:
            raise CableError(f"{self.name} is published from {lo:g} to {hi:g} MHz.")
        for (f0, a0), (f1, a1) in pairwise(pts):
            if f0 <= mhz <= f1:
                if mhz in (f0, f1):
                    return a0 if mhz == f0 else a1
                t = math.log(mhz / f0) / math.log(f1 / f0)
                return round(math.exp(math.log(a0) + t * math.log(a1 / a0)), 3)
        return pts[-1][1]  # pragma: no cover (the range check above holds)

    def attenuation_db_per_100m(self, mhz: float) -> float:
        return round(self.attenuation_db_per_100ft(mhz) * _FT_PER_100M, 2)

    def insertion_loss_db(self, mhz: float, length_m: float = 100.0) -> float:
        """The cable's loss over ``length_m`` at ``mhz``."""
        if length_m < 0:
            raise CableError("A length cannot be negative.")
        return round(self.attenuation_db_per_100ft(mhz) * _FT_PER_100M * length_m / 100, 2)

    def delay_ns(self, length_m: float) -> float:
        """The propagation delay over ``length_m``, from the velocity of propagation."""
        return round(length_m / (0.299792458 * self.velocity_pct / 100), 2)

    def loop_resistance_ohm(self, length_m: float, temperature_c: float = 20.0) -> float:
        """The DC loop resistance, center conductor out and shield back, at ``temperature_c``.
        The copper temperature coefficient is used for every conductor, which slightly
        understates it for copper-clad steel and aluminum."""
        if not (self.conductor_dcr_ohm_per_kft and self.shield_dcr_ohm_per_kft):
            raise CableError(f"{self.name} has no published DC resistance.")
        per_kft = self.conductor_dcr_ohm_per_kft + self.shield_dcr_ohm_per_kft
        return round(per_kft * length_m / ft_to_m(1000) * _copper(temperature_c), 3)


Cable = TwistedPair | Coax


def _copper(temperature_c: float) -> float:
    return 1 + COPPER_ALPHA_PER_C * (temperature_c - 20)


@cache
def _temperature() -> tuple[tuple[bool, float, float, float], ...]:
    return tuple(
        (r["screened"], r["from_c"], r["to_c"], r["pct_per_c"])
        for r in rows("copper_cables", "temperature")
    )


def temperature_factor(temperature_c: float, screened: bool = False) -> float:
    """How much more insertion loss twisted pair has at ``temperature_c`` than at 20 °C, as a
    factor: each degree adds its range's percentage. Below 20 °C the factor is 1."""
    ranges = sorted((r for r in _temperature() if r[0] == screened), key=lambda r: r[1])
    top = ranges[-1][2]
    if temperature_c > top:
        raise CableError(f"Insertion loss is derated only up to {top:g} °C.")
    pct = sum(max(0.0, min(temperature_c, hi) - lo) * p for _, lo, hi, p in ranges)
    return 1 + pct / 100


@cache
def _cords() -> dict[int, float]:
    return {r["awg"]: r["factor"] for r in rows("copper_cables", "cord")}


def cord_factor(awg: int) -> float:
    """The insertion loss derating factor for stranded cord of ``awg``."""
    found = _cords().get(awg)
    if found is None:
        raise CableError(f"No cord derating for {awg} AWG (use {', '.join(map(str, _cords()))}).")
    return found


def _pieces(found) -> tuple[Piece, ...]:
    return tuple(
        Piece(p["mhz"][0], p["mhz"][1], p["db"], p.get("slope", 0.0), p.get("ref_mhz", 100.0))
        for p in found
    )


_CURVES = ("next", "psnext", "acrf", "psacrf", "return_loss")


@cache
def _all() -> dict[str, Cable]:
    out: dict[str, Cable] = {}
    for row in rows("copper_cables", "twisted_pair"):
        r = dict(row)
        il = r.pop("il_db_per_100m", None)
        delay = r.pop("delay_ns_per_100m", None)
        out[r["slug"]] = TwistedPair(
            aliases=tuple(r.pop("aliases", ())),
            awg=tuple(r.pop("awg")),
            il_db_per_100m=tuple(il) if il else None,
            delay_ns_per_100m=tuple(delay) if delay else None,
            **{k: _pieces(r.pop(k, ())) for k in _CURVES},
            **r,
        )
    for row in rows("copper_cables", "coax"):
        r = dict(row)
        pts = tuple((float(f), float(a)) for f, a in r.pop("attenuation"))
        if [f for f, _ in pts] != sorted(f for f, _ in pts):
            raise CableError(f"{r['slug']}: attenuation points must rise in frequency.")
        if r["attenuation_basis"] not in ("maximum", "nominal"):
            raise CableError(f"{r['slug']}: attenuation_basis is maximum or nominal.")
        out[r["slug"]] = Coax(attenuation=pts, **r)
    return out


def _key(name: str) -> str:
    text = name.lower().replace("/u", "").replace("category", "cat")
    return re.sub(r"[^a-z0-9]", "", text)


@cache
def _index() -> dict[str, tuple[str, ...]]:
    found: dict[str, list[str]] = {}
    for c in _all().values():
        names = {c.slug, c.name, *getattr(c, "aliases", ())}
        if isinstance(c, Coax):
            names.add(c.family)
        for n in names:
            slugs = found.setdefault(_key(n), [])
            if c.slug not in slugs:
                slugs.append(c.slug)
    return {k: tuple(v) for k, v in found.items()}


def cables(kind: str = "") -> tuple[Cable, ...]:
    """Every cable, or only one ``kind`` ("twisted-pair" or "coax")."""
    if kind and kind not in KINDS:
        raise CableError(f"“{kind}” is not a kind of copper cable (use {', '.join(KINDS)}).")
    return tuple(c for c in _all().values() if not kind or c.kind == kind)


def cable(name: str) -> Cable:
    """A cable by slug, name or alias, written any common way: ``Cat 6A``, ``cat6a``,
    ``Category 6A``, ``Class EA``, ``rg6-ccs``. A coax family with several cables (``RG-6``)
    is refused with their slugs, since their losses differ."""
    slugs = _index().get(_key(name), ())
    if len(slugs) > 1:
        raise CableError(f"“{name}” could be {', '.join(slugs)}; name one.")
    if not slugs:
        known = ", ".join(c.slug for c in _all().values())
        raise CableError(f"“{name}” is not a known copper cable (use {known}).")
    return _all()[slugs[0]]
