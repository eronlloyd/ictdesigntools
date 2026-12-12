"""Power over Ethernet planning: whether each powered device (PD) gets its power over its
cable, and whether a switch's PoE budget and power supply cover its ports. Data from
``data/poe.toml``; the first part of #135.

**Types and classes.** A PSE (the switch port) is Type 1 to 4 (IEEE 802.3af, 802.3at and
802.3bt) and powers two or four pairs; a PD asks for a power class, 0 to 8. Each class has the
most a PD may draw (``pd_w``) and what a PSE allocates for it over a worst-case channel
(``pse_w``):

>>> power_class(8).pd_w, power_class(8).pse_w, pse_type("802.3bt Type 4").min_v
(71.3, 90.0, 52)

**Cable loss.** The PSE must send more than the PD draws, because the cable's DC resistance
takes some. For a channel loop resistance ``R`` (one pair set out and one back, or two pair
sets in parallel for four-pair power) and the PSE's lowest voltage ``V``, the PSE power that
delivers ``P_PD`` is ``V·(V − √(V² − 4·R·P_PD)) / (2·R)`` (the 802.3bt overview's Eq. 5), and
the current is that power over ``V``. With the standard's worst-case channel this gives the
class table back:

>>> round(pse_power_w(25.5, 50, 12.5), 2), round(pse_power_w(71.3, 52, 6.25), 2)
(30.0, 90.04)

**Ports.** ``port()`` works a ``Port`` through over its real cable: gauge, length,
temperature and cords:

>>> r = port(Port("AP-1", pd_class=6, length_m=90, cord_m=5), "Type 3")
>>> r.passes, r.pairs, r.channel_ohm, r.pse_w, r.current_per_pair_set_a, r.cable_loss_w
(True, 4, 4.0, 56.02, 0.56, 5.02)
>>> for problem in port(Port("Cam-7", pd_class=5), "Type 2").failures:
...     print(problem)
A Type 2 PSE assigns classes up to 4, not 5.
Class 5 needs four-pair power; a Type 2 PSE powers two pairs.

**Switch budget.** ``budget()`` adds the ports up by class allocation, or by the power each
device draws over its own cable (``method="draw"``), against the switch's PoE budget. When it
is short, the lowest-priority ports are the ones the switch would deny. It also sizes the
supply: AC input from the PSU's efficiency, VA for a UPS, and the heat left in the room:

>>> sw = Switch("IDF-2 SW1", budget_w=400, pse="Type 4", base_w=60)
>>> ports = [Port(f"AP-{i}", pd_class=6, priority=1) for i in range(1, 6)]
>>> ports += [Port(f"Cam-{i}", pd_class=4) for i in range(1, 5)]
>>> b = budget(sw, ports)
>>> b.demand_w, b.headroom_w, b.denied
(420.0, -20.0, ('Cam-4',))
>>> b2 = budget(sw, ports, method="draw")
>>> b2.passes, b2.demand_w, b2.ac_input_w, b2.ups_va, b2.heat_btu_per_h
(True, 391.02, 501.13, 527.51, 375.7)

**Bundles.** Power heats each cable by its I²R loss, and a bundle holds the heat in: the rise
at its center grows with the number of cables. ``bundle()`` works it out for open air or tray
and for conduit, checks it against TSB-184-A's 15 °C and the cable's rating, and checks NEC
Table 725.144 for the bundle's gauge and size; ``max_bundle()`` finds the most cables that
pass, and ``derated_horizontal_m()`` how far the heat shortens a link:

>>> hot = bundle(96, 0.96, awg=23, ambient_c=30)  # Type 4 on every cable
>>> hot.rise_c, hot.conductor_c
(18.11, 48.1)
>>> hot.current_per_conductor_a, hot.nec_limit_a, hot.nec_allowed
(0.48, 0.4, False)
>>> print(hot.failures[0])
The bundle's center rises 18.11 °C; TSB-184-A recommends at most 15 °C.
>>> max_bundle(0.96, awg=23), max_bundle(0.96, awg=23, installed_in="conduit")
(80, 48)
>>> derated_horizontal_m(hot.conductor_c)
79.7

The bundle model is a simple one, calibrated to the rises TSB-184-A reports, and it gives the
published 100-cable capacities to within about 10 %; TSB-184-A's own tables, and the maker's
data for a particular cable, are better where they are to hand.

The voltage, current and class values come from the Ethernet Alliance's free 802.3bt overview
and are tracked for checking against IEEE 802.3 in a needs-validation issue, as are the NEC
and TSB-184-A values. Conductor resistance is from the NBS copper wire tables.
"""

import math
import re
from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError
from ..units import ft_to_m
from .media import COPPER_ALPHA_PER_C

METHODS = ("class", "draw")
W_TO_BTU_PER_H = 3.412142
DEFAULT_PSU_EFFICIENCY = 0.9  # a planning value: take the switch's own figure where given
DEFAULT_POWER_FACTOR = 0.95


class PoEError(ICTDesignError):
    """An unknown type or class, or a port the inputs cannot describe."""


@dataclass(frozen=True, slots=True)
class PseType:
    """A PSE type (1 to 4): its voltage range, pairs, highest class, the channel it is
    designed for and its current per pair set."""

    slug: str
    name: str
    standard: str
    min_v: float
    max_v: float
    pairs: int
    max_class: int
    channel_ohm: float  # the worst-case loop resistance of one pair set
    max_current_a: float  # per pair set
    source: str


@dataclass(frozen=True, slots=True)
class PowerClass:
    """A PD power class: what the device may draw and what the PSE allocates for it."""

    number: int
    pd_w: float
    pse_w: float
    four_pair: bool
    source: str


@cache
def _types() -> dict[str, PseType]:
    return {r["slug"]: PseType(**r) for r in rows("poe", "pse_type")}


@cache
def _classes() -> dict[int, PowerClass]:
    out = {}
    for r in rows("poe", "power_class"):
        r = dict(r)
        n = int(r.pop("slug"))
        out[n] = PowerClass(number=n, **r)
    return out


@cache
def _gauges() -> dict[int, float]:
    return {r["awg"]: r["ohm_per_kft"] for r in rows("poe", "gauge")}


def pse_type(name: str | int) -> PseType:
    """A PSE type by number or name: ``4``, ``"Type 4"``, ``"type4"``, ``"802.3bt Type 4"``."""
    m = re.search(r"([1-4])\s*$", str(name).strip())
    found = _types().get(f"type{m[1]}") if m else None
    if found is None:
        raise PoEError(f"“{name}” is not a PSE type (use Type 1, 2, 3 or 4).")
    return found


def power_class(number: int) -> PowerClass:
    """A PD power class, 0 to 8."""
    found = _classes().get(number)
    if found is None:
        raise PoEError(f"“{number}” is not a power class (use 0 to 8).")
    return found


def class_for(draw_w: float) -> PowerClass:
    """The lowest class (1 to 8) whose PD power covers ``draw_w``."""
    for n in range(1, 9):
        if power_class(n).pd_w >= draw_w:
            return power_class(n)
    raise PoEError(f"{draw_w:g} W is more than Class 8 gives ({power_class(8).pd_w:g} W).")


def conductor_resistance_ohm(awg: int, length_m: float, temperature_c: float = 20.0) -> float:
    """The DC resistance of one solid copper conductor of ``awg``, ``length_m`` long."""
    per_kft = _gauges().get(awg)
    if per_kft is None:
        raise PoEError(f"No resistance for {awg} AWG (use {', '.join(map(str, _gauges()))}).")
    if length_m < 0:
        raise PoEError("A length cannot be negative.")
    return per_kft * length_m / ft_to_m(1000) * (1 + COPPER_ALPHA_PER_C * (temperature_c - 20))


def pse_power_w(pd_w: float, voltage_v: float, channel_ohm: float) -> float:
    """The power a PSE at ``voltage_v`` must send so that ``pd_w`` reaches the PD over a
    channel of ``channel_ohm`` loop resistance. Raises ``PoEError`` when no current can."""
    if channel_ohm <= 0:
        return pd_w
    disc = voltage_v**2 - 4 * channel_ohm * pd_w
    if disc < 0:
        raise PoEError(f"{pd_w:g} W cannot reach the PD from {voltage_v:g} V over "
                       f"{channel_ohm:g} ohm.")  # fmt: skip
    return voltage_v * (voltage_v - math.sqrt(disc)) / (2 * channel_ohm)


@dataclass(frozen=True, slots=True)
class Port:
    """A powered device on one switch port. Give its ``pd_class``, or the power it
    ``draw_w``s (which picks the lowest class that covers it), or both. The cable is
    ``length_m`` of ``awg`` horizontal cable at ``temperature_c`` plus ``cord_m`` of
    ``cord_awg`` cords. ``four_pair`` defaults to what the class and PSE need; ``priority``
    is higher for ports to keep when the budget is short."""

    name: str
    pd_class: int | None = None
    draw_w: float | None = None
    length_m: float = 90.0
    awg: int = 24
    cord_m: float = 10.0
    cord_awg: int = 24
    temperature_c: float = 20.0
    four_pair: bool | None = None
    priority: int = 0

    def __post_init__(self):
        if self.pd_class is None and self.draw_w is None:
            raise PoEError(f"{self.name}: give a power class or a draw.")
        if self.pd_class is not None:
            power_class(self.pd_class)
        if self.draw_w is not None and self.draw_w <= 0:
            raise PoEError(f"{self.name}: a draw must be more than 0 W.")

    @property
    def power_class(self) -> PowerClass:
        if self.pd_class is not None:
            return power_class(self.pd_class)
        if self.draw_w is None:
            raise PoEError(f"{self.name}: give a power class or a draw.")
        return class_for(self.draw_w)

    @property
    def pd_w(self) -> float:
        """What the device draws: its ``draw_w``, else its class's most."""
        return self.draw_w if self.draw_w is not None else self.power_class.pd_w

    def conductor_ohm(self) -> float:
        """One conductor's resistance end to end, horizontal cable and cords."""
        return conductor_resistance_ohm(
            self.awg, self.length_m, self.temperature_c
        ) + conductor_resistance_ohm(self.cord_awg, self.cord_m, self.temperature_c)


@dataclass(frozen=True, slots=True)
class PortResult:
    """One port worked out over its cable; ``failures`` names any limit it breaks."""

    port: Port
    pse: PseType
    pairs: int
    channel_ohm: float  # loop resistance the power flows through
    pse_w: float  # what the PSE sends for the device's draw over this cable
    allocated_w: float  # what the PSE reserves for the device's class
    current_per_pair_set_a: float
    pd_voltage_v: float  # at the PSE's lowest voltage
    cable_loss_w: float
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def port(p: Port, pse: str | int = "Type 4") -> PortResult:
    """Work out one port: the pairs it uses, its channel resistance, what the PSE sends and
    reserves, the current per pair set, and the voltage and loss along the cable. A failure
    names the limit: the class or pairs the PSE can't give, more current than the type
    allows, or a draw that over this cable needs more than the class reserves."""
    t = pse_type(pse)
    c = p.power_class
    problems = []
    if c.number > t.max_class:
        problems.append(f"A {t.name} PSE assigns classes up to {t.max_class}, not {c.number}.")
    want_four = c.four_pair if p.four_pair is None else p.four_pair
    if p.four_pair is False and c.four_pair:
        problems.append(f"Class {c.number} needs four-pair power.")
    if want_four and t.pairs < 4:
        problems.append(
            f"Class {c.number} needs four-pair power; a {t.name} PSE powers two pairs."
            if c.four_pair else f"A {t.name} PSE powers two pairs, not four."
        )  # fmt: skip
    structural = bool(problems)  # the PSE can't power this class at all
    pairs = 4 if want_four and t.pairs == 4 else 2
    sets = pairs // 2
    # A pair set's loop: each pair's two conductors in parallel, out on one pair and back on
    # the other, so one conductor's resistance; pair sets in parallel divide it.
    r = p.conductor_ohm() / sets
    if r * sets > t.channel_ohm:
        problems.append(
            f"The cable's pair set loop is {r * sets:.2f} ohm; a {t.name} PSE is designed for "
            f"{t.channel_ohm:g} ohm."
        )
    allocated = c.pse_w if t.slug != "type1" else pse_power_w(c.pd_w, t.min_v, t.channel_ohm)
    try:
        sent = pse_power_w(p.pd_w, t.min_v, r)
    except PoEError as e:
        return PortResult(p, t, pairs, round(r, 2), math.inf, round(allocated, 2), math.inf,
                          0.0, math.inf, (*problems, str(e)))  # fmt: skip
    current = sent / t.min_v
    per_set = current / sets
    if not structural and per_set > t.max_current_a + 1e-9:
        problems.append(
            f"{per_set:.3f} A per pair set is more than a {t.name} PSE's {t.max_current_a:g} A."
        )
    if not structural and sent > allocated + 0.005:
        problems.append(
            f"{p.name} needs {sent:.2f} W from the PSE over this cable; Class {c.number} "
            f"reserves {allocated:.2f} W."
        )
    return PortResult(
        p, t, pairs, round(r, 2), round(sent, 2), round(allocated, 2), round(per_set, 3),
        round(t.min_v - current * r, 2), round(current**2 * r, 2), tuple(problems),
    )  # fmt: skip


@dataclass(frozen=True, slots=True)
class Switch:
    """A switch's PoE budget, its PSE type, its own draw without PoE (``base_w``) and its
    supply's efficiency and power factor."""

    name: str
    budget_w: float
    pse: str | int = "Type 4"
    base_w: float = 0.0
    psu_efficiency: float = DEFAULT_PSU_EFFICIENCY
    power_factor: float = DEFAULT_POWER_FACTOR

    def __post_init__(self):
        pse_type(self.pse)
        if self.budget_w < 0 or self.base_w < 0:
            raise PoEError("A budget or base draw cannot be negative.")
        if not 0 < self.psu_efficiency <= 1 or not 0 < self.power_factor <= 1:
            raise PoEError("Efficiency and power factor are between 0 and 1.")


@dataclass(frozen=True, slots=True)
class BudgetResult:
    """A switch's ports against its PoE budget, with the supply they need."""

    switch: Switch
    method: str
    ports: tuple[PortResult, ...]
    demand_w: float
    denied: tuple[str, ...]

    @property
    def headroom_w(self) -> float:
        return round(self.switch.budget_w - self.demand_w, 2)

    @property
    def failures(self) -> tuple[str, ...]:
        out = [f"{r.port.name}: {f}" for r in self.ports for f in r.failures]
        if self.headroom_w < 0:
            out.append(
                f"PoE demand is {self.demand_w:g} W against a {self.switch.budget_w:g} W "
                f"budget; the switch would deny {', '.join(self.denied)}."
            )
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.failures

    @property
    def ac_input_w(self) -> float:
        """The supply's AC input for the PoE demand (within budget) and the switch's draw."""
        poe = min(self.demand_w, self.switch.budget_w)
        return round((poe + self.switch.base_w) / self.switch.psu_efficiency, 2)

    @property
    def ups_va(self) -> float:
        """Apparent power, for sizing a UPS."""
        return round(self.ac_input_w / self.switch.power_factor, 2)

    @property
    def heat_btu_per_h(self) -> float:
        """Heat left in the room: the AC input less the power sent down the cables."""
        poe = min(self.demand_w, self.switch.budget_w)
        return round((self.ac_input_w - poe) * W_TO_BTU_PER_H, 1)


def budget(switch: Switch, ports, method: str = "class") -> BudgetResult:
    """A switch's ports against its PoE budget. ``method`` is ``"class"`` (each port reserves
    its class's PSE power, as most switches do without LLDP) or ``"draw"`` (each port takes
    what its device draws over its own cable, as LLDP or measured power allows). When the
    demand is over budget, ``denied`` lists the ports the switch would turn down, lowest
    priority and then highest port first, until the rest fit."""
    if method not in METHODS:
        raise PoEError(f"“{method}” is not a method (use {', '.join(METHODS)}).")
    results = tuple(port(p, switch.pse) for p in ports)
    names = [r.port.name for r in results]
    if len(set(names)) != len(names):
        raise PoEError("Each port needs its own name.")

    def need(r: PortResult) -> float:
        return r.allocated_w if method == "class" else r.pse_w

    demand = round(sum(need(r) for r in results), 2)
    denied, left = [], demand
    order = sorted(enumerate(results), key=lambda ir: (ir[1].port.priority, -ir[0]))
    for _, r in order:
        if left <= switch.budget_w:
            break
        denied.append(r.port.name)
        left -= need(r)
    return BudgetResult(switch, method, results, demand, tuple(denied))


# --- bundles ------------------------------------------------------------------------------------

TEMPERATURE_RISE_LIMIT_C = 15.0  # TIA TSB-184-A's recommended most rise above ambient
NEC_EXEMPT_A = 0.3  # 24 AWG or larger at no more than this per conductor: no Table 725.144
NEC_HALF_CONDUCTORS = 1.4  # Table 725.144 may rise by this when half the conductors carry current
NEC_RATINGS_C = (60, 75, 90)
NEC_AMBIENT_C = 30.0
MAX_BUNDLE = 1000


@dataclass(frozen=True, slots=True)
class Installation:
    """How a bundle is installed, and its calibrated thermal resistance (see the data file)."""

    slug: str
    name: str
    k_c_m_per_w: float
    source: str


@cache
def _installations() -> dict[str, Installation]:
    return {r["slug"]: Installation(**r) for r in rows("poe", "installation")}


def installation(name: str) -> Installation:
    """``"air"`` (open air or tray) or ``"conduit"``."""
    found = _installations().get(name.strip().lower())
    if found is None:
        raise PoEError(f"“{name}” is not an installation (use {', '.join(_installations())}).")
    return found


@dataclass(frozen=True, slots=True)
class BundleResult:
    """A powered bundle: the rise at its center, the conductor temperature there, and the NEC
    Table 725.144 limit for its gauge, size and cable rating."""

    cables: int
    current_per_pair_a: float
    powered_pairs: int
    awg: int
    installation: Installation
    ambient_c: float
    rating_c: int
    rise_c: float
    watts_per_m: float  # given off by each cable
    nec_limit_a: float | None  # per conductor; None when the NEC table doesn't apply
    nec_allowed: bool

    @property
    def current_per_conductor_a(self) -> float:
        return self.current_per_pair_a / 2

    @property
    def conductor_c(self) -> float:
        """The temperature at the bundle's center."""
        return round(self.ambient_c + self.rise_c, 1)

    @property
    def failures(self) -> tuple[str, ...]:
        out = []
        if self.rise_c > TEMPERATURE_RISE_LIMIT_C:
            out.append(
                f"The bundle's center rises {self.rise_c:g} °C; TSB-184-A recommends at most "
                f"{TEMPERATURE_RISE_LIMIT_C:g} °C."
            )
        if self.conductor_c > self.rating_c:
            out.append(
                f"The cable reaches {self.conductor_c:g} °C, over its {self.rating_c} °C rating."
            )
        if not self.nec_allowed:
            limit = "not allowed" if self.nec_limit_a == 0 else f"{self.nec_limit_a:g} A"
            out.append(
                f"{self.current_per_conductor_a:g} A per conductor in {self.cables} cables of "
                f"{self.awg} AWG is over NEC Table 725.144 ({limit} at {self.rating_c} °C); "
                f"use smaller bundles or LP-rated cable (LP-{_lp(self.current_per_conductor_a)})."
            )
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.failures


def _lp(amps: float) -> str:
    return f"{math.ceil(amps * 10 - 1e-9) / 10:.1f}A"


@cache
def _nec() -> tuple[dict, ...]:
    return tuple(rows("poe", "nec_ampacity"))


def nec_ampacity_a(awg: int, cables: int, rating_c: int = 60,
                   half_conductors: bool = False) -> float:  # fmt: skip
    """NEC Table 725.144: the most current per conductor for ``cables`` 4-pair cables of
    ``awg`` in a bundle, rated ``rating_c`` (60, 75 or 90 °C). 0 where the table doesn't allow
    the bundle (over 192 cables, or 26 AWG over 91). ``half_conductors`` applies the 1.4
    factor for cables with only two pairs powered. The table is for 30 °C ambient; a correction
    for hotter spaces isn't applied."""
    if rating_c not in NEC_RATINGS_C:
        raise PoEError(f"Cable is rated 60, 75 or 90 °C in Table 725.144, not {rating_c}.")
    if cables < 1:
        raise PoEError("A bundle has at least one cable.")
    gauges = {r["awg"] for r in _nec()}
    if awg not in gauges:
        raise PoEError(f"Table 725.144 covers {', '.join(map(str, sorted(gauges)))} AWG.")
    for r in _nec():
        if r["awg"] == awg and r["bundle"][0] <= cables <= r["bundle"][1]:
            a = r[f"a_{rating_c}c"]
            return round(a * NEC_HALF_CONDUCTORS, 2) if half_conductors else a
    return 0.0


def nec_applies(awg: int, current_per_conductor_a: float) -> bool:
    """Whether Table 725.144 limits the bundle: not for 24 AWG or larger conductors carrying at
    most 0.3 A each."""
    return not (awg <= 24 and current_per_conductor_a <= NEC_EXEMPT_A)


def _cable_watts_per_m(current_per_pair_a: float, powered_pairs: int, awg: int,
                       conductor_c: float) -> float:  # fmt: skip
    per_conductor = current_per_pair_a / 2
    r = conductor_resistance_ohm(awg, 1.0, conductor_c)
    return 2 * powered_pairs * per_conductor**2 * r


def bundle(
    cables: int,
    current_per_pair_a: float,
    awg: int = 24,
    installed_in: str = "air",
    ambient_c: float = 30.0,
    powered_pairs: int = 4,
    rating_c: int = 60,
) -> BundleResult:
    """The temperature rise at the center of a bundle of ``cables``, each with
    ``current_per_pair_a`` on ``powered_pairs`` pairs (2 or 4): ``k × cables × P``, with ``P``
    each cable's I²R loss per meter at the conductor's own (raised) temperature and ``k`` the
    installation's calibrated thermal resistance. Also checks NEC Table 725.144 for the
    bundle, at the cable's ``rating_c``."""
    if cables < 1:
        raise PoEError("A bundle has at least one cable.")
    if powered_pairs not in (2, 4):
        raise PoEError("Two or four pairs carry power.")
    if current_per_pair_a < 0:
        raise PoEError("A current cannot be negative.")
    inst = installation(installed_in)
    rise = 0.0
    for _ in range(50):  # resistance rises with temperature: settle the two together
        p = _cable_watts_per_m(current_per_pair_a, powered_pairs, awg, ambient_c + rise)
        new = inst.k_c_m_per_w * cables * p
        if abs(new - rise) < 1e-6:
            break
        rise = new
    per_conductor = current_per_pair_a / 2
    limit = None
    allowed = True
    if nec_applies(awg, per_conductor):
        limit = nec_ampacity_a(awg, cables, rating_c, half_conductors=powered_pairs == 2)
        allowed = per_conductor <= limit + 1e-9
    return BundleResult(cables, current_per_pair_a, powered_pairs, awg, inst, ambient_c,
                        rating_c, round(rise, 2), round(p, 4), limit, allowed)  # fmt: skip


def max_bundle(
    current_per_pair_a: float,
    awg: int = 24,
    installed_in: str = "air",
    ambient_c: float = 30.0,
    powered_pairs: int = 4,
    rating_c: int = 60,
) -> int:
    """The most cables a bundle may hold and still pass ``bundle()``: within the 15 °C rise,
    the cable's rating and NEC Table 725.144, counting up to ``MAX_BUNDLE``. 0 when even one
    cable fails."""
    n = 0
    for cables in range(1, MAX_BUNDLE + 1):
        if not bundle(cables, current_per_pair_a, awg, installed_in, ambient_c, powered_pairs,
                      rating_c).passes:  # fmt: skip
            break
        n = cables
    return n


def derated_horizontal_m(conductor_c: float, screened: bool = False,
                         horizontal_m: float = 90.0) -> float:  # fmt: skip
    """The horizontal cable length that has the insertion loss of ``horizontal_m`` at 20 °C
    when its conductors run at ``conductor_c``, from the TIA-568.2-D temperature derating:
    how far a hot bundle shortens the link."""
    from .media import CableError, temperature_factor

    try:
        return round(horizontal_m / temperature_factor(conductor_c, screened), 1)
    except CableError as e:
        raise PoEError(str(e)) from None
