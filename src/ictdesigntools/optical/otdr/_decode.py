"""The decoder: walks a ``Layout`` over the bytes of one file and builds a ``Trace``.

It holds no byte layout of its own, only the rules every table needs: blocks follow the
directory in the order it lists them, a field without an offset follows the one before it, a
group's records start right after the field that counts them. Every read is bounds-checked
against its block, every count against the bytes left, so damaged input can only end in an
``OtdrError`` that names the block and the byte, never another exception, a hang or a partial
trace.
"""

import binascii
import struct
import sys
from array import array
from fnmatch import fnmatchcase
from typing import Any

from ._layout import ATTRIBUTES, UNITS, Field, Group, Layout
from ._model import Block, Event, FrozenMap, Instrument, OtdrError, Trace, Value

MAX_FILE_BYTES = 16 * 1024 * 1024
SPEED_OF_LIGHT_M_PER_S = 299_792_458.0
_ARRAY_CODES = {"u8": "B", "u16": "H", "u32": "I", "i16": "h", "i32": "i"}
_STRUCTS: dict[str, struct.Struct] = {}


def _struct(order: str, fmt: str) -> struct.Struct:
    key = order + fmt
    found = _STRUCTS.get(key)
    if found is None:
        found = _STRUCTS[key] = struct.Struct(key)
    return found


class _Span:
    """A block's bytes, with every read checked against its end."""

    __slots__ = ("block", "data", "end", "order", "start")

    def __init__(self, data: bytes, start: int, end: int, block: str, order: str) -> None:
        self.data, self.start, self.end, self.block, self.order = data, start, end, block, order

    def fail(self, message: str, offset: int) -> OtdrError:
        return OtdrError(message, block=self.block, offset=offset)

    def need(self, pos: int, size: int, what: str) -> None:
        if pos < self.start or pos + size > self.end:
            raise self.fail(f"{what} needs {size} bytes but the block ends at byte {self.end}",
                            pos)  # fmt: skip

    def text(self, pos: int, what: str) -> tuple[str, int]:
        """A NUL-terminated string at ``pos`` and the position after its NUL."""
        nul = self.data.find(b"\0", pos, self.end)
        if pos > self.end or nul < 0:
            raise self.fail(f"{what}: text runs past the end of the block", pos)
        return _text(self.data[pos:nul]), nul + 1


def _text(raw: bytes) -> str:
    """Text that never fails to decode: UTF-8 if it is, else Latin-1; NULs and spaces trimmed."""
    raw = raw.rstrip(b"\0 ")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


# --- the file ----------------------------------------------------------------------------------


def decode(data: bytes, layout: Layout, *, samples: bool, strict: bool,
           quirks: bool) -> Trace:  # fmt: skip
    if len(data) > MAX_FILE_BYTES:
        raise OtdrError(f"the file is {len(data)} bytes; the reader takes up to "
                        f"{MAX_FILE_BYTES} (16 MiB)")  # fmt: skip
    warnings: list[str] = []
    version = _version(data, layout)
    directory, directory_values, entries = _directory(data, layout, version)
    placed = _place(data, layout, version, directory, entries, strict, warnings)

    blocks: list[Block] = [directory]
    values: dict[str, dict[str, Value]] = {layout.directory_block: directory_values}
    records: dict[str, list[dict[str, Value]]] = {}
    positions: dict[str, int] = {}
    for name, block_version, offset, size in placed:
        body = data[offset : offset + size]
        known = name in layout.blocks and version in layout.blocks[name][0]
        blocks.append(Block(name, block_version, offset, size, bytes(body), known))
        if not known:
            warnings.append(f"block {name} ({size} bytes) is not in the field table; kept as bytes")
            continue
        span = _Span(data, offset, offset + size, name, layout.byte_order)
        start = _skip_name(span, layout, version)
        values[name], records[name] = _block(span, start, layout, version, samples, positions)

    found = {b.name for b in blocks}
    for name, (versions, required) in layout.blocks.items():
        if required and version in versions and name not in found:
            raise OtdrError(f"block {name} is required but the directory does not list it")

    checksum_ok = _checksum(data, layout, values, positions, strict, warnings)
    if quirks:
        _quirks(layout, version, values, records, warnings)
    return _trace(layout, version, values, records, blocks, checksum_ok, warnings)


def _version(data: bytes, layout: Layout) -> int:
    seen = []
    for p in layout.probes:
        st = _struct(layout.byte_order, _FMT[p.type])
        if p.offset + st.size > len(data):
            continue
        (value,) = st.unpack_from(data, p.offset)
        seen.append(value)
        if p.low <= value <= p.high:
            return p.version
    if not data:
        raise OtdrError("the file is empty", offset=0)
    found = f"; found {', '.join(str(v) for v in dict.fromkeys(seen))}" if seen else ""
    raise OtdrError(f"not a trace file of a version the field table knows{found}. Multi-trace "
                    "and other formats (.msor, .trc, .iolm) are not read: export each "
                    "wavelength as a single-trace .sor", offset=0)  # fmt: skip


_FMT = {"u8": "B", "u16": "H", "u32": "I", "u64": "Q", "i8": "b", "i16": "h", "i32": "i",
        "i64": "q", "f32": "f", "f64": "d"}  # fmt: skip


def _skip_name(span: _Span, layout: Layout, version: int) -> int:
    if version not in layout.name_prefix_versions:
        return span.start
    want = span.block.encode("latin-1") + b"\0"
    span.need(span.start, len(want), f"the name of block {span.block}")
    if span.data[span.start : span.start + len(want)] != want:
        raise span.fail(f"block {span.block} does not begin with its name", span.start)
    return span.start + len(want)


def _directory(data: bytes, layout: Layout, version: int) -> tuple[Block, dict, list[dict]]:
    name = layout.directory_block
    whole = _Span(data, 0, len(data), name, layout.byte_order)
    start = _skip_name(whole, layout, version)
    positions: dict[str, int] = {}
    top, entries = _block(whole, start, layout, version, False, positions)
    size = _attr_value(layout, name, version, top, "directory.size")
    if not isinstance(size, int) or not start <= size <= len(data):
        raise OtdrError(f"the directory gives its own size as {size}, which does not fit the "
                        f"file of {len(data)} bytes", block=name, offset=0)  # fmt: skip
    return Block(name, None, 0, size, bytes(data[:size]), True), top, entries


def _place(data: bytes, layout: Layout, version: int, directory: Block, entries: list[dict],
           strict: bool, warnings: list[str]) -> list[tuple]:  # fmt: skip
    """Each listed block's name, version, offset and size, checked against the file."""
    keys = {f.maps_to: f.name for f in layout.fields_for(directory.name, version, _dir_group(
        layout, version))}  # fmt: skip
    listed = []
    for i, entry in enumerate(entries):
        name = entry.get(keys.get("directory.block_name", ""))
        size = entry.get(keys.get("directory.block_size", ""))
        bver = entry.get(keys.get("directory.block_version", ""))
        if not isinstance(name, str) or not isinstance(size, int) or size < 0:
            raise OtdrError(f"directory entry {i + 1} has no usable name and size",
                            block=directory.name)  # fmt: skip
        if name == directory.name:
            continue
        listed.append((name, bver if isinstance(bver, int) else None, size))

    placed, offset = [], directory.size
    for name, bver, size in listed:
        placed.append((name, bver, offset, size))
        offset += size
    if offset == len(data):
        return placed
    if offset < len(data):
        warnings.append(f"{len(data) - offset} bytes follow the last block; ignored")
        return placed
    message = (f"the directory's block sizes add up to {offset} bytes but the file has "
               f"{len(data)}")  # fmt: skip
    if strict or version not in layout.name_prefix_versions:
        raise OtdrError(message + ": the file is truncated or its directory is damaged",
                        block=directory.name, offset=len(data))  # fmt: skip
    return _place_by_name(data, listed, directory.size, message, warnings)


def _place_by_name(data: bytes, listed: list, start: int, message: str,
                   warnings: list[str]) -> list:  # fmt: skip
    """Find each block by its name when the sizes the directory gives are wrong."""
    found, cursor = [], start
    for name, bver, _ in listed:
        at = data.find(name.encode("latin-1") + b"\0", cursor)
        if at < 0:
            raise OtdrError(f"{message}, and block {name} is not found by its name",
                            block=name, offset=cursor)  # fmt: skip
        found.append((name, bver, at))
        cursor = at + 1
    placed = []
    for i, (name, bver, at) in enumerate(found):
        end = found[i + 1][2] if i + 1 < len(found) else len(data)
        placed.append((name, bver, at, end - at))
    warnings.append(f"{message}; found the blocks by their names instead")
    return placed


def _dir_group(layout: Layout, version: int) -> str | None:
    for g in layout.groups_for(layout.directory_block, version):
        if g.maps_to == "directory":
            return g.name
    return None


# --- blocks and fields -------------------------------------------------------------------------


def _block(span: _Span, start: int, layout: Layout, version: int, samples: bool,
           positions: dict[str, int]) -> tuple[dict, list]:  # fmt: skip
    """The block's own fields, and the records of its groups (the directory's, or the events)."""
    groups = {g.count: g for g in layout.groups_for(span.block, version)}
    out: dict[str, Value] = {}
    records: list[dict[str, Value]] = []
    cursor = start
    for f in layout.fields_for(span.block, version):
        pos = start + f.offset if f.offset is not None else cursor
        positions[f.key] = pos
        value, cursor = _field(span, f, pos, out, samples)
        out[f.name] = value
        group = groups.get(f.name)
        if group is not None:
            count = value
            if not isinstance(count, int) or count < 0:
                raise span.fail(f"{f.key} should count records but holds {count}", pos)
            got, cursor = _records(span, group, count, cursor, layout, version, samples)
            if group.maps_to is not None:
                records = got
    return out, records


def _records(span: _Span, group: Group, count: int, cursor: int, layout: Layout,
             version: int, samples: bool) -> tuple[list[dict], int]:  # fmt: skip
    fields = layout.fields_for(span.block, version, group.name)
    if count > span.end - cursor:
        raise span.fail(f"{span.block}.{group.count} says {count} records but only "
                        f"{span.end - cursor} bytes are left", cursor)  # fmt: skip
    out = []
    for _ in range(count):
        record: dict[str, Value] = {}
        start = pos = cursor
        for f in fields:
            at = start + f.offset if f.offset is not None else pos
            record[f.name], end = _field(span, f, at, record, samples)
            pos = end
            cursor = max(cursor, end)
        if cursor <= start:
            raise span.fail(f"a {group.name} record of {span.block} takes no bytes", start)
        out.append(record)
    return out, cursor


def _field(span: _Span, f: Field, pos: int, scope: dict[str, Value],
           samples: bool) -> tuple[Value, int]:  # fmt: skip
    """The field's value, scaled as the table says, and the position after it."""
    if f.fmt is not None:
        st = _struct(span.order, f.fmt)
        span.need(pos, st.size, f.key)
        (raw,) = st.unpack_from(span.data, pos)
        return _scaled(raw, f), pos + st.size
    if f.type == "str":
        return span.text(pos, f.key)
    if f.size is not None:  # str:N or bytes:N
        span.need(pos, f.size, f.key)
        raw = bytes(span.data[pos : pos + f.size])
        return (_text(raw) if f.type.startswith("str") else raw), pos + f.size
    # An array, as long as the count field before it says.
    count = scope.get(f.count or "")
    if not isinstance(count, int) or count < 0:
        raise span.fail(f"{f.key} needs a count from {f.count} but it holds {count}", pos)
    code = _ARRAY_CODES[f.type[:-2]]
    size = count * array(code).itemsize
    span.need(pos, size, f.key)
    if not samples and f.maps_to == "samples":
        return None, pos + size
    values = array(code)
    values.frombytes(span.data[pos : pos + size])
    if (span.order == "<") != (sys.byteorder == "little") and values.itemsize > 1:
        values.byteswap()
    return values, pos + size  # type: ignore[return-value]


def _scaled(raw: int | float, f: Field) -> int | float:
    """``raw`` times the field's scale. A scale of 0.1, 0.001 and the like divides by 10, 1000,
    so the result is the float nearest the decimal value (0.001 × 1310 gives 1.31, not
    1.3100000000000001)."""
    if f.scale is None:
        return raw
    inverse = 1 / f.scale
    if abs(inverse - round(inverse)) < 1e-9 * inverse:
        return raw / round(inverse)
    return raw * f.scale


def _attr_value(layout: Layout, block: str, version: int, values: dict, attr: str) -> Any:
    for f in layout.fields_for(block, version):
        if f.maps_to == attr:
            return values.get(f.name)
    return None


# --- checksum and quirks -----------------------------------------------------------------------


def crc16(data: bytes, poly: int, init: int, refin: bool, refout: bool, xorout: int) -> int:
    """A CRC-16 with the given parameters (the Rocksoft model)."""
    if poly == 0x1021 and not refin and not refout:
        return binascii.crc_hqx(data, init) ^ xorout  # the same CRC, computed in C
    table = _crc_table(poly, refin)
    crc = init
    if refin:
        crc = _reflect(crc)
        for byte in data:
            crc = (crc >> 8) ^ table[(crc ^ byte) & 0xFF]
        if not refout:
            crc = _reflect(crc)
    else:
        for byte in data:
            crc = ((crc << 8) & 0xFFFF) ^ table[((crc >> 8) ^ byte) & 0xFF]
        if refout:
            crc = _reflect(crc)
    return crc ^ xorout


_TABLES: dict[tuple[int, bool], tuple[int, ...]] = {}


def _reflect(value: int, bits: int = 16) -> int:
    return int(f"{value:0{bits}b}"[::-1], 2)


def _crc_table(poly: int, refin: bool) -> tuple[int, ...]:
    key = (poly, refin)
    if key not in _TABLES:
        table = []
        for n in range(256):
            if refin:
                crc, rpoly = n, _reflect(poly)
                for _ in range(8):
                    crc = (crc >> 1) ^ rpoly if crc & 1 else crc >> 1
            else:
                crc = n << 8
                for _ in range(8):
                    crc = ((crc << 1) ^ poly) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
            table.append(crc)
        _TABLES[key] = tuple(table)
    return _TABLES[key]


def _checksum(data: bytes, layout: Layout, values: dict, positions: dict, strict: bool,
              warnings: list[str]) -> bool | None:  # fmt: skip
    c = layout.checksum
    if c is None or c.block not in values:
        return None
    stored = values[c.block].get(c.field)
    end = positions.get(f"{c.block}.{c.field}")
    if not isinstance(stored, int) or end is None:
        return None
    computed = crc16(data[:end], c.poly, c.init, c.refin, c.refout, c.xorout)
    if computed == stored:
        return True
    message = f"checksum {stored:#06x} does not match the file's {computed:#06x}"
    if strict:
        raise OtdrError(message, block=c.block, offset=end)
    warnings.append(message)
    return False


def _quirks(layout: Layout, version: int, values: dict, records: dict,
            warnings: list[str]) -> None:  # fmt: skip
    maker = _mapped(layout, version, values, "instrument.maker") or ""
    model = _mapped(layout, version, values, "instrument.model") or ""
    for q in layout.quirks:
        if not (fnmatchcase(str(maker).casefold(), q.maker.casefold())
                and fnmatchcase(str(model).casefold(), q.model.casefold())):  # fmt: skip
            continue
        block, name = q.field.split(".", 1)
        targets = [values.get(block, {})] + records.get(block, [])
        changed = False
        for scope in targets:
            if isinstance(scope.get(name), int | float):
                scope[name] = scope[name] * q.scale + q.add
                changed = True
        if changed:
            warnings.append(f"quirk {q.name} applied to {q.field} for {maker} {model}".rstrip())


def _mapped(layout: Layout, version: int, values: dict, attr: str) -> Value:
    for f in layout.fields:
        found = f.maps_to == attr and version in f.versions and f.group is None
        if found and f.name in values.get(f.block, {}):
            return values[f.block][f.name]
    return None


# --- the trace ---------------------------------------------------------------------------------


def _convert(value: Value, f: Field, attr: str, group_index: float | None,
             warnings: list[str]) -> Value:  # fmt: skip
    target = ATTRIBUTES[attr]
    if target in ("text", "1") or not isinstance(value, int | float):
        return value
    dimension, factor = UNITS[f.unit]
    want, target_factor = UNITS[target]
    if f.unit != target:
        value = value * factor
    if dimension == "s" and want == "m":
        if not group_index:
            warnings.append(f"{f.key} is a time of flight but the file gives no group index; "
                            f"{attr} left out")  # fmt: skip
            return None
        return value * SPEED_OF_LIGHT_M_PER_S / group_index / 2
    return float(value if f.unit == target else value / target_factor)


def _trace(layout: Layout, version: int, values: dict, records: dict, blocks: list[Block],
           checksum_ok: bool | None, warnings: list[str]) -> Trace:  # fmt: skip
    attrs: dict[str, Value] = {}
    unconfirmed = []
    mapped = [f for f in layout.fields if version in f.versions and f.block in values]
    for f in mapped:
        if f.status != "confirmed":
            unconfirmed.append(f.key)
    gi_field = next((f for f in mapped if f.maps_to == "group_index" and f.group is None), None)
    group_index = values[gi_field.block].get(gi_field.name) if gi_field else None
    if not isinstance(group_index, int | float) or group_index <= 0:
        group_index = None
    for f in mapped:
        if f.maps_to and f.group is None and not f.maps_to.startswith(("event.", "directory.")):
            raw = values[f.block].get(f.name)
            attrs[f.maps_to] = _convert(raw, f, f.maps_to, group_index, warnings)

    events = []
    for f_block, recs in records.items():
        event_fields = [f for f in layout.fields_for(f_block, version, _events_group(
            layout, f_block, version)) if f.maps_to and f.maps_to.startswith("event.")]  # fmt: skip
        if not event_fields:
            continue
        for i, rec in enumerate(recs, 1):
            kw: dict[str, Any] = {}
            for f in event_fields:
                kw[f.maps_to.removeprefix("event.")] = _convert(rec.get(f.name), f, f.maps_to,
                                                                group_index, warnings)  # fmt: skip
            code = str(kw.pop("code", "") or "")
            events.append(Event(index=i, code=code, kind=_kind(layout, code),
                                fields=FrozenMap(dict(rec)), **kw))  # fmt: skip

    samples = attrs.pop("samples", None)
    instrument = Instrument(*(str(attrs.pop(f"instrument.{k}", "") or "")
                              for k in ("maker", "model", "serial", "software")))  # fmt: skip
    floats = {k: (float(v) if isinstance(v, int | float) else None) for k, v in attrs.items()}
    return Trace(
        format_version=version,
        instrument=instrument,
        events=tuple(events),
        samples=samples if isinstance(samples, array) else None,
        fields=FrozenMap({b: FrozenMap(v) for b, v in values.items()}),
        unconfirmed=tuple(dict.fromkeys(unconfirmed)),
        raw=tuple(blocks),
        checksum_ok=checksum_ok,
        warnings=tuple(warnings),
        **floats,
    )


def _events_group(layout: Layout, block: str, version: int) -> str | None:
    for g in layout.groups_for(block, version):
        if g.maps_to == "events":
            return g.name
    return None


def _kind(layout: Layout, code: str) -> str:
    for pattern, kind in layout.event_kinds:
        if pattern.match(code):
            return kind
    return "unknown"
