"""The values a reading gives: ``Trace``, ``Event``, ``Instrument``, ``Block`` and ``OtdrError``.

Every value is frozen. Samples stay as the instrument wrote them, an ``array('H')``, and become
dB and meters only when asked for, so a batch job that needs only the event table never pays
for them.
"""

import json
import math
from array import array
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

# The version of the shape to_dict() gives; it changes when a key is renamed or removed.
SCHEMA = "ictdesigntools.optical.otdr.Trace/1"

type Value = int | float | str | bytes | tuple[Value, ...] | None


class FrozenMap[V](Mapping[str, V]):
    """A read-only mapping that, unlike ``MappingProxyType``, can be pickled and so sent to a
    worker process."""

    __slots__ = ("_items",)

    def __init__(self, items: Mapping[str, V] | None = None) -> None:
        object.__setattr__(self, "_items", dict(items or {}))

    def __getitem__(self, key: str) -> V:
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __repr__(self) -> str:
        return f"FrozenMap({self._items!r})"

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("FrozenMap is read-only")

    def __reduce__(self) -> tuple:
        return (FrozenMap, (self._items,))

    __hash__ = None  # type: ignore[assignment]


class OtdrError(ValueError):
    """A trace file that can't be read: damaged, truncated, of an unknown version, or one the
    field table can't describe.

    ``block`` and ``offset`` (bytes from the start of the file) say where reading stopped, when
    that is known, and ``source`` names the file.
    """

    def __init__(self, message: str, *, block: str | None = None, offset: int | None = None,
                 source: str | None = None) -> None:  # fmt: skip
        self.message, self.block, self.offset, self.source = message, block, offset, source
        where = ", ".join(
            part
            for part in (
                f"in {source}" if source else "",
                f"block {block}" if block else "",
                f"at byte {offset}" if offset is not None else "",
            )
            if part
        )
        super().__init__(f"{message} ({where})" if where else message)

    def __reduce__(self) -> tuple:
        return (_otdr_error, (self.message, self.block, self.offset, self.source))

    def with_source(self, source: str) -> OtdrError:
        """The same error, naming the file it came from."""
        return OtdrError(self.message, block=self.block, offset=self.offset, source=source)

    def to_dict(self) -> dict[str, Any]:
        """The error as JSON-safe values, for a batch report."""
        return {"error": str(self), "block": self.block, "offset": self.offset,
                "source": self.source}  # fmt: skip


def _otdr_error(message: str, block: str | None, offset: int | None,
                source: str | None) -> OtdrError:  # fmt: skip
    return OtdrError(message, block=block, offset=offset, source=source)


@dataclass(frozen=True, slots=True)
class Block:
    """One block of the file as it was found: its bytes are kept so that nothing is lost."""

    name: str
    version: int | float | None
    offset: int  # bytes from the start of the file
    size: int
    data: bytes = field(repr=False)
    known: bool  # the field table describes it


@dataclass(frozen=True, slots=True)
class Instrument:
    """The instrument and software that made the file."""

    maker: str = ""
    model: str = ""
    serial: str = ""
    software: str = ""


@dataclass(frozen=True, slots=True)
class Event:
    """One event of the instrument's event table, as the file states it.

    Values the file does not give, or the field table does not yet describe, are None. ``fields``
    holds every decoded field of the record by its table name.
    """

    index: int
    position_m: float | None = None
    kind: str = "unknown"
    loss_db: float | None = None
    reflectance_db: float | None = None
    slope_db_per_km: float | None = None
    code: str = ""
    comment: str = ""
    kinds: tuple[str, ...] = ()  # every kind the code matches; kind is the first
    fields: FrozenMap[Value] = field(default_factory=FrozenMap, compare=False, repr=False)

    @property
    def is_reflective(self) -> bool:
        """Whether the event reflects: as its code says when the table names the code's kind,
        else whether it gives a reflectance. Files write 0 dB for a non-reflective event, and
        an instrument can code an event under its reflectance threshold non-reflective."""
        if "non-reflective" in self.kinds:
            return False
        if any(k.endswith("reflective") for k in self.kinds):
            return True
        r = self.reflectance_db
        return r is not None and r != 0 and not math.isinf(r)


@dataclass(frozen=True, slots=True, eq=False)
class Trace:
    """One OTDR trace: its settings, the instrument's events, and the samples.

    Two traces are equal when every decoded value, block and sample is equal, so the same bytes
    always read as equal traces. A ``Trace`` is not hashable, because its samples are an array.
    """

    format_version: int
    wavelength_nm: float | None = None
    pulse_width_ns: float | None = None
    sample_spacing_m: float | None = None
    group_index: float | None = None
    span_m: float | None = None
    total_loss_db: float | None = None
    orl_db: float | None = None
    sample_scale_db: float | None = None
    instrument: Instrument = Instrument()
    events: tuple[Event, ...] = ()
    samples: array | None = field(default=None, repr=False)
    fields: FrozenMap[FrozenMap[Value]] = field(default_factory=FrozenMap, repr=False)
    records: FrozenMap[tuple[FrozenMap[Value], ...]] = field(default_factory=FrozenMap, repr=False)
    unconfirmed: tuple[str, ...] = field(default=(), repr=False)
    raw: tuple[Block, ...] = field(default=(), repr=False)
    checksum_ok: bool | None = None
    warnings: tuple[str, ...] = ()

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Trace):
            return NotImplemented
        return self._key() == other._key()

    __hash__ = None  # type: ignore[assignment]

    def _key(self) -> tuple:
        events = tuple((e, tuple(e.fields.items())) for e in self.events)
        fields = tuple((b, tuple(v.items())) for b, v in self.fields.items())
        records = tuple((b, tuple(tuple(r.items()) for r in recs))
                        for b, recs in self.records.items())  # fmt: skip
        return (self.format_version, self.wavelength_nm, self.pulse_width_ns,
                self.sample_spacing_m, self.group_index, self.span_m, self.total_loss_db,
                self.orl_db, self.sample_scale_db, self.instrument, events, self.samples,
                fields, records, self.unconfirmed, self.raw, self.checksum_ok,
                self.warnings)  # fmt: skip

    @property
    def samples_db(self) -> array:
        """The samples in dB, an ``array('d')``; empty when the file was read without samples."""
        if self.samples is None or self.sample_scale_db is None:
            return array("d")
        scale = self.sample_scale_db
        return array("d", [s * scale for s in self.samples])

    @property
    def distances_m(self) -> array:
        """The distance of each sample from the start, an ``array('d')`` as long as the samples."""
        if self.samples is None or self.sample_spacing_m is None:
            return array("d")
        step = self.sample_spacing_m
        return array("d", [i * step for i in range(len(self.samples))])

    def to_dict(self, *, samples: bool = False) -> dict[str, Any]:
        """The trace as JSON-safe values, in a shape versioned by its ``schema`` key.

        Samples are left out unless ``samples=True``, when they come as the integers the file
        holds. Bytes become lowercase hex strings, and infinities become None.
        """
        out: dict[str, Any] = {
            "schema": SCHEMA,
            "format_version": self.format_version,
            "wavelength_nm": _json(self.wavelength_nm),
            "pulse_width_ns": _json(self.pulse_width_ns),
            "sample_spacing_m": _json(self.sample_spacing_m),
            "group_index": _json(self.group_index),
            "span_m": _json(self.span_m),
            "total_loss_db": _json(self.total_loss_db),
            "orl_db": _json(self.orl_db),
            "sample_scale_db": _json(self.sample_scale_db),
            "instrument": {
                "maker": self.instrument.maker,
                "model": self.instrument.model,
                "serial": self.instrument.serial,
                "software": self.instrument.software,
            },
            "events": [
                {
                    "index": e.index,
                    "position_m": _json(e.position_m),
                    "kind": e.kind,
                    "loss_db": _json(e.loss_db),
                    "reflectance_db": _json(e.reflectance_db),
                    "slope_db_per_km": _json(e.slope_db_per_km),
                    "code": e.code,
                    "comment": e.comment,
                    "kinds": list(e.kinds),
                    "fields": {k: _json(v) for k, v in e.fields.items()},
                }
                for e in self.events
            ],
            "fields": {
                b: {k: _json(v) for k, v in f.items() if not isinstance(v, array)}
                for b, f in self.fields.items()
            },
            "unconfirmed": list(self.unconfirmed),
            "blocks": [
                {
                    "name": b.name,
                    "version": b.version,
                    "offset": b.offset,
                    "size": b.size,
                    "known": b.known,
                }  # fmt: skip
                for b in self.raw
            ],
            "sample_count": None if self.samples is None else len(self.samples),
            "checksum_ok": self.checksum_ok,
            "warnings": list(self.warnings),
        }
        if samples:
            out["samples"] = None if self.samples is None else self.samples.tolist()
        return out

    def to_json(self, *, samples: bool = False, indent: int | None = None) -> str:
        """``to_dict()`` as JSON text, the same bytes for the same trace every time."""
        return json.dumps(self.to_dict(samples=samples), indent=indent, sort_keys=False,
                          ensure_ascii=False, allow_nan=False)  # fmt: skip


def _json(value: Value) -> Any:
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, tuple):
        return [_json(v) for v in value]
    return value
