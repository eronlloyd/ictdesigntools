"""The writer: the decoder run backward over the same field table.

``write()`` turns a ``Trace`` back into the bytes of a trace file. A block whose values are
unchanged since it was read is written as the bytes it was read from, so a file read and
written again is byte-identical, padding and all. A changed block, or one built from scratch by
``synthetic()``, is encoded field by field from the table: scales are undone, counts are set
from the records and arrays they count, and the directory and the checksum are worked out
again from the blocks that follow.
"""

import struct
import sys
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ._decode import _ARRAY_CODES, _block, _skip_name, _Span, _struct, crc16
from ._layout import Field, Layout
from ._model import OtdrError, Trace, Value


@dataclass(frozen=True, slots=True)
class Part:
    """One block to write: its values and records, or its bytes as they are."""

    name: str
    revision: float | None
    values: Mapping[str, Value] | None = None
    records: Sequence[Mapping[str, Value]] = ()
    raw: bytes | None = None  # written as is when given


def write_trace(trace: Trace, layout: Layout) -> bytes:
    version = trace.format_version
    if trace.samples is None and any(_has_samples(layout, b.name, version) for b in trace.raw):
        raise OtdrError("this trace was read with samples=False, so it can't be written: "
                        "read it again with samples=True")  # fmt: skip
    if not trace.raw or trace.raw[0].name != layout.directory_block:
        raise OtdrError(f"a trace to write needs its blocks, starting with "
                        f"{layout.directory_block}")  # fmt: skip
    directory, *blocks = trace.raw
    parts = []
    for b in blocks:
        decoded = b.known and layout.blocks[b.name][2]
        values = trace.fields.get(b.name)
        records = trace.records.get(b.name, ())
        if not decoded or values is None or _unchanged(b.data, b.name, values, records,
                                                         layout, version):  # fmt: skip
            parts.append(Part(b.name, b.version, raw=b.data))
        else:
            parts.append(Part(b.name, b.version, values, records))
    dir_values = trace.fields.get(directory.name, {})
    dir_records = trace.records.get(directory.name, ())
    keep = all(p.raw is not None for p in parts) and _unchanged(
        directory.data, directory.name, dir_values, dir_records, layout, version
    )
    return assemble(layout, version, parts, dir_values, dir_records,
                    directory_raw=directory.data if keep else None)  # fmt: skip


def _has_samples(layout: Layout, block: str, version: int) -> bool:
    return any(f.maps_to == "samples" for f in layout.fields
               if f.block == block and version in f.versions)  # fmt: skip


def _unchanged(raw: bytes, name: str, values: Mapping, records: Sequence, layout: Layout,
               version: int) -> bool:  # fmt: skip
    """Whether ``raw`` decodes to these values and records."""
    try:
        span = _Span(raw, 0, len(raw), name, layout.byte_order)
        start = _skip_name(span, layout, version)
        got, got_records = _block(span, start, layout, version, True, {})
    except OtdrError:
        return False
    return dict(got) == dict(values) and [dict(r) for r in got_records] == [
        dict(r) for r in records
    ]


# --- the file ----------------------------------------------------------------------------------


def assemble(layout: Layout, version: int, parts: list[Part], dir_values: Mapping,
             dir_records: Sequence = (), directory_raw: bytes | None = None) -> bytes:  # fmt: skip
    """The file's bytes: the directory, then each part, then the checksum filled in."""
    checksum = layout.checksum
    bodies = [p.raw if p.raw is not None else encode_block(layout, version, p.name, p.values,
                                                           p.records) for p in parts]  # fmt: skip
    if directory_raw is not None:
        head = directory_raw
    else:
        head = _directory(layout, version, parts, bodies, dir_values, dir_records)
    out = bytearray(head)
    for p, body in zip(parts, bodies, strict=True):
        if checksum and p.name == checksum.block and (p.raw is None or directory_raw is None):
            body = _with_checksum(layout, version, p, bytes(out))
        out += body
    return bytes(out)


def _directory(layout: Layout, version: int, parts: list[Part], bodies: list[bytes],
               values: Mapping, records: Sequence) -> bytes:  # fmt: skip
    name = layout.directory_block
    group = next((g for g in layout.groups_for(name, version) if g.maps_to == "directory"), None)
    if group is None:
        raise OtdrError(f"the field table gives {name} no directory group")
    fields = layout.fields_for(name, version, group.name)
    roles = {f.maps_to: f.name for f in fields if f.maps_to}
    old = {str(r.get(roles.get("directory.block_name", ""))): r for r in records}
    entries = []
    for p, body in zip(parts, bodies, strict=True):
        entry = dict(old.get(p.name, {}))
        entry[roles["directory.block_name"]] = p.name
        entry[roles["directory.block_size"]] = len(body)
        if "directory.block_version" in roles:
            entry[roles["directory.block_version"]] = p.revision or 0
        entries.append(entry)
    size_field = next((f.name for f in layout.fields_for(name, version)
                       if f.maps_to == "directory.size"), None)  # fmt: skip
    top = dict(values)
    if size_field:
        top[size_field] = 0
    first = encode_block(layout, version, name, top, entries)
    if size_field:
        top[size_field] = len(first)
    return encode_block(layout, version, name, top, entries)


def _with_checksum(layout: Layout, version: int, part: Part, before: bytes) -> bytes:
    c = layout.checksum
    assert c is not None
    values = dict(part.values or {})
    values[c.field] = 0
    body = encode_block(layout, version, part.name, values, part.records)
    # The checksum covers the file up to its own field.
    prefix = _offset_of(layout, version, part.name, values, c.field)
    values[c.field] = crc16(before + body[:prefix], c.poly, c.init, c.refin, c.refout, c.xorout)
    return encode_block(layout, version, part.name, values, part.records)


def _offset_of(layout: Layout, version: int, block: str, values: Mapping, name: str) -> int:
    """Where field ``name`` starts in the encoded block."""
    head = _name_prefix(layout, version, block)
    fields = layout.fields_for(block, version)
    upto = []
    for f in fields:
        if f.name == name:
            break
        upto.append(f)
    target = next(f for f in fields if f.name == name)
    if target.offset is not None:
        return len(head) + target.offset
    return len(head) + len(_scope(layout, version, block, tuple(upto), values, (), None))


# --- blocks and fields -------------------------------------------------------------------------


def encode_block(layout: Layout, version: int, block: str, values: Mapping | None,
                 records: Sequence = ()) -> bytes:  # fmt: skip
    """One block's bytes from its values and the records of its group."""
    head = _name_prefix(layout, version, block)
    fields = layout.fields_for(block, version)
    group = next((g for g in layout.groups_for(block, version) if g.maps_to), None)
    return head + _scope(layout, version, block, fields, values or {}, records, group)


def _name_prefix(layout: Layout, version: int, block: str) -> bytes:
    if version not in layout.name_prefix_versions:
        return b""
    first = next(iter(layout.fields_for(block, version)), None)
    if first is not None and first.role == "directory.marker":
        return b""  # the table writes the name as the block's first field
    return block.encode("latin-1") + b"\0"


def _scope(layout: Layout, version: int, block: str, fields: tuple[Field, ...], values: Mapping,
           records: Sequence, group) -> bytes:  # fmt: skip
    groups = {g.count: g for g in layout.groups_for(block, version)}
    counted = {f.count: f for f in fields if f.count}
    buf = bytearray()
    cursor = 0
    for f in fields:
        if f.role == "directory.marker":
            value: Value = block
        elif f.name in groups and groups[f.name] is group:
            value = len(records) - group.count_adjust
        elif f.name in counted:
            value = len(values.get(counted[f.name].name) or ())
        else:
            value = values.get(f.name)
        pos = f.offset if f.offset is not None else cursor
        data = _value(layout, f, value)
        if pos > len(buf):
            buf += bytes(pos - len(buf))
        buf[pos : pos + len(data)] = data
        cursor = pos + len(data)
        g = groups.get(f.name)
        if g is not None and g is group:
            rec_fields = layout.fields_for(block, version, g.name)
            for rec in records:
                body = _scope(layout, version, block, rec_fields, rec, (), None)
                if not body:
                    raise OtdrError(f"a {g.name} record of {block} takes no bytes", block=block)
                buf[cursor:cursor] = body
                cursor += len(body)
    return bytes(buf)


def _unscale(value: float, scale: float | None) -> float:
    if scale is None:
        return value
    inverse = 1 / scale
    if abs(inverse - round(inverse)) < 1e-9 * abs(inverse):
        return value * round(inverse)
    return value / scale


def _value(layout: Layout, f: Field, value: Value) -> bytes:
    order = layout.byte_order
    try:
        if f.fmt is not None:
            return _scalar(order, f.fmt, f.scale, 0 if value is None else value)
        if f.type == "str":
            text = "" if value is None else str(value)
            if "\0" in text:
                raise OtdrError(f"{f.key}: text can't hold a NUL", block=f.block)
            return text.encode("utf-8") + b"\0"
        if f.type.startswith("str:"):
            raw = ("" if value is None else str(value)).encode("utf-8")
            return _fixed(f, raw, b" ")
        if f.type.startswith("bytes:"):
            return _fixed(f, bytes(value or b""), b"\0")
        code = _ARRAY_CODES[f.type.split("[")[0]]
        items = list(value or ())
        if f.size is not None:  # a fixed-length array
            n = f.size // array(code).itemsize
            items = (items + [0] * n)[:n] if len(items) <= n else None
            if items is None:
                raise OtdrError(f"{f.key} holds {n} values", block=f.block)
        if isinstance(value, array) and f.scale is None and f.maps_to == "samples":
            out = array(code, value)
            if (order == "<") != (sys.byteorder == "little") and out.itemsize > 1:
                out.byteswap()
            return out.tobytes()
        raw = [round(_unscale(v, f.scale)) for v in items]
        return struct.pack(f"{order}{len(raw)}{code}", *raw)
    except (struct.error, OverflowError, TypeError, ValueError) as exc:
        if isinstance(exc, OtdrError):
            raise
        raise OtdrError(f"{f.key}: can't write {value!r} as {f.type} ({exc})",
                        block=f.block) from None  # fmt: skip


def _scalar(order: str, fmt: str, scale: float | None, value: Value) -> bytes:
    raw = _unscale(float(value), scale)  # type: ignore[arg-type]
    if fmt not in "fd":
        raw = round(raw)
    return _struct(order, fmt).pack(raw)


def _fixed(f: Field, raw: bytes, pad: bytes) -> bytes:
    assert f.size is not None
    if len(raw) > f.size:
        raise OtdrError(f"{f.key} holds {f.size} bytes, not {len(raw)}", block=f.block)
    return raw + pad * (f.size - len(raw))
