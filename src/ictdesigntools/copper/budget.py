"""RF level budgets for coaxial distribution (CATV and DOCSIS), in the style of
``optical.budget``: a chain of parts from a source to an outlet, each taking its loss at each
frequency, and the level left at the end checked against what the device accepts.

A chain is a sequence of ``Run`` (a length of one ``copper.media`` coax), ``Split`` (a
``copper.components`` splitter, at one of its ports), ``Loss`` (anything else, given in dB:
connectors, a ground block, a wall plate) and ``Gain`` (an amplifier). Coax loses more at high
frequency, so the levels at the bottom and top of the band differ: that difference is the
*tilt*.

>>> chain = [Run("rg6-ccs", 30), Split(2), Run("rg6-ccs", 15), Split(4), Run("rg6-ccs", 20),
...          Loss("wall plate and connectors", 1.0)]
>>> d = downstream(10.0, chain, mhz=(54, 1000))
>>> [(s.mhz, s.level_dbmv) for s in d.levels]
[(54, -4.78), (1000, -16.67)]
>>> d.tilt_db, d.passes
(11.89, False)
>>> d.failures
('At 1000 MHz the outlet gets -16.67 dBmV; DOCSIS 3.0 cable modem accepts -15 to 15 dBmV.',)

Raising the source level, or an amplifier, brings it inside the window:

>>> downstream(13.0, chain, mhz=(54, 1000)).passes
True

Upstream, the modem must send enough to reach the network at the level it expects there,
through the same chain backwards:

>>> u = upstream(15.0, chain, mhz=40)
>>> u.transmit_dbmv, u.passes
(29.39, True)
"""

from dataclasses import dataclass

from ..errors import ICTDesignError
from .components import ComponentError, splitter
from .interfaces import Interface, InterfaceError, interface
from .media import CableError, Coax, cable


class BudgetError(ICTDesignError):
    """A part or level the budget cannot work out."""


@dataclass(frozen=True, slots=True)
class Run:
    """``length_m`` of one coaxial cable."""

    coax: str
    length_m: float

    def __post_init__(self):
        if self.length_m < 0:
            raise BudgetError("A length cannot be negative.")
        try:
            found = cable(self.coax)
        except CableError as e:
            raise BudgetError(str(e)) from None
        if not isinstance(found, Coax):
            raise BudgetError(f"{found.name} is not coaxial cable.")

    @property
    def label(self) -> str:
        return f"{self.length_m:g} m of {cable(self.coax).name}"

    def loss_db(self, mhz: float) -> float:
        try:
            return cable(self.coax).insertion_loss_db(mhz, self.length_m)
        except CableError as e:
            raise BudgetError(str(e)) from None


@dataclass(frozen=True, slots=True)
class Split:
    """A splitter, at ``port`` (its worst port when None)."""

    splitter: str | int
    port: int | None = None

    def __post_init__(self):
        try:
            splitter(self.splitter)
        except ComponentError as e:
            raise BudgetError(str(e)) from None

    @property
    def label(self) -> str:
        at = "" if self.port is None else f", port {self.port}"
        return f"{splitter(self.splitter).name}{at}"

    def loss_db(self, mhz: float) -> float:
        try:
            return splitter(self.splitter).insertion_loss_db(mhz, self.port)
        except ComponentError as e:
            raise BudgetError(str(e)) from None


@dataclass(frozen=True, slots=True)
class Loss:
    """A fixed loss at every frequency."""

    label: str
    db: float

    def __post_init__(self):
        if self.db < 0:
            raise BudgetError("A loss cannot be negative; use Gain.")

    def loss_db(self, mhz: float) -> float:
        return self.db


@dataclass(frozen=True, slots=True)
class Gain:
    """An amplifier's gain at every frequency."""

    label: str
    db: float

    def loss_db(self, mhz: float) -> float:
        return -self.db


@dataclass(frozen=True, slots=True)
class Level:
    """The level after the whole chain at one frequency, and each part's loss there."""

    mhz: float
    source_dbmv: float
    steps: tuple[tuple[str, float], ...]  # (label, loss_db)

    @property
    def loss_db(self) -> float:
        return round(sum(db for _, db in self.steps), 2)

    @property
    def level_dbmv(self) -> float:
        return round(self.source_dbmv - self.loss_db, 2)


def chain_loss(chain, mhz: float, source_dbmv: float = 0.0) -> Level:
    """Each part's loss at ``mhz``, and the level ``source_dbmv`` leaves after them all."""
    return Level(mhz, source_dbmv,
                 tuple((p.label, round(p.loss_db(mhz), 2)) for p in chain))  # fmt: skip


def _docsis(name: str | Interface) -> Interface:
    try:
        i = name if isinstance(name, Interface) else interface(name)
    except InterfaceError as e:
        raise BudgetError(str(e)) from None
    if i.family != "docsis":
        raise BudgetError(f"{i.name} has no RF levels; use a DOCSIS interface.")
    return i


@dataclass(frozen=True, slots=True)
class Downstream:
    """The levels at the outlet across the band, against a device's receive window."""

    interface: Interface
    levels: tuple[Level, ...]

    @property
    def tilt_db(self) -> float:
        """How much lower the top of the band arrives than the bottom."""
        lo, hi = self.levels[0], self.levels[-1]
        return round(lo.level_dbmv - hi.level_dbmv, 2)

    @property
    def failures(self) -> tuple[str, ...]:
        lo, hi = self.interface.rx_dbmv
        return tuple(
            f"At {v.mhz:g} MHz the outlet gets {v.level_dbmv:g} dBmV; {self.interface.name} "
            f"accepts {lo:g} to {hi:g} dBmV."
            for v in self.levels if not lo <= v.level_dbmv <= hi
        )  # fmt: skip

    @property
    def passes(self) -> bool:
        return not self.failures


def downstream(source_dbmv: float, chain, mhz=(54, 1000), device: str = "docsis-3.0",
               source_tilt_db: float = 0.0) -> Downstream:  # fmt: skip
    """The level at the outlet at each frequency in ``mhz`` (by default the band's ends, as far
    as the drop cables' data sheets go: 54 and 1000 MHz), from
    ``source_dbmv`` at the lowest frequency. ``source_tilt_db`` is how much higher the source
    is at the highest frequency than at the lowest (amplifiers are often set to tilt up to make
    up the cable's slope), applied in proportion across the band."""
    i = _docsis(device)
    freqs = sorted(mhz)
    if not freqs:
        raise BudgetError("Give at least one frequency.")
    lo, hi = freqs[0], freqs[-1]

    def source(f):
        return source_dbmv + (0 if hi == lo else source_tilt_db * (f - lo) / (hi - lo))

    return Downstream(i, tuple(chain_loss(chain, f, source(f)) for f in freqs))


@dataclass(frozen=True, slots=True)
class Upstream:
    """What the modem must transmit to arrive at the network at ``target_dbmv``."""

    interface: Interface
    target_dbmv: float
    level: Level

    @property
    def transmit_dbmv(self) -> float:
        return round(self.target_dbmv + self.level.loss_db, 2)

    @property
    def headroom_db(self) -> float:
        return round(self.interface.tx_max_dbmv - self.transmit_dbmv, 2)

    @property
    def failures(self) -> tuple[str, ...]:
        if self.headroom_db >= 0:
            return ()
        need = f"The modem must send {self.transmit_dbmv:g} dBmV at {self.level.mhz:g} MHz"
        limit = f"{self.interface.name} sends at most {self.interface.tx_max_dbmv:g} dBmV"
        return (f"{need}; {limit}.",)

    @property
    def passes(self) -> bool:
        return not self.failures


def upstream(target_dbmv: float, chain, mhz: float = 40, device: str = "docsis-3.0") -> Upstream:
    """What the modem must transmit at ``mhz`` for its signal to reach the head of ``chain`` at
    ``target_dbmv``: the target plus the chain's loss there (gains are taken as passive
    upstream only if the amplifier passes the return band; give them as ``Loss`` otherwise)."""
    i = _docsis(device)
    lo, hi = i.upstream_mhz
    if not lo <= mhz <= hi:
        raise BudgetError(f"{i.name}'s upstream is {lo:g} to {hi:g} MHz.")
    return Upstream(i, target_dbmv, chain_loss(chain, mhz))
