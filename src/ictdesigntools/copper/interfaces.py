"""Copper interfaces and whether a planned link meets them, from ``data/copper_interfaces.toml``.
The copper counterpart of ``optical.interfaces``.

Three families:

* **BASE-T** Ethernet (100BASE-TX to 40GBASE-T): the categories each runs over and how far.
  ``assess()`` takes a link of ``copper.transmission.Span``s and checks the weakest part's
  category, the length, and the link's own limits (``copper.transmission.check``).
* **DOCSIS** cable modems: the downstream level window and the most upstream transmit power,
  which ``copper.budget`` checks an RF level budget against.
* **SDI** video over coax: the most cable loss at half the clock frequency a receiver is
  designed to equalize, which gives each cable's reach.

>>> from ictdesigntools.copper.transmission import Span
>>> a = assess("10GBASE-T", [Span("Cat 6", 50), Span("Cat 6", 5, cord_awg=24)])
>>> a.passes, a.reach_m
(True, 55.0)
>>> a = assess("10gbase-t", [Span("Cat 6", 85), Span("Cat 6", 5, cord_awg=24)])
>>> [r.what for r in a.results if not r.passes]
['length']
>>> interface("12G-SDI").half_clock_mhz, sdi_reach_m("12g-sdi", "rg6-bc")
(5940.0, 69.4)
>>> assess("hd-sdi", coax="rg59-bc", length_m=100).passes
False
"""

import re
from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError
from .media import CableError, Coax, cable
from .transmission import Span, TransmissionError, check, weakest

FAMILIES = ("base-t", "docsis", "sdi")


class InterfaceError(ICTDesignError):
    """An unknown interface, or a link it cannot be assessed over."""


@dataclass(frozen=True, slots=True)
class Interface:
    """A copper interface and what it needs from its link; which fields are set depends on the
    family."""

    slug: str
    name: str
    family: str
    clause: str
    source: str
    gbps: float = 0.0
    pairs: int = 0
    nyquist_mhz: float = 0.0
    reach: tuple[tuple[str, float], ...] = ()  # (category, max_m), lowest category first
    downstream_mhz: tuple[float, float] | None = None
    upstream_mhz: tuple[float, float] | None = None
    rx_dbmv: tuple[float, float] | None = None
    tx_max_dbmv: float | None = None
    max_db_at_half_clock: float | None = None

    @property
    def half_clock_mhz(self) -> float:
        """Half the clock frequency of an SDI signal, where its cable loss is judged."""
        return round(self.gbps * 500, 1)


@dataclass(frozen=True, slots=True)
class Result:
    """One requirement: ``value`` against ``limit``; ``passes`` says whether it is met."""

    what: str
    value: float
    limit: float
    unit: str
    passes: bool


@dataclass(frozen=True, slots=True)
class Assessment:
    """Whether an interface works over a link, requirement by requirement."""

    interface: Interface
    results: tuple[Result, ...]
    problems: tuple[str, ...] = ()
    reach_m: float | None = None  # the longest link the interface allows on this one

    @property
    def failures(self) -> tuple[str, ...]:
        out = list(self.problems)
        out += [f"{r.what}: {r.value:g} {r.unit} against {r.limit:g}" for r in self.results
                if not r.passes]  # fmt: skip
        return tuple(out)

    @property
    def passes(self) -> bool:
        return not self.failures


@cache
def _all() -> dict[str, Interface]:
    out = {}
    for row in rows("copper_interfaces", "interface"):
        r = dict(row)
        if r["family"] not in FAMILIES:
            raise InterfaceError(f"{r['slug']}: family must be one of {FAMILIES}.")
        reach = tuple((x["category"], float(x["max_m"])) for x in r.pop("reach", ()))
        for key in ("downstream_mhz", "upstream_mhz", "rx_dbmv"):
            if key in r:
                r[key] = (float(r[key][0]), float(r[key][1]))
        out[r["slug"]] = Interface(reach=reach, **r)
    return out


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9.]", "", name.lower())


def interfaces(family: str = "") -> tuple[Interface, ...]:
    """Every interface, or one ``family`` ("base-t", "docsis" or "sdi")."""
    if family and family not in FAMILIES:
        raise InterfaceError(f"“{family}” is not a family (use {', '.join(FAMILIES)}).")
    return tuple(i for i in _all().values() if not family or i.family == family)


def interface(name: str) -> Interface:
    """An interface by slug or name, any case: ``10GBASE-T``, ``12g-sdi``, ``docsis-3.0``."""
    found = {_key(i.slug): i for i in _all().values()} | {_key(i.name): i for i in _all().values()}
    hit = found.get(_key(name))
    if hit is None:
        raise InterfaceError(f"“{name}” is not a known interface (use {', '.join(_all())}).")
    return hit


def _coax(name: str) -> Coax:
    try:
        found = cable(name)
    except CableError as e:
        raise InterfaceError(str(e)) from None
    if not isinstance(found, Coax):
        raise InterfaceError(f"{found.name} is not coaxial cable.")
    return found


def sdi_reach_m(iface: str | Interface, coax: str) -> float:
    """How far an SDI signal runs over ``coax`` before its loss at half the clock frequency
    reaches what receivers are designed to equalize."""
    i = iface if isinstance(iface, Interface) else interface(iface)
    if i.family != "sdi":
        raise InterfaceError(f"{i.name} is not an SDI interface.")
    c = _coax(coax)
    try:
        per_100m = c.attenuation_db_per_100m(i.half_clock_mhz)
    except CableError as e:
        raise InterfaceError(str(e)) from None
    return round(_sdi_max_db(i) / per_100m * 100, 1)


def _sdi_max_db(i: Interface) -> float:
    if i.max_db_at_half_clock is None:
        raise InterfaceError(f"{i.name} gives no loss at half the clock frequency.")
    return i.max_db_at_half_clock


def _reach(i: Interface, category) -> float | None:
    """The interface's longest link over ``category``: the best row it meets."""
    best = None
    for cat, max_m in i.reach:
        if weakest([cat, category]).slug == cable(cat).slug:  # category is at least cat
            best = max_m if best is None else max(best, max_m)
    return best


def assess(iface: str | Interface, spans=(), connections: int | None = None,
           coax: str = "", length_m: float = 0.0) -> Assessment:  # fmt: skip
    """Whether ``iface`` works over a link: a list of twisted-pair ``Span``s (with
    ``connections``, default the channel's four) for BASE-T, or ``length_m`` of ``coax`` for
    SDI. DOCSIS levels are assessed by ``copper.budget``."""
    i = iface if isinstance(iface, Interface) else interface(iface)
    if i.family == "base-t":
        spans = tuple(spans)
        if not spans or not all(isinstance(s, Span) for s in spans):
            raise InterfaceError(f"{i.name} is assessed over a list of twisted-pair Spans.")
        low = weakest(s.category for s in spans)
        reach = _reach(i, low)
        length = round(sum(s.length_m for s in spans), 2)
        if reach is None:
            lowest = cable(i.reach[0][0]).name
            return Assessment(i, (), (f"{i.name} needs at least {lowest}; the link is "
                                      f"{low.name}.",))  # fmt: skip
        results = [Result("length", length, reach, "m", length <= reach)]
        problems = []
        try:
            c = check(spans, "channel", connections)
            problems += [f"Channel: {f}" for f in c.failures]
        except TransmissionError as e:
            problems.append(f"Channel limits not checked: {e}")
        return Assessment(i, tuple(results), tuple(problems), reach)
    if i.family == "sdi":
        if not coax:
            raise InterfaceError(f"{i.name} is assessed over a length of coax.")
        run = _coax(coax)
        try:
            loss = run.insertion_loss_db(i.half_clock_mhz, length_m)
        except CableError as e:
            raise InterfaceError(str(e)) from None
        most = _sdi_max_db(i)
        res = Result(f"loss at {i.half_clock_mhz:g} MHz", loss, most, "dB", loss <= most)
        return Assessment(i, (res,), (), sdi_reach_m(i, coax))
    raise InterfaceError(f"{i.name}: use copper.budget for DOCSIS levels.")
