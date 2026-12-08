"""The field table: what each byte of a trace file means, loaded from TOML and checked.

The reader knows no byte layout of its own. Everything it decodes, it decodes because a row of
the table says so, and every row names its source, so each value can be traced to an allowed
input. The library's table is ``data/sor.toml``; ``Layout.from_toml()`` reads any other, such
as a vendor table kept outside the library or a small one in a test.

The table's shape (``schema = 1``):

* ``byte_order``: ``"little"`` or ``"big"``.
* ``[layout]``: ``directory_block``, the block that lists the others, and
  ``name_prefix_versions``, the versions whose blocks begin with their NUL-terminated name
  (field offsets count from after it).
* ``[[format_version]]``: ``version``, and a probe (``offset`` from the start of the file,
  ``type``, ``min``, ``max``) that the value there must fall within. Tried in order.
* ``[[block]]``: ``name``, ``versions``, ``required``.
* ``[[group]]``: a repeated record in a block: ``block``, ``name``, ``versions``, ``count``
  (the field holding how many) and ``maps_to`` (``directory`` or ``events``).
* ``[[field]]``: ``block``, ``name``, ``versions``, ``offset`` (bytes from the block's start, or
  left out to follow the previous field), ``type``, ``scale``, ``unit``, ``group``, ``count``
  (for an array type, the field holding its length), ``maps_to``, ``status``, ``evidence``,
  ``quirks``.
* ``[[event_kind]]``: ``pattern`` (a regular expression matched at the start of an event's
  code) and ``kind``.
* ``[[quirk]]``: ``name``, ``maker`` and ``model`` (shell-style patterns), ``field``
  (``Block.name``), and ``scale`` or ``add``.
* ``[checksum]``: ``algorithm = "crc-16"`` with ``poly``, ``init``, ``refin``, ``refout`` and
  ``xorout``, and the ``block`` and ``field`` that hold it. It covers the file up to that field.

Every row of every array of tables carries a ``source``.
"""

import re
import struct
import tomllib
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

from ._model import OtdrError

SCHEMA = 1
STATUSES = ("unconfirmed", "provisional", "confirmed")

# Inputs the clean-room rules forbid (docs/contributing.md#clean-room). A row citing one is
# refused, so a mistake in review cannot reach a release.
FORBIDDEN_SOURCES = ("sr-4731", "pyotdr", "cljotdr", "pubotdr", "otdrs", "otdrparser")

SCALARS = {
    "u8": "B", "u16": "H", "u32": "I", "u64": "Q",
    "i8": "b", "i16": "h", "i32": "i", "i64": "q",
    "f32": "f", "f64": "d",
}  # fmt: skip
_SIZED = re.compile(r"^(str|bytes):(\d+)$")
_ARRAY = re.compile(r"^(u8|u16|u32|i16|i32)\[\]$")

# Attributes a field may fill, with their unit (a key of UNITS).
TRACE_ATTRIBUTES = {
    "wavelength_nm": "nm", "pulse_width_ns": "ns", "sample_spacing_m": "m",
    "group_index": "1", "span_m": "m", "total_loss_db": "dB", "orl_db": "dB",
    "sample_scale_db": "dB", "samples": "1",
    "instrument.maker": "text", "instrument.model": "text", "instrument.serial": "text",
    "instrument.software": "text",
}  # fmt: skip
EVENT_ATTRIBUTES = {
    "event.position_m": "m", "event.loss_db": "dB", "event.reflectance_db": "dB",
    "event.slope_db_per_km": "dB/km", "event.code": "text",
}  # fmt: skip
DIRECTORY_ATTRIBUTES = {
    "directory.size": "1", "directory.block_name": "text", "directory.block_version": "1",
    "directory.block_size": "1",
}  # fmt: skip
ATTRIBUTES = TRACE_ATTRIBUTES | EVENT_ATTRIBUTES | DIRECTORY_ATTRIBUTES

# Units a field may be given in: unit -> (dimension, factor to the dimension's base unit).
UNITS = {
    "m": ("m", 1.0), "km": ("m", 1000.0), "mm": ("m", 0.001),
    "s": ("s", 1.0), "ms": ("s", 1e-3), "us": ("s", 1e-6), "ns": ("s", 1e-9),
    "ps": ("s", 1e-12), "fs": ("s", 1e-15),
    "nm": ("nm", 1.0), "dB": ("dB", 1.0), "dB/km": ("dB/km", 1.0), "1": ("1", 1.0),
    "text": ("text", 1.0),
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Field:
    """One row of the table: a field of a block, or of a repeated record in one."""

    block: str
    name: str
    versions: tuple[int, ...]
    offset: int | None
    type: str
    scale: float | None
    unit: str
    group: str | None
    count: str | None
    maps_to: str | None
    status: str
    source: str
    quirks: tuple[str, ...]
    fmt: str | None  # the struct code for a scalar
    size: int | None  # bytes, when fixed

    @property
    def key(self) -> str:
        return f"{self.block}.{self.name}"


@dataclass(frozen=True, slots=True)
class Group:
    block: str
    name: str
    versions: tuple[int, ...]
    count: str
    maps_to: str | None


@dataclass(frozen=True, slots=True)
class Probe:
    version: int
    offset: int
    type: str
    low: float
    high: float


@dataclass(frozen=True, slots=True)
class Quirk:
    name: str
    maker: str
    model: str
    field: str
    scale: float
    add: float


@dataclass(frozen=True, slots=True)
class Checksum:
    block: str
    field: str
    poly: int
    init: int
    refin: bool
    refout: bool
    xorout: int


@dataclass(frozen=True, slots=True, eq=False)
class Layout:
    """A checked field table, ready for the reader. Build one with ``Layout.from_toml()``."""

    byte_order: str
    directory_block: str
    name_prefix_versions: tuple[int, ...]
    probes: tuple[Probe, ...]
    blocks: dict[str, tuple[tuple[int, ...], bool]]
    groups: tuple[Group, ...]
    fields: tuple[Field, ...]
    event_kinds: tuple[tuple[re.Pattern[str], str], ...]
    quirks: tuple[Quirk, ...]
    checksum: Checksum | None
    index: dict[tuple[str, int, str | None], tuple[Field, ...]]

    @classmethod
    def from_toml(cls, text: str, *, name: str = "field table") -> Layout:
        """A layout from the text of a field table; ``OtdrError`` names the row at fault."""
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise OtdrError(f"{name} is not valid TOML: {exc}") from None
        return _build(data, name)

    def fields_for(self, block: str, version: int, group: str | None = None) -> tuple[Field, ...]:
        """The fields of ``block`` (or of its record ``group``) in ``version``, in table order."""
        return self.index.get((block, version, group), ())

    def groups_for(self, block: str, version: int) -> tuple[Group, ...]:
        return tuple(g for g in self.groups if g.block == block and version in g.versions)


@cache
def library_layout() -> Layout:
    """The library's own table, ``data/sor.toml``; ``OtdrError`` until it is merged."""
    path = resources.files("ictdesigntools.data").joinpath("sor.toml")
    if not path.is_file():
        raise OtdrError(
            "The SR-4731 field table, data/sor.toml, is not in this version of the library, so "
            "no .sor file can be decoded yet (issue #153). Pass layout= to use a table of your own."
        )
    return Layout.from_toml(path.read_text(encoding="utf-8"), name="data/sor.toml")


# --- building and checking ---------------------------------------------------------------------


def _build(data: dict[str, Any], name: str) -> Layout:
    def fail(message: str) -> OtdrError:
        return OtdrError(f"{name}: {message}")

    if data.get("schema") != SCHEMA:
        raise fail(f"schema must be {SCHEMA}, the shape this reader knows.")
    order = data.get("byte_order")
    if order not in ("little", "big"):
        raise fail('byte_order must be "little" or "big".')
    for table, rows in data.items():
        if isinstance(rows, list):
            for i, row in enumerate(rows, 1):
                _check_source(row, f"[[{table}]] row {i}", fail)
    if "checksum" in data:
        _check_source(data["checksum"], "[checksum]", fail)
    layout = data.get("layout", {})
    directory = layout.get("directory_block")
    if not isinstance(directory, str) or not directory:
        raise fail("[layout] needs directory_block, the block that lists the others.")

    probes = tuple(
        Probe(
            _int(r, "version", fail),
            _int(r, "offset", fail),
            _scalar(r, fail),
            float(r.get("min", float("-inf"))),
            float(r.get("max", float("inf"))),
        )  # fmt: skip
        for r in data.get("format_version", [])
    )
    if not probes:
        raise fail("needs at least one [[format_version]] row to tell versions apart.")
    known_versions = {p.version for p in probes}

    blocks: dict[str, tuple[tuple[int, ...], bool]] = {}
    for i, r in enumerate(data.get("block", []), 1):
        bname = _str(r, "name", fail, f"[[block]] row {i}")
        blocks[bname] = (_versions(r, known_versions, fail, f"[[block]] {bname}"),
                         bool(r.get("required", False)))  # fmt: skip
    if directory not in blocks:
        raise fail(f"directory_block {directory} has no [[block]] row.")

    groups = []
    for i, r in enumerate(data.get("group", []), 1):
        where = f"[[group]] row {i}"
        g = Group(_str(r, "block", fail, where), _str(r, "name", fail, where),
                  _versions(r, known_versions, fail, where), _str(r, "count", fail, where),
                  r.get("maps_to"))  # fmt: skip
        if g.block not in blocks:
            raise fail(f"{where}: block {g.block} has no [[block]] row.")
        if g.maps_to not in (None, "directory", "events"):
            raise fail(f"{where}: maps_to must be directory or events.")
        groups.append(g)
    group_names = {(g.block, g.name) for g in groups}

    fields = []
    for i, r in enumerate(data.get("field", []), 1):
        fields.append(_field(r, f"[[field]] row {i}", blocks, group_names, known_versions, fail))
    _check_counts(fields, groups, fail)

    kinds = []
    for i, r in enumerate(data.get("event_kind", []), 1):
        where = f"[[event_kind]] row {i}"
        try:
            pattern = re.compile(_str(r, "pattern", fail, where))
        except re.error as exc:
            raise fail(f"{where}: pattern is not a regular expression: {exc}") from None
        kinds.append((pattern, _str(r, "kind", fail, where)))

    keys = {f.key for f in fields}
    quirks = []
    for i, r in enumerate(data.get("quirk", []), 1):
        where = f"[[quirk]] row {i}"
        q = Quirk(_str(r, "name", fail, where), str(r.get("maker", "*")),
                  str(r.get("model", "*")), _str(r, "field", fail, where),
                  float(r.get("scale", 1.0)), float(r.get("add", 0.0)))  # fmt: skip
        if q.field not in keys:
            raise fail(f"{where}: field {q.field} has no [[field]] row.")
        quirks.append(q)

    checksum = None
    if "checksum" in data:
        c = data["checksum"]
        if c.get("algorithm") != "crc-16":
            raise fail('[checksum] algorithm must be "crc-16".')
        checksum = Checksum(_str(c, "block", fail, "[checksum]"),
                            _str(c, "field", fail, "[checksum]"), _int(c, "poly", fail),
                            _int(c, "init", fail), bool(c.get("refin", False)),
                            bool(c.get("refout", False)), int(c.get("xorout", 0)))  # fmt: skip
        if f"{checksum.block}.{checksum.field}" not in keys:
            raise fail(f"[checksum] field {checksum.block}.{checksum.field} has no [[field]] row.")

    index: dict[tuple[str, int, str | None], tuple[Field, ...]] = {}
    for f in fields:
        for v in f.versions:
            key = (f.block, v, f.group)
            index[key] = (*index.get(key, ()), f)
    return Layout(
        index=index,
        byte_order="<" if order == "little" else ">",
        directory_block=directory,
        name_prefix_versions=tuple(int(v) for v in layout.get("name_prefix_versions", [])),
        probes=probes,
        blocks=blocks,
        groups=tuple(groups),
        fields=tuple(fields),
        event_kinds=tuple(kinds),
        quirks=tuple(quirks),
        checksum=checksum,
    )


def _field(r: dict, where: str, blocks: dict, group_names: set, versions: set, fail) -> Field:
    block, fname = _str(r, "block", fail, where), _str(r, "name", fail, where)
    where = f"[[field]] {block}.{fname}"
    if block not in blocks:
        raise fail(f"{where}: block {block} has no [[block]] row.")
    group = r.get("group")
    if group is not None and (block, group) not in group_names:
        raise fail(f"{where}: group {group} has no [[group]] row in {block}.")
    ftype = _str(r, "type", fail, where)
    fmt, size = None, None
    if ftype in SCALARS:
        fmt = SCALARS[ftype]
        size = struct.calcsize("<" + fmt)
    elif (m := _SIZED.match(ftype)) is not None:
        size = int(m.group(2))
    elif _ARRAY.match(ftype):
        if not r.get("count"):
            raise fail(f"{where}: an array type needs count, the field holding its length.")
    elif ftype != "str":
        raise fail(f"{where}: type {ftype} is not one of {', '.join(SCALARS)}, str, str:N, "
                   "bytes:N or an array such as u16[].")  # fmt: skip
    status = r.get("status", "unconfirmed")
    if status not in STATUSES:
        raise fail(f"{where}: status must be one of {', '.join(STATUSES)}.")
    offset = r.get("offset")
    if offset is not None and (not isinstance(offset, int) or offset < 0):
        raise fail(f"{where}: offset must be a whole number of bytes, 0 or more.")
    unit = str(r.get("unit", "text" if ftype.startswith("str") else "1"))
    if unit not in UNITS:
        raise fail(f"{where}: unit {unit} is not one of {', '.join(UNITS)}.")
    maps_to = r.get("maps_to")
    if maps_to is not None:
        if maps_to not in ATTRIBUTES:
            raise fail(f"{where}: maps_to {maps_to} is not one of {', '.join(ATTRIBUTES)}.")
        _check_unit(maps_to, unit, where, fail)
    scale = r.get("scale")
    if scale is not None and not isinstance(scale, int | float):
        raise fail(f"{where}: scale must be a number.")
    return Field(block, fname, _versions(r, versions, fail, where), offset, ftype,
                 None if scale is None else float(scale), unit, group, r.get("count"), maps_to,
                 status, str(r["source"]), tuple(r.get("quirks", ())), fmt, size)  # fmt: skip


def _check_unit(maps_to: str, unit: str, where: str, fail) -> None:
    want = UNITS[ATTRIBUTES[maps_to]][0]
    have = UNITS[unit][0]
    # A length may be given as a time of flight; the reader converts it with the group index.
    if have == want or (want == "m" and have == "s"):
        return
    raise fail(f"{where}: unit {unit} can't fill {maps_to}, which is in {ATTRIBUTES[maps_to]}.")


def _check_counts(fields: list[Field], groups: list[Group], fail) -> None:
    keys = {(f.block, f.group, f.name) for f in fields}
    for f in fields:
        if f.count and (f.block, f.group, f.count) not in keys:
            raise fail(f"[[field]] {f.key}: count {f.count} is not a field before it.")
    for g in groups:
        if (g.block, None, g.count) not in keys:
            raise fail(f"[[group]] {g.block}.{g.name}: count {g.count} is not a field of "
                       f"{g.block}.")  # fmt: skip


def _check_source(row: Any, where: str, fail) -> None:
    if not isinstance(row, dict):
        return
    source = str(row.get("source", "")).strip()
    if not source:
        raise fail(f"{where} has no source.")
    text = source.lower()
    compact = re.sub(r"[\s_\-.]", "", text)
    for word in FORBIDDEN_SOURCES:
        if (word.startswith("sr") and word.replace("-", "") in compact) or re.search(
            rf"\b{re.escape(word)}\b", text
        ):
            raise fail(f"{where} cites {word}, which the clean-room rules forbid.")


def _versions(r: dict, known: set[int], fail, where: str) -> tuple[int, ...]:
    raw = r.get("versions")
    if raw is None:
        return tuple(sorted(known))
    if not isinstance(raw, list) or not all(isinstance(v, int) for v in raw):
        raise fail(f"{where}: versions must be a list of whole numbers.")
    unknown = set(raw) - known
    if unknown:
        raise fail(f"{where}: version {min(unknown)} has no [[format_version]] row.")
    return tuple(raw)


def _str(r: dict, key: str, fail, where: str) -> str:
    value = r.get(key)
    if not isinstance(value, str) or not value:
        raise fail(f"{where} needs {key}.")
    return value


def _int(r: dict, key: str, fail) -> int:
    value = r.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise fail(f"{key} must be a whole number.")
    return value


def _scalar(r: dict, fail) -> str:
    t = r.get("type")
    if t not in SCALARS:
        raise fail(f"[[format_version]] type must be one of {', '.join(SCALARS)}.")
    return t
