"""Acceptance testing for installed optical channels, worked out from the design.

* **Tier 1 loss limits** (``loss_limit``): the most a light source and power meter may read
  across a channel at each wavelength. That is the channel's own designed loss plus the
  connections to the test cords that the reference method leaves in the reading. A one-cord
  reference zeroes the meter through a single launch cord, so the reading includes the
  connections at both ends of the link. Two cords leave one end connection in, and three cords
  leave neither.
* **Expected OTDR events** (``otdr_events``): where along the fiber each connection, splice
  and splitter sits, the loss each should show, and its reflectance limit when a return loss
  grade is given. A splice's true loss is the average of the two directions' readings
  (``bidirectional_loss_db``), because a mismatch in backscatter makes one direction read high
  and the other low.
* **End-face inspection** (``inspect``): defects and scratches against the IEC 61300-3-35
  zone limits in ``data/inspection.toml``.
* ``acceptance()`` gathers all of these for one channel.

>>> from ictdesigntools.cabling.channels import Bulk, Channel, Equipment, Part
>>> from ictdesigntools.cabling.assemblies import End
>>> ch = Channel((Equipment("ODF A", "lc"), Bulk("Pigtail", "smf-os2", 2, a=End("lc")),
...               Part("fusion-splice-40"), Bulk("Feeder", "smf-os2", 500),
...               Part("fusion-splice-40"), Bulk("Pigtail", "smf-os2", 2, b=End("lc")),
...               Equipment("ODF B", "lc")))
>>> lim = loss_limit(ch, 1310)
>>> round(lim.channel_db, 3), lim.end_connections, round(lim.limit_db, 3)
(1.104, 2, 2.604)
>>> [(round(e.position_m), e.kind) for e in otdr_events(ch, 1310)]
[(2, 'splice'), (502, 'splice')]
>>> inspect("sm-pc-35", defects=[("A", 2.5)], scratches=[("A", 3.5), ("A", 3.2)]).passes
False
"""

from dataclasses import dataclass
from functools import cache
from typing import Literal

from ..cabling import channels as chn
from ..data import rows
from ..errors import ICTDesignError
from . import components

# How many end connections to the test cords each reference method leaves in the reading.
REFERENCE_METHODS = {"one-cord": 2, "two-cord": 1, "three-cord": 0}


EventKind = Literal["connection", "splice", "splitter"]


class AcceptanceError(ICTDesignError):
    """An unknown method, criteria table or zone."""


# --- Tier 1 loss -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LossLimit:
    wavelength_nm: int
    method: str
    channel_db: float  # the channel's designed loss, without its end connections
    end_connections: int
    end_connection_db: float
    limit_db: float

    @property
    def line(self) -> str:
        return (f"{self.wavelength_nm} nm, {self.method} reference: ≤ {self.limit_db:.2f} dB "
                f"({self.channel_db:.2f} dB channel + {self.end_connections} × "
                f"{self.end_connection_db:g} dB end connections)")  # fmt: skip


def loss_limit(ch: chn.Channel, wavelength_nm: int, method: str = "one-cord",
               grade: str = "") -> LossLimit:  # fmt: skip
    """The Tier 1 loss limit for ``ch`` at ``wavelength_nm``, with the test cords referenced by
    ``method`` (``one-cord``, ``two-cord`` or ``three-cord``) and mated pairs at the ANSI/TIA-568.3
    maximum or an attenuation ``grade``."""
    if method not in REFERENCE_METHODS:
        raise AcceptanceError(f"“{method}” is not a reference method (use "
                           f"{', '.join(REFERENCE_METHODS)}).")  # fmt: skip
    n = REFERENCE_METHODS[method]
    each = components.grade(grade).max_db if grade else components.TIA_568_3_MAX_CONNECTION_DB
    link = ch.total_loss(wavelength_nm, grade)
    return LossLimit(wavelength_nm, method, link, n, each, link + n * each)


# --- OTDR --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Event:
    position_m: float  # along the fiber from the channel's A end
    item: int  # index of the part in the channel
    kind: EventKind
    name: str
    loss_db: float  # the most this event should lose
    reflectance_db: float | None = None  # the most it may reflect (None: no grade given)


def otdr_events(ch: chn.Channel, wavelength_nm: int, grade: str = "",
                rl_grade: str = "") -> list[Event]:  # fmt: skip
    """The events an OTDR trace of ``ch`` should show, A end to B end: each part's position,
    the loss it may add, and, given a return loss ``rl_grade``, the reflectance it may show at
    its connections. Parts at one place (a cassette's rear and front) are one event."""
    conn_db = components.grade(grade).max_db if grade else components.TIA_568_3_MAX_CONNECTION_DB
    reflect = components.return_loss_grade(rl_grade).reflectance_db if rl_grade else None
    out = []
    pos = 0.0
    for i, it in enumerate(ch.items):
        if isinstance(it, chn.Part):
            j = it.join
            splice_db = components.TIA_568_3_MAX_SPLICE_DB
            loss = j.connections * conn_db + j.splices * splice_db + j.loss_db
            if loss or j.connections:
                kind: EventKind = ("splitter" if j.kind == "splitter"
                                   else "connection" if j.connections else "splice")  # fmt: skip
                out.append(Event(pos, i, kind, j.name, loss,
                                 reflect if j.connections else None))  # fmt: skip
        else:
            pos += chn._length_m(it)
    return out


def bidirectional_loss_db(a_to_b_db: float, b_to_a_db: float) -> float:
    """An event's true loss from the readings in each direction: their mean. One direction
    can read a gain when the fiber after the event backscatters more than the fiber before."""
    return (a_to_b_db + b_to_a_db) / 2


# --- end-face inspection -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Band:
    max: int | None  # None: no limit
    lt_um: float | None = None
    from_um: float | None = None
    to_um: float | None = None
    gt_um: float | None = None

    def holds(self, size_um: float) -> bool:
        if self.lt_um is not None:
            return size_um < self.lt_um
        if self.gt_um is not None:
            return size_um > self.gt_um
        if self.from_um is not None:
            return self.from_um <= size_um <= self.to_um
        return True

    @property
    def label(self) -> str:
        if self.lt_um is not None:
            return f"< {self.lt_um:g} µm"
        if self.gt_um is not None:
            return f"> {self.gt_um:g} µm"
        if self.from_um is not None:
            return f"{self.from_um:g} to {self.to_um:g} µm"
        return "any size"


@dataclass(frozen=True, slots=True)
class Zone:
    zone: str
    name: str
    inner_um: float
    outer_um: float
    defects: tuple[Band, ...]
    scratches: tuple[Band, ...]


@dataclass(frozen=True, slots=True)
class Criteria:
    slug: str
    name: str
    zones: tuple[Zone, ...]
    source: str

    def zone(self, name: str) -> Zone:
        for z in self.zones:
            if name.upper() == z.zone or name.lower() == z.name:
                return z
        raise AcceptanceError(f"{self.name} has no zone “{name}”.")


@dataclass(frozen=True, slots=True)
class Inspection:
    criteria: Criteria
    failures: tuple[str, ...]

    @property
    def passes(self) -> bool:
        return not self.failures


def _bands(raw) -> tuple[Band, ...]:
    return tuple(Band(b.get("max"), b.get("lt_um"), b.get("from_um"), b.get("to_um"),
                      b.get("gt_um")) for b in raw)  # fmt: skip


@cache
def _criteria() -> dict[str, Criteria]:
    out = {}
    for r in rows("inspection", "criteria"):
        zones = tuple(
            Zone(
                z["zone"],
                z["name"],
                z["inner_um"],
                z["outer_um"],
                _bands(z["defects"]),
                _bands(z["scratches"]),
            )
            for z in r["zones"]
        )
        out[r["slug"]] = Criteria(r["slug"], r["name"], zones, r["source"])  # fmt: skip
    return out


def criteria(slug: str = "") -> Criteria | tuple[Criteria, ...]:
    """One inspection criteria table by slug, or every table."""
    if not slug:
        return tuple(_criteria().values())
    found = _criteria().get(slug)
    if found is None:
        raise AcceptanceError(
            f"“{slug}” is not an inspection table (use {', '.join(_criteria())})."
        )
    return found


def inspect(slug: str, defects=(), scratches=()) -> Inspection:
    """An end face against criteria table ``slug``. ``defects`` and ``scratches`` are
    (zone, size in µm) pairs, as an inspection probe reports them."""
    c = criteria(slug)
    failures = []
    for what, found, attr in (("defects", defects, "defects"),
                              ("scratches", scratches, "scratches")):  # fmt: skip
        counts: dict[tuple[str, int], int] = {}
        for zone, size in found:
            z = c.zone(zone)
            bands = getattr(z, attr)
            k = next(n for n, b in enumerate(bands) if b.holds(size))
            counts[(z.zone, k)] = counts.get((z.zone, k), 0) + 1
        for (zone, k), n in sorted(counts.items()):
            band = getattr(c.zone(zone), attr)[k]
            if band.max is not None and n > band.max:
                failures.append(f"zone {zone}: {n} {what} {band.label} (at most {band.max})")
    return Inspection(c, tuple(failures))


# --- acceptance --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Acceptance:
    channel: chn.Channel
    limits: tuple[LossLimit, ...]
    events: tuple[Event, ...]
    inspection: Criteria

    def lines(self) -> list[str]:
        """The acceptance criteria as lines for a test plan or a drawing note."""
        out = [f"Acceptance: {self.channel.name or 'channel'}"]
        out += [f"  Loss (Tier 1): {lim.line}" for lim in self.limits]
        for e in self.events:
            r = "" if e.reflectance_db is None else f", reflectance ≤ {e.reflectance_db:g} dB"
            out.append(f"  OTDR: {e.kind} at {e.position_m:g} m ({e.name}): "
                       f"≤ {e.loss_db:.2f} dB{r}")  # fmt: skip
        out.append(f"  End faces: {self.inspection.name} ({self.inspection.source})")
        return out


def acceptance(ch: chn.Channel, wavelengths=(1310, 1550), method: str = "one-cord",
               grade: str = "", rl_grade: str = "",
               inspection: str = "") -> Acceptance:  # fmt: skip
    """Everything a channel must meet when it is tested: a loss limit per wavelength, the
    OTDR events at the first wavelength, and the end-face criteria (``inspection``, by default
    multimode or single-mode PC at 35 dB as the channel's fiber suggests)."""
    wavelengths = tuple(wavelengths)
    if not wavelengths:
        raise AcceptanceError("Give at least one wavelength.")
    if not inspection:
        mm = any(getattr(it, "type", "").startswith("mmf") for it in ch.items)
        inspection = "mm-pc-apc" if mm else "sm-pc-35"
    return Acceptance(
        ch,
        tuple(loss_limit(ch, w, method, grade) for w in wavelengths),
        tuple(otdr_events(ch, wavelengths[0], grade, rl_grade)),
        criteria(inspection),
    )
