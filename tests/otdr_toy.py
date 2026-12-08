"""A made-up trace format, "toy", for testing the reader's engine before the real table exists.

The toy format is invented here and resembles no real file byte for byte: it only has the same
kinds of structure a trace file has (a directory of blocks, optional block names, text, scaled
numbers, a record group, a sample array, a CRC). ``TOY_TABLE`` describes it to the reader, and
``build()`` writes it with plain ``struct`` calls, independently of the reader, so each checks
the other.
"""

import binascii
import struct
from dataclasses import dataclass, field

TOY_TABLE = """
schema = 1
byte_order = "little"

[layout]
directory_block = "Dir"
name_prefix_versions = [2]

[[format_version]]
version = 1
offset = 0
type = "u16"
min = 100
max = 199
source = "toy format, tests/otdr_toy.py"

[[format_version]]
version = 2
offset = 4
type = "u16"
min = 200
max = 299
source = "toy format, tests/otdr_toy.py"

[[block]]
name = "Dir"
required = true
source = "toy"

[[block]]
name = "Info"
required = true
source = "toy"

[[block]]
name = "Evt"
source = "toy"

[[block]]
name = "Data"
source = "toy"

[[block]]
name = "Sum"
source = "toy"

[[group]]
block = "Dir"
name = "entries"
count = "count"
maps_to = "directory"
source = "toy"

[[group]]
block = "Evt"
name = "events"
count = "count"
maps_to = "events"
source = "toy"

# Dir
[[field]]
block = "Dir"
name = "version"
offset = 0
type = "u16"
status = "confirmed"
source = "toy"

[[field]]
block = "Dir"
name = "size"
type = "u32"
maps_to = "directory.size"
status = "confirmed"
source = "toy"

[[field]]
block = "Dir"
name = "count"
type = "u16"
status = "confirmed"
source = "toy"

[[field]]
block = "Dir"
group = "entries"
name = "name"
type = "str"
maps_to = "directory.block_name"
status = "confirmed"
source = "toy"

[[field]]
block = "Dir"
group = "entries"
name = "version"
type = "u16"
maps_to = "directory.block_version"
status = "confirmed"
source = "toy"

[[field]]
block = "Dir"
group = "entries"
name = "size"
type = "u32"
maps_to = "directory.block_size"
status = "confirmed"
source = "toy"

# Info
[[field]]
block = "Info"
name = "maker"
type = "str"
maps_to = "instrument.maker"
status = "confirmed"
source = "toy"

[[field]]
block = "Info"
name = "model"
type = "str:8"
maps_to = "instrument.model"
status = "confirmed"
source = "toy"

[[field]]
block = "Info"
name = "serial"
type = "str"
maps_to = "instrument.serial"
status = "provisional"
source = "toy"

[[field]]
block = "Info"
name = "software"
versions = [2]
type = "str"
maps_to = "instrument.software"
status = "provisional"
source = "toy"

[[field]]
block = "Info"
name = "wavelength"
type = "u16"
scale = 0.1
unit = "nm"
maps_to = "wavelength_nm"
status = "confirmed"
source = "toy"

[[field]]
block = "Info"
name = "pulse"
type = "u16"
unit = "ns"
maps_to = "pulse_width_ns"
status = "confirmed"
source = "toy"

[[field]]
block = "Info"
name = "index"
type = "u32"
scale = 0.00001
maps_to = "group_index"
status = "confirmed"
source = "toy"

[[field]]
block = "Info"
name = "spacing"
type = "u32"
unit = "ps"
maps_to = "sample_spacing_m"
status = "provisional"
source = "toy"

# Evt
[[field]]
block = "Evt"
name = "count"
type = "u16"
status = "confirmed"
source = "toy"

[[field]]
block = "Evt"
group = "events"
name = "time"
type = "u32"
unit = "ps"
maps_to = "event.position_m"
status = "confirmed"
source = "toy"

[[field]]
block = "Evt"
group = "events"
name = "loss"
type = "i16"
scale = 0.001
unit = "dB"
maps_to = "event.loss_db"
status = "confirmed"
source = "toy"

[[field]]
block = "Evt"
group = "events"
name = "reflectance"
type = "i32"
scale = 0.001
unit = "dB"
maps_to = "event.reflectance_db"
status = "confirmed"
source = "toy"

[[field]]
block = "Evt"
group = "events"
name = "slope"
type = "i16"
scale = 0.001
unit = "dB/km"
maps_to = "event.slope_db_per_km"
status = "confirmed"
source = "toy"

[[field]]
block = "Evt"
group = "events"
name = "code"
type = "str:4"
maps_to = "event.code"
status = "confirmed"
source = "toy"

[[field]]
block = "Evt"
name = "total_loss"
type = "i32"
scale = 0.001
unit = "dB"
maps_to = "total_loss_db"
status = "confirmed"
source = "toy"

[[field]]
block = "Evt"
name = "orl"
type = "u16"
scale = 0.001
unit = "dB"
maps_to = "orl_db"
status = "confirmed"
source = "toy"

# Data
[[field]]
block = "Data"
name = "count"
type = "u32"
status = "confirmed"
source = "toy"

[[field]]
block = "Data"
name = "scale"
type = "u16"
scale = 0.001
unit = "dB"
maps_to = "sample_scale_db"
status = "confirmed"
source = "toy"

[[field]]
block = "Data"
name = "samples"
type = "u16[]"
count = "count"
maps_to = "samples"
status = "confirmed"
source = "toy"

# Sum
[[field]]
block = "Sum"
name = "crc"
type = "u16"
status = "confirmed"
source = "toy"

[[event_kind]]
pattern = "S"
kind = "splice"
source = "toy"

[[event_kind]]
pattern = "R"
kind = "connector"
source = "toy"

[[event_kind]]
pattern = "E"
kind = "end"
source = "toy"

[[quirk]]
name = "acme-loss-x10"
maker = "Acme"
model = "X*"
field = "Evt.loss"
scale = 0.0001  # replaces the field's 0.001: this maker writes ten times too much
source = "toy"

[checksum]
algorithm = "crc-16"
poly = 0x1021
init = 0xFFFF
refin = false
refout = false
xorout = 0
block = "Sum"
field = "crc"
source = "toy; CRC-16/CCITT-FALSE, as binascii.crc_hqx computes it"
"""

C_M_PER_S = 299_792_458.0


@dataclass
class ToyEvent:
    position_m: float
    loss_db: float
    reflectance_db: float
    slope_db_per_km: float
    code: str


@dataclass
class Toy:
    """What ``build()`` writes; the defaults make a small, valid version 2 file."""

    version: int = 2
    maker: str = "Example Co"
    model: str = "OT-1"
    serial: str = "SN0001"
    software: str = "1.2.3"
    wavelength_nm: float = 1310.0
    pulse_width_ns: int = 30
    group_index: float = 1.4682
    sample_spacing_ps: int = 10_000
    events: list[ToyEvent] = field(
        default_factory=lambda: [
            ToyEvent(2.0, 0.04, -60.0, 0.33, "S001"),
            ToyEvent(502.0, 0.31, -45.5, 0.34, "R002"),
            ToyEvent(1000.0, 0.0, -14.7, 0.0, "E003"),
        ]
    )
    total_loss_db: float = 0.72
    orl_db: float = 38.125
    sample_scale_db: float = 0.001
    samples: list[int] = field(default_factory=lambda: [(i * 37) % 65536 for i in range(500)])
    extra_blocks: list[tuple[str, bytes]] = field(default_factory=list)
    bad_crc: bool = False
    with_checksum: bool = True

    def time_ps(self, position_m: float) -> int:
        """The round-trip time of flight to ``position_m``, as the toy file stores it."""
        return round(position_m * 2 * self.group_index / C_M_PER_S * 1e12)


def _cstr(text: str) -> bytes:
    return text.encode("utf-8") + b"\0"


def build(toy: Toy | None = None) -> bytes:
    """The bytes of a toy file."""
    t = toy or Toy()
    named = t.version == 2

    def block(name: str, body: bytes) -> bytes:
        return (_cstr(name) if named else b"") + body

    info = (
        _cstr(t.maker)
        + t.model.encode().ljust(8, b" ")
        + _cstr(t.serial)
        + (_cstr(t.software) if named else b"")
        + struct.pack(
            "<HHII",
            round(t.wavelength_nm * 10),
            t.pulse_width_ns,
            round(t.group_index * 100_000),
            t.sample_spacing_ps,
        )  # fmt: skip
    )
    evt = struct.pack("<H", len(t.events))
    for e in t.events:
        evt += struct.pack(
            "<Ihih",
            t.time_ps(e.position_m),
            round(e.loss_db * 1000),
            round(e.reflectance_db * 1000),
            round(e.slope_db_per_km * 1000),
        )
        evt += e.code.encode().ljust(4, b"\0")[:4]
    evt += struct.pack("<iH", round(t.total_loss_db * 1000), round(t.orl_db * 1000))
    data = struct.pack("<IH", len(t.samples), round(t.sample_scale_db * 1000))
    data += struct.pack(f"<{len(t.samples)}H", *t.samples)

    bodies = [("Info", block("Info", info)), ("Evt", block("Evt", evt)),
              ("Data", block("Data", data))]  # fmt: skip
    bodies += [(n, block(n, b)) for n, b in t.extra_blocks]
    sum_size = len(block("Sum", b"\0\0"))
    if t.with_checksum:
        bodies.append(("Sum", None))  # placeholder, filled after the CRC

    version_code = 100 if t.version == 1 else 200
    entries = b"".join(
        _cstr(n) + struct.pack("<HI", version_code, len(b) if b is not None else sum_size)
        for n, b in bodies
    )
    # The directory's size includes itself: name, version, size, count and the entries.
    head = (_cstr("Dir") if named else b"") + struct.pack("<H", version_code)
    size = len(head) + 4 + 2 + len(entries)
    directory = head + struct.pack("<IH", size, len(bodies)) + entries

    out = directory + b"".join(b for _, b in bodies if b is not None)
    if t.with_checksum:
        out += _cstr("Sum") if named else b""
        crc = binascii.crc_hqx(out, 0xFFFF)
        if t.bad_crc:
            crc ^= 0x0101
        out += struct.pack("<H", crc)
    return out
