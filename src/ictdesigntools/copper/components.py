"""Copper components, from ``data/copper_components.toml``: twisted-pair connecting hardware by
category, and coaxial splitters. The copper counterpart of ``optical.components``, where a
connector's ``grade()`` becomes its ``category()`` and ``splitter()`` keeps its name.

>>> c = category("Cat 6A")
>>> c.iec_unscreened, c.iec_screened, c.max_untwist_mm
('IEC 60603-7-41', 'IEC 60603-7-51', 13)
>>> c.insertion_loss_db(500)
0.447
>>> category("Class FA").iec_screened
'IEC 60603-7-71'

A channel performs at its weakest part, so mated parts of different categories rate at the
lowest:

>>> mated_category(["Cat 6A", "cat6", "Cat 6A"]).name
'Category 6'

Coaxial splitters lose more at higher frequency, and an unbalanced splitter's ports differ:

>>> s = splitter(3)
>>> s.insertion_loss_db(1000), s.insertion_loss_db(1000, port=1), s.insertion_loss_db(100)
(7.8, 3.9, 7.0)
>>> splitter("8-way").isolation_db(600), splitter(4).return_loss_db(600)
(30.0, 22.0)
"""

import re
from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError
from .media import CableError, TwistedPair, cable


class ComponentError(ICTDesignError):
    """An unknown category or splitter, or a frequency a component isn't specified at."""


@dataclass(frozen=True, slots=True)
class ConnectorCategory:
    """A category of twisted-pair connecting hardware."""

    category: TwistedPair
    iec_unscreened: str
    iec_screened: str
    max_mhz: float
    source: str
    il_db_per_sqrt_mhz: float = 0.0
    max_untwist_mm: float = 0.0

    @property
    def slug(self) -> str:
        return self.category.slug

    @property
    def name(self) -> str:
        return self.category.name

    def insertion_loss_db(self, mhz: float) -> float:
        """The most insertion loss of one mated connection at ``mhz``."""
        if not self.il_db_per_sqrt_mhz:
            raise ComponentError(f"{self.name} connecting hardware has no loss in this library.")
        if not 1 <= mhz <= self.max_mhz:
            raise ComponentError(
                f"{self.name} hardware is specified from 1 to {self.max_mhz:g} MHz."
            )
        return round(self.il_db_per_sqrt_mhz * mhz**0.5, 3)


def _twisted_pair(name: str) -> TwistedPair:
    try:
        found = cable(name)
    except CableError as e:
        raise ComponentError(str(e)) from None
    if not isinstance(found, TwistedPair):
        raise ComponentError(f"{found.name} is not twisted pair.")
    return found


@cache
def _connectors() -> dict[str, ConnectorCategory]:
    out = {}
    for row in rows("copper_components", "connector"):
        r = dict(row)
        cat = _twisted_pair(r.pop("slug"))
        out[cat.slug] = ConnectorCategory(category=cat, **r)
    return out


def categories() -> tuple[ConnectorCategory, ...]:
    """Every category of connecting hardware, lowest first."""
    return tuple(_connectors().values())


def category(name: str) -> ConnectorCategory:
    """Connecting hardware of a category, named as ``copper.media`` reads it: ``Cat 6A``,
    ``cat6a``, ``Class EA``."""
    cat = _twisted_pair(name)
    found = _connectors().get(cat.slug)
    if found is None:
        raise ComponentError(f"{cat.name} has no connecting hardware in this library.")
    return found


def mated_category(parts) -> TwistedPair:
    """The category a set of mated parts (cable, cords, jacks, plugs, panels) performs at: the
    lowest of them."""
    found = [_twisted_pair(p) if isinstance(p, str) else p for p in parts]
    if not found:
        raise ComponentError("No parts given.")
    order = [c.slug for c in categories()]
    for c in found:
        if c.slug not in order:
            raise ComponentError(f"{c.name} has no connecting hardware in this library.")
    return min(found, key=lambda c: order.index(c.slug))


# --- coaxial splitters ------------------------------------------------------------------------


Band = tuple[float, float, float]  # from_mhz, to_mhz, db


def _band(bands: tuple[Band, ...], mhz: float, worst, what: str, name: str) -> float:
    held = [db for lo, hi, db in bands if lo <= mhz <= hi]
    if not held:
        raise ComponentError(f"{name} sets no {what} at {mhz:g} MHz.")
    return worst(held)


@dataclass(frozen=True, slots=True)
class Splitter:
    """A coaxial splitter: its output groups (``ports`` and their insertion loss bands), and its
    return loss and isolation bands."""

    slug: str
    name: str
    ways: int
    outputs: tuple[tuple[int, tuple[Band, ...]], ...]
    return_loss: tuple[Band, ...]
    isolation: tuple[Band, ...]
    source: str

    def insertion_loss_db(self, mhz: float, port: int | None = None) -> float:
        """The most loss from input to an output at ``mhz``: the worst port, or ``port`` (1 to
        ``ways``, in the order the outputs are listed)."""
        groups = [bands for n, bands in self.outputs for _ in range(n)]
        if port is not None:
            if not 1 <= port <= self.ways:
                raise ComponentError(f"{self.name} has ports 1 to {self.ways}.")
            groups = [groups[port - 1]]
        return max(_band(b, mhz, max, "insertion loss", self.name) for b in groups)

    def return_loss_db(self, mhz: float) -> float:
        return _band(self.return_loss, mhz, min, "return loss", self.name)

    def isolation_db(self, mhz: float) -> float:
        """The least isolation between output ports at ``mhz``."""
        return _band(self.isolation, mhz, min, "isolation", self.name)


def _bands(found) -> tuple[Band, ...]:
    return tuple((float(lo), float(hi), float(db)) for lo, hi, db in found)


@cache
def _splitters() -> dict[str, Splitter]:
    out = {}
    for row in rows("copper_components", "splitter"):
        r = dict(row)
        outputs = tuple((o["ports"], _bands(o["insertion_loss"])) for o in r.pop("outputs"))
        if sum(n for n, _ in outputs) != r["ways"]:
            raise ComponentError(f"{r['slug']}: outputs must add up to {r['ways']} ports.")
        out[r["slug"]] = Splitter(
            outputs=outputs,
            return_loss=_bands(r.pop("return_loss")),
            isolation=_bands(r.pop("isolation")),
            **r,
        )
    return out


def splitters() -> tuple[Splitter, ...]:
    """Every splitter, fewest ways first."""
    return tuple(_splitters().values())


def splitter(name: str | int) -> Splitter:
    """A splitter by its ways (``4``) or slug (``"4-way"``, ``"3-way-balanced"``)."""
    text = str(name).strip().lower()
    if re.fullmatch(r"\d+", text):
        text += "-way"
    found = _splitters().get(text)
    if found is None:
        raise ComponentError(f"“{name}” is not a splitter (use {', '.join(_splitters())}).")
    return found
