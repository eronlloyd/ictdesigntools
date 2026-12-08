"""optical.otdr on damaged input, and against the instrument's own readings.

Damaged input must end in ``OtdrError`` and nothing else: every truncation point and 10,000
random byte mutations per run (``OTDR_FUZZ`` sets how many, for a longer nightly run). The
decoder is called directly here, without ``read()``'s last-resort wrapper, so a stray
``struct.error`` or ``IndexError`` fails the test instead of being hidden.

The VeEX baseline traces and their Fiberizer sidecars go in ``tests/data/otdr/veex/``; their
test runs once they are there and the library's table is merged.
"""

import contextlib
import json
import os
import random
import struct
import tempfile
import time
from pathlib import Path

import pytest

from ictdesigntools.optical import otdr
from ictdesigntools.optical.otdr import _decode

from .otdr_toy import TOY_TABLE, Toy, build

LAYOUT = otdr.Layout.from_toml(TOY_TABLE, name="toy")
FUZZ_CASES = int(os.environ.get("OTDR_FUZZ", "10000"))
FIXTURES = Path(__file__).parent / "data" / "otdr"
SEEDS = [build(Toy(version=1)), build(Toy(version=2)),
         build(Toy(extra_blocks=[("Vend", bytes(range(40)))]))]  # fmt: skip


def decode(data: bytes, **kwargs) -> otdr.Trace:
    options = {"samples": True, "strict": False, "quirks": True} | kwargs
    return _decode.decode(data, LAYOUT, **options)


def only_otdr_error(data: bytes, **kwargs) -> None:
    start = time.perf_counter()
    with contextlib.suppress(otdr.OtdrError):
        decode(data, **kwargs)
    assert time.perf_counter() - start < 2.0, "took longer than 2 s"


@pytest.mark.parametrize("seed", range(len(SEEDS)))
def test_every_truncation_point_raises_otdr_error(seed):
    data = SEEDS[seed]
    for n in range(len(data)):
        with pytest.raises(otdr.OtdrError) as err:
            decode(data[:n])
        if n:
            assert err.value.offset is not None or err.value.block is not None, n


@pytest.mark.parametrize("strict", [False, True])
def test_random_byte_mutations_raise_only_otdr_error(strict):
    rng = random.Random(153 + strict)
    for i in range(FUZZ_CASES // 2):
        data = bytearray(rng.choice(SEEDS))
        for _ in range(rng.randint(1, 8)):
            kind = rng.random()
            at = rng.randrange(len(data))
            if kind < 0.6:
                data[at] = rng.randrange(256)
            elif kind < 0.8:
                del data[at : at + rng.randint(1, 16)]
            else:
                data[at:at] = rng.randbytes(rng.randint(1, 16))
        try:
            only_otdr_error(bytes(data), strict=strict)
        except AssertionError:
            raise
        except Exception as exc:
            out = os.environ.get("OTDR_FUZZ_OUT", tempfile.gettempdir())
            path = Path(out) / f"otdr-fuzz-{strict}-{i}.bin"
            path.write_bytes(bytes(data))
            message = f"case {i}: {type(exc).__name__}: {exc} (saved to {path})"
            raise AssertionError(message) from exc


def test_large_counts_fail_fast_instead_of_allocating():
    data = bytearray(build())
    # The Data block's sample count, set to the largest u32: must fail on bounds, not memory.
    at = data.rindex(b"Data\0") + 5
    data[at : at + 4] = struct.pack("<I", 0xFFFFFFFF)
    with pytest.raises(otdr.OtdrError, match=r"Data\.samples") as err:
        decode(bytes(data))
    assert err.value.block == "Data"
    # The event count likewise.
    data = bytearray(build())
    at = data.rindex(b"Evt\0") + 4
    data[at : at + 2] = struct.pack("<H", 0xFFFF)
    with pytest.raises(otdr.OtdrError, match="records") as err:
        decode(bytes(data))
    assert err.value.block == "Evt"


def test_unknown_versions_and_other_formats_are_named():
    with pytest.raises(otdr.OtdrError, match="empty"):
        decode(b"")
    with pytest.raises(otdr.OtdrError, match=r"\.msor") as err:
        decode(b"Dir\0" + struct.pack("<H", 400) + bytes(40))
    assert "400" in str(err.value)


def test_a_block_that_does_not_begin_with_its_name():
    data = bytearray(build())
    at = data.rindex(b"Info\0")
    data[at : at + 4] = b"Inf0"
    data = bytes(data)
    with pytest.raises(otdr.OtdrError, match="begin with its name"):
        decode(data)


def test_damaged_directory_sizes_are_recovered_by_name_or_refused_when_strict():
    data = bytearray(build())
    # The Info entry's size, grown by 10: the blocks no longer fit the file.
    entry = data.index(b"Info\0") + 5 + 2
    (size,) = struct.unpack_from("<I", data, entry)
    struct.pack_into("<I", data, entry, size + 10)
    t = decode(bytes(data))
    assert any("by their names" in w for w in t.warnings)
    assert t.wavelength_nm == 1310.0
    with pytest.raises(otdr.OtdrError, match="add up"):
        decode(bytes(data), strict=True)


def test_version_1_has_no_names_to_recover_by():
    data = bytearray(build(Toy(version=1)))
    struct.pack_into("<I", data, 2, len(data) + 100)  # the directory's own size
    with pytest.raises(otdr.OtdrError, match="own size"):
        decode(bytes(data))


def test_trailing_bytes_are_warned():
    t = decode(build() + b"\0\0\0")
    assert any("3 bytes follow" in w for w in t.warnings)


def test_a_missing_required_block():
    t = Toy()
    data = build(t)
    # Rename Info in the directory and in the block: the table requires Info.
    data = data.replace(b"Info\0", b"Note\0")
    with pytest.raises(otdr.OtdrError, match="Info is required"):
        decode(data)


def test_files_over_16_mib_are_refused(tmp_path):
    with pytest.raises(otdr.OtdrError, match="16 MiB"):
        decode(bytes(otdr.MAX_FILE_BYTES + 1))
    path = tmp_path / "big.sor"
    with path.open("wb") as f:
        f.truncate(otdr.MAX_FILE_BYTES + 1)
    with pytest.raises(otdr.OtdrError, match="16 MiB"):
        otdr.read(path, layout=LAYOUT)


def test_the_last_resort_wrapper_turns_a_bug_into_otdr_error(monkeypatch):
    def broken(*args, **kwargs):
        raise IndexError("a bug")

    monkeypatch.setattr(_decode, "decode", broken)
    with pytest.raises(otdr.OtdrError, match="please report"):
        otdr.read(build(), layout=LAYOUT)


@pytest.mark.parametrize(
    ("params", "check"),
    [
        ((0x1021, 0xFFFF, False, False, 0x0000), 0x29B1),  # CRC-16/CCITT-FALSE
        ((0x1021, 0x0000, True, True, 0x0000), 0x2189),  # CRC-16/KERMIT
        ((0x1021, 0x0000, False, False, 0x0000), 0x31C3),  # CRC-16/XMODEM
        ((0x8005, 0x0000, True, True, 0x0000), 0xBB3D),  # CRC-16/ARC
        ((0x1021, 0xFFFF, True, True, 0xFFFF), 0x906E),  # CRC-16/X-25
        ((0x8005, 0x0000, False, False, 0x0000), 0xFEE8),  # CRC-16/UMTS
        ((0x8005, 0x0000, False, True, 0x0000), 0x177F),  # UMTS reflected on the way out
        ((0x8005, 0x0000, True, False, 0x0000), 0xBCDD),  # ARC, not reflected on the way out
    ],
)
def test_crc16_matches_the_catalog_check_values(params, check):
    assert _decode.crc16(b"123456789", *params) == check


def test_big_endian_tables_are_read():
    # The same toy format, written big-endian, read with byte_order = "big".
    layout = otdr.Layout.from_toml(TOY_TABLE.replace('"little"', '"big"'))
    body = struct.pack(">IH", 2, 1) + struct.pack(">2H", 1, 513)
    data_block = b"Data\0" + body
    info = (b"Info\0" + b"M\0" + b"X".ljust(8) + b"S\0" + b"V\0"
            + struct.pack(">HHII", 13100, 30, 146820, 10000))  # fmt: skip
    entries = b"".join(n + struct.pack(">HI", 200, len(b))
                       for n, b in ((b"Info\0", info), (b"Data\0", data_block)))  # fmt: skip
    head = b"Dir\0" + struct.pack(">H", 200)
    size = len(head) + 6 + len(entries)
    data = head + struct.pack(">IH", size, 2) + entries + info + data_block
    t = _decode.decode(data, layout, samples=True, strict=True, quirks=True)
    assert t.wavelength_nm == 1310.0
    assert t.samples.tolist() == [1, 513]


# --- the VeEX baseline: each file against its Fiberizer sidecar --------------------------------

VEEX = sorted((FIXTURES / "veex").glob("*.sor")) if (FIXTURES / "veex").is_dir() else []


@pytest.mark.skipif(not VEEX, reason="the VeEX baseline traces are not in tests/data/otdr yet")
@pytest.mark.parametrize("path", VEEX, ids=lambda p: p.name)
def test_veex_trace_matches_its_fiberizer_sidecar(path):
    """Each value equals what Fiberizer shows, at the precision it shows it.

    The sidecar, ``<name>.json`` beside the trace, holds what Fiberizer displays: ``settings``
    (any of the Trace's attributes, such as wavelength_nm) and ``events`` (position_m, loss_db,
    reflectance_db, slope_db_per_km), each with the number of decimals shown, as
    ``{"value": 0.04, "decimals": 3}``.
    """
    sidecar = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    t = otdr.read(path)
    for name, shown in sidecar.get("settings", {}).items():
        _same(getattr(t, name), shown, name)
    assert len(t.events) == len(sidecar["events"])
    for event, shown in zip(t.events, sidecar["events"], strict=True):
        for name, value in shown.items():
            _same(getattr(event, name), value, f"event {event.index} {name}")


def _same(got, shown, what):
    if isinstance(shown, dict):
        assert got is not None, what
        assert round(got, shown["decimals"]) == round(shown["value"], shown["decimals"]), what
    else:
        assert got == shown, what
