"""Twisted-pair channels and permanent links: their limits across frequency, and checks of a
planned link of cable spans against them. The copper counterpart of ``optical.dispersion``.

A **channel** is everything between the equipment: up to 100 m with four connections. A
**permanent link** is the fixed cabling, up to 90 m with three. Limits come from
``data/copper_links.toml`` for Categories 5e, 6 and 6A, interpolated between the published
frequencies:

>>> ch = limits("Cat 6A")
>>> ch.insertion_loss_db(500), ch.next_db(500), ch.psanext_db(500)
(49.3, 26.1, 49.5)
>>> limits("Cat 6", "permanent-link").return_loss_db(100)
14.0

A link is a sequence of ``Span``s, each a length of one ``copper.media`` category, as solid
horizontal cable or as stranded cord of a given gauge. ``check()`` estimates its insertion
loss from the cable's and each connection's limits (worst case), and its delay and skew, and
compares them with the link's limits at every published frequency. It also checks length, the
number of connections, the cords' length, and that every part is at least the category the
link is to meet, since a channel performs at its weakest part:

>>> link = [Span("Cat 6A", 3, cord_awg=24), Span("Cat 6A", 90), Span("Cat 6A", 5, cord_awg=24)]
>>> result = check(link)
>>> result.passes, result.category.name, result.length_m
(True, 'Category 6A', 98.0)
>>> il = result.item("insertion_loss")  # the frequency with the least margin
>>> il.mhz, il.value, il.limit, il.margin
(1.0, 2.14, 2.3, 0.16)
>>> for problem in check([Span("Cat 6", 95), Span("Cat 6A", 5, cord_awg=26)],
...                      target="Cat 6A").failures:
...     print(problem)
Category 6 is below Category 6A: a channel performs at its weakest part.
Horizontal cable is 95 m; at most 90 m.
Insertion loss is 34.8 dB at 250 MHz; at most 33.9 dB.

Each part is taken at its limit, as TIA's own channel model does, so a link built to the
longest lengths sits at the limit. The limits are published rounded, to 0.1 dB and 1 ns, so a
value within half a step of one passes.

Crosstalk and return loss depend on how parts are made and installed, so they cannot be
estimated from a design; ``limits()`` gives them for test planning.
"""

import math
from dataclasses import dataclass, field
from functools import cache

from ..data import rows
from ..errors import ICTDesignError
from .media import CableError, TwistedPair, cable

LINKS = ("channel", "permanent-link")
MAX_HORIZONTAL_M = 90.0  # TIA-568.0-D: horizontal cable, whatever the cords
MAX_CORDS_M = 10.0  # patch, equipment and work area cords together in a 100 m channel
CONNECTION_DELAY_NS = 2.5  # each mated connection, as the TIA channel model assumes
CONNECTION_SKEW_NS = 1.25
TIA_CORDS_M = 7.0  # cords in the telecommunications room, in the MUTOA length formula


class TransmissionError(ICTDesignError):
    """A link, span or category that cannot be worked out."""


_LIMITS = {
    "il_db": "insertion loss",
    "next_db": "NEXT",
    "psnext_db": "PSNEXT",
    "acrf_db": "ACRF",
    "psacrf_db": "PSACRF",
    "return_loss_db": "return loss",
    "delay_ns": "propagation delay",
    "psanext_db": "PSANEXT",
    "psaacrf_db": "PSAACRF",
}
_LOG_LOG = ("il_db", "delay_ns")  # interpolated on a log-log scale; the rest in dB vs log f


@dataclass(frozen=True, slots=True)
class LinkLimits:
    """A category's channel or permanent link limits at the published frequencies."""

    slug: str
    category: TwistedPair
    link: str
    max_length_m: float
    max_connections: int
    max_skew_ns: float
    mhz: tuple[float, ...]
    values: dict[str, tuple[float, ...]] = field(hash=False)
    source: str = ""

    @property
    def max_mhz(self) -> float:
        return self.mhz[-1]

    def _at(self, key: str, mhz: float) -> float:
        found = self.values.get(key)
        if found is None:
            raise TransmissionError(
                f"{self.category.name} {self.link} has no {_LIMITS[key]} limit."
            )
        if not self.mhz[0] <= mhz <= self.mhz[-1]:
            raise TransmissionError(
                f"{self.category.name} {self.link} is specified from {self.mhz[0]:g} to "
                f"{self.mhz[-1]:g} MHz."
            )
        for i in range(len(self.mhz) - 1):
            f0, f1 = self.mhz[i], self.mhz[i + 1]
            if f0 <= mhz <= f1:
                v0, v1 = found[i], found[i + 1]
                t = math.log(mhz / f0) / math.log(f1 / f0)
                if key in _LOG_LOG:
                    return round(math.exp(math.log(v0) + t * math.log(v1 / v0)), 2)
                return round(v0 + t * (v1 - v0), 2)
        return found[0]  # one frequency only

    def insertion_loss_db(self, mhz: float) -> float:
        """The most insertion loss at ``mhz``."""
        return self._at("il_db", mhz)

    def next_db(self, mhz: float) -> float:
        return self._at("next_db", mhz)

    def psnext_db(self, mhz: float) -> float:
        return self._at("psnext_db", mhz)

    def acrf_db(self, mhz: float) -> float:
        return self._at("acrf_db", mhz)

    def psacrf_db(self, mhz: float) -> float:
        return self._at("psacrf_db", mhz)

    def return_loss_db(self, mhz: float) -> float:
        return self._at("return_loss_db", mhz)

    def delay_ns(self, mhz: float) -> float:
        """The most propagation delay at ``mhz``."""
        return self._at("delay_ns", mhz)

    def psanext_db(self, mhz: float) -> float:
        """The least power-sum alien NEXT from neighboring links (Category 6A)."""
        return self._at("psanext_db", mhz)

    def psaacrf_db(self, mhz: float) -> float:
        """The least power-sum alien ACRF (Category 6A)."""
        return self._at("psaacrf_db", mhz)

    def at(self, mhz: float) -> dict[str, float]:
        """Every limit this link has, at ``mhz``, keyed as in the data file."""
        return {k: self._at(k, mhz) for k in self.values}


@cache
def _all() -> dict[tuple[str, str], LinkLimits]:
    out = {}
    for row in rows("copper_links", "link"):
        r = dict(row)
        if r["link"] not in LINKS:
            raise TransmissionError(f"{r['slug']}: link must be one of {LINKS}.")
        mhz = tuple(float(f) for f in r.pop("mhz"))
        values = {k: tuple(float(v) for v in r.pop(k)) for k in _LIMITS if k in r}
        cat = cable(r.pop("category"))
        if not isinstance(cat, TwistedPair):
            raise TransmissionError(f"{r['slug']}: {cat.name} is not twisted pair.")
        out[(cat.slug, r["link"])] = LinkLimits(category=cat, mhz=mhz, values=values, **r)
    return out


def _twisted_pair(name: str) -> TwistedPair:
    try:
        found = cable(name)
    except CableError as e:
        raise TransmissionError(str(e)) from None
    if not isinstance(found, TwistedPair):
        raise TransmissionError(f"{found.name} is not twisted pair.")
    return found


def limits(category: str, link: str = "channel") -> LinkLimits:
    """A category's ``channel`` or ``permanent-link`` limits."""
    if link not in LINKS:
        raise TransmissionError(f"“{link}” is not a link (use {', '.join(LINKS)}).")
    cat = _twisted_pair(category)
    found = _all().get((cat.slug, link))
    if found is None:
        have = sorted({c for c, _ in _all()})
        raise TransmissionError(
            f"{cat.name} has no {link} limits in this library yet (use {', '.join(have)})."
        )
    return found


def connection_loss_db(category: str, mhz: float) -> float:
    """The most insertion loss of one mated connection of ``category`` at ``mhz``, from
    ``copper.components``."""
    from .components import ComponentError
    from .components import category as hardware

    try:
        return hardware(category).insertion_loss_db(mhz)
    except ComponentError as e:
        raise TransmissionError(str(e)) from None


@dataclass(frozen=True, slots=True)
class Span:
    """``length_m`` of one twisted-pair category: solid horizontal cable, or stranded cord of
    ``cord_awg`` (24, 26 or 28), at ``temperature_c``."""

    cable: str
    length_m: float
    cord_awg: int | None = None
    temperature_c: float = 20.0
    screened: bool = False

    def __post_init__(self):
        if self.length_m < 0:
            raise TransmissionError("A span's length cannot be negative.")
        _twisted_pair(self.cable)

    @property
    def category(self) -> TwistedPair:
        return _twisted_pair(self.cable)

    @property
    def is_cord(self) -> bool:
        return self.cord_awg is not None

    def insertion_loss_db(self, mhz: float) -> float:
        try:
            return self.category.insertion_loss_db(
                mhz, self.length_m, self.temperature_c, self.screened, self.cord_awg
            )
        except CableError as e:
            raise TransmissionError(str(e)) from None


@dataclass(frozen=True, slots=True)
class Item:
    """One check: the link's ``value`` against its ``limit``, at ``mhz`` when it varies with
    frequency (the frequency with the least margin)."""

    key: str
    label: str
    value: float
    limit: float
    unit: str
    mhz: float | None = None

    @property
    def margin(self) -> float:
        """How far inside the limit the value is (negative when outside)."""
        return round(self.limit - self.value, 2)

    @property
    def passes(self) -> bool:
        """Within the limit, or within half its published step (0.1 dB, 1 ns) of it, since
        the limits are published rounded."""
        return self.margin >= -_HALF_STEP.get(self.unit, 0.0) - 1e-9


_HALF_STEP = {"dB": 0.05, "ns": 0.5}


@dataclass(frozen=True, slots=True)
class Check:
    """A planned link checked against its category's limits: ``items`` with their margins,
    and ``problems`` that aren't margins (category, lengths, cords, connections)."""

    limits: LinkLimits
    spans: tuple[Span, ...]
    connections: int
    items: tuple[Item, ...]
    problems: tuple[str, ...]

    @property
    def category(self) -> TwistedPair:
        """The category the link is checked at."""
        return self.limits.category

    @property
    def length_m(self) -> float:
        return round(float(sum(s.length_m for s in self.spans)), 2)

    def item(self, key: str) -> Item:
        return next(i for i in self.items if i.key == key)

    @property
    def failures(self) -> tuple[str, ...]:
        """Why the link fails, or () when it passes."""
        out = list(self.problems)
        for i in self.items:
            if not i.passes:
                at = f" at {i.mhz:g} MHz" if i.mhz else ""
                out.append(f"{i.label} is {i.value:g} {i.unit}{at}; at most {i.limit:g} {i.unit}.")
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.failures


def weakest(categories) -> TwistedPair:
    """The lowest of ``categories``: the one a link built from them performs at."""
    found = [_twisted_pair(c) if isinstance(c, str) else c for c in categories]
    if not found:
        raise TransmissionError("No categories given.")
    order = [c.slug for c in _ordered()]
    return min(found, key=lambda c: order.index(c.slug))


@cache
def _ordered() -> tuple[TwistedPair, ...]:
    from .media import cables

    return tuple(c for c in cables("twisted-pair") if isinstance(c, TwistedPair))


def check(spans, link: str = "channel", connections: int | None = None,
          target: str = "") -> Check:  # fmt: skip
    """A planned ``link`` of ``spans`` against its category's limits. ``connections`` defaults
    to the most the link allows (four for a channel, three for a permanent link). ``target``
    is the category it must meet; by default the weakest span's."""
    spans = tuple(spans)
    if not spans:
        raise TransmissionError("A link needs at least one span.")
    low = weakest(s.category for s in spans)
    goal = _twisted_pair(target) if target else low
    lim = limits(goal.slug, link)
    n = lim.max_connections if connections is None else connections
    if n < 0:
        raise TransmissionError("The number of connections cannot be negative.")

    problems = []
    if weakest([low, goal]) is not goal:
        problems.append(f"{low.name} is below {goal.name}: a channel performs at its weakest part.")
    horizontal = sum(s.length_m for s in spans if not s.is_cord)
    cords = sum(s.length_m for s in spans if s.is_cord)
    if horizontal > MAX_HORIZONTAL_M:
        problems.append(f"Horizontal cable is {horizontal:g} m; at most {MAX_HORIZONTAL_M:g} m.")
    if link == "permanent-link" and cords:
        problems.append("A permanent link has no cords; check them as part of a channel.")
    if link == "channel" and cords > MAX_CORDS_M:
        problems.append(f"Cords total {cords:g} m; at most {MAX_CORDS_M:g} m.")
    if n > lim.max_connections:
        problems.append(f"{n} connections; a {link} has at most {lim.max_connections}.")

    def loss(mhz):
        cable_db = sum(s.insertion_loss_db(mhz) for s in spans)
        return round(cable_db + n * connection_loss_db(goal.slug, mhz), 2)

    def delay(mhz):
        cable_ns = sum(s.category.delay_ns(mhz, s.length_m) for s in spans)
        return round(cable_ns + n * CONNECTION_DELAY_NS, 2)

    top = min(s.category.max_mhz for s in spans)  # a lower category isn't specified higher
    freqs = [f for f in lim.mhz if f <= top]

    def worst(key, label, unit, value_at, limit_at):
        found = [Item(key, label, value_at(f), limit_at(f), unit, f) for f in freqs]
        return min(found, key=lambda i: i.margin)

    try:
        items = (
            Item("length", "Length", round(float(horizontal + cords), 2), lim.max_length_m, "m"),
            worst("insertion_loss", "Insertion loss", "dB", loss, lim.insertion_loss_db),
            worst("delay", "Propagation delay", "ns", delay, lim.delay_ns),
            Item("skew", "Delay skew",
                 round(sum(s.category.max_skew_ns(s.length_m) for s in spans)
                       + n * CONNECTION_SKEW_NS, 2), lim.max_skew_ns, "ns"),
        )  # fmt: skip
    except CableError as e:
        raise TransmissionError(str(e)) from None
    return Check(lim, spans, n, items, tuple(problems))


def combined_cord_length_m(horizontal_m: float, cord_awg: int = 24) -> float:
    """The most cord a channel may have with ``horizontal_m`` of horizontal cable, when the
    cords are ``cord_awg``: ``C = (102 − H) / (1 + D)``, the multi-user telecommunications
    outlet formula of ANSI/TIA-568.0-D, with ``D`` the cord's derating over horizontal cable."""
    from .media import cord_factor

    if not 0 <= horizontal_m <= MAX_HORIZONTAL_M:
        raise TransmissionError(f"Horizontal cable must be 0 to {MAX_HORIZONTAL_M:g} m.")
    try:
        d = cord_factor(cord_awg) - 1
    except CableError as e:
        raise TransmissionError(str(e)) from None
    return round(min((102 - horizontal_m) / (1 + d), 100 - horizontal_m), 2)
