"""optical.otdr: the public API, the values it gives, the field table's checks and batch reading.

The library's SR-4731 table (data/sor.toml) comes from the researcher's pull request, so these
tests drive the reader with the made-up toy format in tests/otdr_toy.py.
"""

import io
import json
import math
from array import array
from dataclasses import FrozenInstanceError

import pytest

from ictdesigntools.optical import otdr
from ictdesigntools.optical.otdr import _layout

from .otdr_toy import TOY_TABLE, Toy, ToyEvent, build

LAYOUT = otdr.Layout.from_toml(TOY_TABLE, name="toy")


def read(data, **kwargs):
    return otdr.read(data, layout=LAYOUT, **kwargs)


# --- reading -----------------------------------------------------------------------------------


@pytest.mark.parametrize("version", [1, 2])
def test_reads_settings_instrument_and_events(version):
    t = read(build(Toy(version=version)))
    assert t.format_version == version
    assert t.wavelength_nm == 1310.0
    assert t.pulse_width_ns == 30.0
    assert t.group_index == 1.4682
    assert t.total_loss_db == 0.72
    assert t.orl_db == 38.125
    assert t.instrument.maker == "Example Co"
    assert t.instrument.model == "OT-1"  # fixed width, trailing spaces trimmed
    assert t.instrument.software == ("1.2.3" if version == 2 else "")
    assert [e.kind for e in t.events] == ["splice", "connector", "end"]
    assert [e.index for e in t.events] == [1, 2, 3]
    assert [e.loss_db for e in t.events] == [0.04, 0.31, 0.0]
    assert [e.reflectance_db for e in t.events] == [-60.0, -45.5, -14.7]
    assert t.events[1].slope_db_per_km == 0.34
    assert t.events[1].code == "R002"
    assert t.events[1].fields["loss"] == 0.31
    assert t.checksum_ok is True
    assert t.warnings == ()


def test_times_of_flight_become_meters_with_the_group_index():
    toy = Toy()
    t = read(build(toy))
    # The toy stores whole picoseconds, so positions are good to about 0.1 mm.
    for got, want in zip(t.events, toy.events, strict=True):
        assert got.position_m == pytest.approx(want.position_m, abs=1e-4)
    # One-way times, as data/sor.toml's time-to-distance formula has it.
    assert t.sample_spacing_m == pytest.approx(10e-9 * 299_792_458.0 / 1.4682)
    assert t.span_m == pytest.approx(500 * t.sample_spacing_m)  # samples × spacing


def test_samples_stay_raw_and_become_db_and_meters_on_demand():
    toy = Toy()
    t = read(build(toy))
    assert isinstance(t.samples, array) and t.samples.typecode == "H"
    assert t.samples.tolist() == toy.samples
    assert len(t.samples_db) == len(t.distances_m) == len(toy.samples)
    assert t.samples_db[2] == pytest.approx(toy.samples[2] * 0.001)
    assert t.distances_m[0] == 0.0
    assert t.distances_m[3] == pytest.approx(3 * t.sample_spacing_m)


def test_samples_false_reads_only_settings_and_events():
    t = read(build(), samples=False)
    assert t.samples is None
    assert len(t.samples_db) == 0 and len(t.distances_m) == 0
    assert len(t.events) == 3


def test_reads_a_path_bytes_bytearray_memoryview_and_a_file(tmp_path):
    data = build()
    path = tmp_path / "trace.sor"
    path.write_bytes(data)
    want = read(data)
    assert read(path) == want
    assert read(str(path)) == want
    assert read(bytearray(data)) == want
    assert read(memoryview(data)) == want
    with path.open("rb") as f:
        assert read(f) == want
    assert read(io.BytesIO(data)) == want


def test_a_text_file_or_other_object_is_refused(tmp_path):
    path = tmp_path / "trace.sor"
    path.write_bytes(build())
    with path.open("r", encoding="latin-1") as f, pytest.raises(otdr.OtdrError, match="binary"):
        read(f)
    with pytest.raises(otdr.OtdrError, match="takes a path"):
        read(42)


def test_a_missing_file_is_an_otdr_error_naming_it(tmp_path):
    with pytest.raises(otdr.OtdrError, match="can't read") as err:
        read(tmp_path / "missing.sor")
    assert err.value.source.endswith("missing.sor")


def test_errors_name_the_file_block_and_offset(tmp_path):
    path = tmp_path / "short.sor"
    path.write_bytes(build()[:60])
    with pytest.raises(otdr.OtdrError) as err:
        read(path)
    assert err.value.source == str(path)
    assert err.value.offset is not None
    assert str(path) in str(err.value)
    assert isinstance(err.value, ValueError)
    assert err.value.to_dict()["source"] == str(path)


def test_without_a_layout_read_uses_the_library_table():
    _layout.library_layout.cache_clear()
    with pytest.raises(otdr.OtdrError, match="empty"):
        otdr.read(b"")


def test_the_library_table_loads_and_names_what_the_reader_fills():
    """data/sor.toml must load: a table the reader refuses makes every read fail."""
    _layout.library_layout.cache_clear()
    table = _layout.library_layout()
    filled = {f.maps_to for f in table.fields if f.maps_to}
    for attr in ("wavelength_nm", "pulse_width_ns", "sample_spacing_m", "group_index",
                 "total_loss_db", "orl_db", "samples", "sample_scale_factor",
                 "instrument.maker", "instrument.model", "event.position_m", "event.loss_db",
                 "event.reflectance_db", "event.slope_db_per_km", "event.code",
                 "directory.size", "directory.block_name", "directory.block_size"):  # fmt: skip
        assert attr in filled, attr
    assert {p.version for p in table.probes} == {1, 2}


def test_names_the_reader_does_not_fill_stay_in_fields():
    text = _table('[[field]]\nblock = "Sum"\nname = "extra"\ntype = "u8"\n'
                  'maps_to = "color"\nsource = "t"\n')  # fmt: skip
    layout = otdr.Layout.from_toml(text)
    assert next(f for f in layout.fields if f.name == "extra").maps_to is None


# --- values ------------------------------------------------------------------------------------


def test_values_are_frozen():
    t = read(build())
    with pytest.raises(FrozenInstanceError):
        t.wavelength_nm = 1550.0
    with pytest.raises(FrozenInstanceError):
        t.events[0].loss_db = 1.0
    with pytest.raises(TypeError):
        t.fields["Info"]["maker"] = "x"
    with pytest.raises(TypeError):
        hash(t)


def test_same_bytes_give_equal_traces_and_identical_json():
    data = build()
    a, b = read(data), read(data)
    assert a == b
    assert a.to_json(samples=True) == b.to_json(samples=True)
    assert a != read(build(Toy(wavelength_nm=1550.0)))
    assert a != read(build(Toy(samples=[1, 2, 3])))
    assert a.__eq__("not a trace") is NotImplemented


def test_to_dict_is_json_safe_and_versioned():
    t = read(build(Toy(extra_blocks=[("Vend", b"\x00\xff")])))
    d = t.to_dict()
    assert d["schema"] == otdr.SCHEMA
    assert "samples" not in d
    assert d["sample_count"] == 500
    assert d["events"][1]["kind"] == "connector"
    assert d["instrument"]["maker"] == "Example Co"
    assert "samples" not in d["fields"]["Data"]  # arrays only under "samples"
    assert {b["name"]: b["known"] for b in d["blocks"]}["Vend"] is False
    assert json.loads(t.to_json()) == d
    full = t.to_dict(samples=True)
    assert full["samples"][:3] == [0, 37, 74]
    assert json.loads(t.to_json(indent=2, samples=True)) == full


def test_to_dict_turns_bytes_and_infinities_into_json():
    from ictdesigntools.optical.otdr._model import _json

    assert _json(b"\x01\xab") == "01ab"
    assert _json(float("inf")) is None
    assert _json((1, b"\x02")) == [1, "02"]
    event = otdr.Event(1, reflectance_db=-math.inf)
    assert not event.is_reflective
    assert otdr.Event(1, reflectance_db=-40.0).is_reflective


def test_is_reflective_follows_the_code_then_the_reflectance():
    assert not otdr.Event(1, reflectance_db=0.0).is_reflective
    assert not otdr.Event(1, reflectance_db=-44.2, kinds=("non-reflective",)).is_reflective
    assert otdr.Event(1, reflectance_db=0.0, kinds=("reflective", "end of fiber")).is_reflective
    assert otdr.Event(1, kinds=("saturated reflective",)).is_reflective


def test_unconfirmed_fields_are_listed():
    t = read(build())
    assert "Info.spacing" in t.unconfirmed
    assert "Info.maker" not in t.unconfirmed


def test_unknown_blocks_are_kept_raw_and_warned():
    t = read(build(Toy(extra_blocks=[("Vend", b"hello")])))
    vend = next(b for b in t.raw if b.name == "Vend")
    assert not vend.known
    assert vend.data.endswith(b"hello")
    assert any("Vend" in w for w in t.warnings)


def test_a_checksum_mismatch_warns_or_raises_when_strict():
    data = build(Toy(bad_crc=True))
    t = read(data)
    assert t.checksum_ok is False
    assert any("checksum" in w for w in t.warnings)
    with pytest.raises(otdr.OtdrError, match="checksum") as err:
        read(data, strict=True)
    assert err.value.block == "Sum"


def test_no_checksum_block_leaves_it_unknown():
    assert read(build(Toy(with_checksum=False))).checksum_ok is None


def test_quirks_apply_by_maker_and_model_and_can_be_turned_off():
    toy = Toy(maker="ACME", model="X200")
    t = read(build(toy))
    assert t.events[1].loss_db == pytest.approx(0.031)
    assert any("acme-loss-x10" in w for w in t.warnings)
    assert read(build(toy), quirks=False).events[1].loss_db == 0.31
    assert read(build(Toy(maker="Acme", model="Y1"))).events[1].loss_db == 0.31


def test_text_never_fails_to_decode():
    t = read(build(Toy(maker="Café", serial="\xff\xfe")))
    assert t.instrument.maker == "Café"
    raw = build(Toy(serial="ABC"))
    bad = raw.replace(b"ABC\0", b"\xff\xfe\xfd\0")
    t = read(bad)
    assert t.instrument.serial == "\xff\xfe\xfd"  # Latin-1 when it isn't UTF-8


def test_events_without_a_known_code_are_unknown():
    t = read(build(Toy(events=[ToyEvent(10.0, 0.1, -50.0, 0.3, "Z")])))
    assert t.events[0].kind == "unknown"
    assert t.events[0].code == "Z"


# --- batch -------------------------------------------------------------------------------------


def test_read_many_in_order_and_errors_returned_or_raised(tmp_path):
    good = build()
    sources = [good, b"junk", build(Toy(wavelength_nm=1550.0))]
    got = list(otdr.read_many(sources, errors="return", layout=LAYOUT))
    assert isinstance(got[0], otdr.Trace)
    assert isinstance(got[1], otdr.OtdrError)
    assert got[2].wavelength_nm == 1550.0
    with pytest.raises(otdr.OtdrError):
        list(otdr.read_many(sources, layout=LAYOUT))
    with pytest.raises(ValueError, match="errors"):
        list(otdr.read_many(sources, errors="ignore", layout=LAYOUT))


def test_read_many_with_worker_processes(tmp_path):
    paths = []
    for i in range(6):
        p = tmp_path / f"t{i}.sor"
        p.write_bytes(build(Toy(pulse_width_ns=10 + i)) if i != 3 else b"junk")
        paths.append(p)
    got = list(otdr.read_many(paths, processes=2, errors="return", layout=LAYOUT, samples=False))
    assert [g.pulse_width_ns if isinstance(g, otdr.Trace) else None for g in got] == [
        10.0, 11.0, 12.0, None, 14.0, 15.0,
    ]  # fmt: skip
    assert got[3].source == str(paths[3])
    with pytest.raises(otdr.OtdrError):
        list(otdr.read_many(paths, processes=2, layout=LAYOUT))


# --- the field table ---------------------------------------------------------------------------


def _table(edit: str = "", drop: str = "") -> str:
    text = TOY_TABLE.replace(drop, "") if drop else TOY_TABLE
    return text + edit


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("schema = [", "not valid TOML"),
        (TOY_TABLE.replace("schema = 1", "schema = 9"), "schema must be 1"),
        (TOY_TABLE.replace('byte_order = "little"', 'byte_order = "middle"'), "byte_order"),
        (TOY_TABLE.replace('directory_block = "Dir"', 'directory_block = "Nope"'), "Nope"),
        (TOY_TABLE.replace('source = "toy"', 'source = ""', 1), "no source"),
        (_table('[[block]]\nname = "X"\nsource = "pyOTDR, its table"\n'), "pyotdr"),
        (_table('[[block]]\nname = "X"\nsource = "Telcordia SR-4731 issue 2"\n'), "sr-4731"),
        (_table('[[field]]\nblock = "Info"\nname = "x"\ntype = "u7"\nsource = "t"\n'), "u7"),
        (_table('[[field]]\nblock = "Nope"\nname = "x"\ntype = "u8"\nsource = "t"\n'), "Nope"),
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\nstatus = "sure"\n'
                'source = "t"\n'
            ),
            "status",
        ),  # fmt: skip
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\nunit = "furlong"\n'
                'source = "t"\n'
            ),
            "furlong",
        ),  # fmt: skip
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\nunit = "dB"\n'
                'maps_to = "wavelength_nm"\nsource = "t"\n'
            ),
            "can't fill",
        ),  # fmt: skip
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\nmaps_to = 7\nsource = "t"\n'
            ),
            "maps_to must be text",
        ),  # fmt: skip
        (_table('[[field]]\nblock = "Info"\nname = "x"\ntype = "u16[]"\nsource = "t"\n'), "count"),
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u16[]"\ncount = "nope"\n'
                'source = "t"\n'
            ),
            "count nope",
        ),  # fmt: skip
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\noffset = -1\nsource = "t"\n'
            ),
            "offset",
        ),  # fmt: skip
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\nscale = "big"\nsource = "t"\n'
            ),
            "scale",
        ),  # fmt: skip
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\nversions = [7]\nsource = "t"\n'
            ),
            "version 7",
        ),  # fmt: skip
        (
            _table(
                '[[field]]\nblock = "Info"\nname = "x"\ntype = "u8"\ngroup = "g"\nsource = "t"\n'
            ),
            "group g",
        ),  # fmt: skip
        (_table('[[group]]\nblock = "Info"\nname = "g"\ncount = "n"\nsource = "t"\n'), "count n"),
        (
            _table(
                '[[group]]\nblock = "Info"\nname = "g"\ncount = "maker"\nmaps_to = "x"\n'
                'source = "t"\n'
            ),
            "maps_to must be directory, events or samples",
        ),  # fmt: skip
        (_table('[[event_kind]]\npattern = "("\nkind = "x"\nsource = "t"\n'), "regular"),
        (_table('[[quirk]]\nname = "q"\nfield = "Info.nope"\nsource = "t"\n'), "Info.nope"),
        (TOY_TABLE.replace('algorithm = "crc-16"', 'algorithm = "md5"'), "crc-16"),
        (
            TOY_TABLE.replace(
                'field = "crc"\nsource = "toy; CRC', 'field = "x"\nsource = "toy; CRC'
            ),
            "Sum.x",
        ),  # fmt: skip
        (
            TOY_TABLE.split("[[format_version]]")[0] + '[[block]]\nname = "Dir"\nsource = "t"\n',
            "format_version",
        ),  # fmt: skip
    ],
)
def test_a_bad_field_table_is_refused_with_the_row_at_fault(text, message):
    with pytest.raises(otdr.OtdrError, match="(?i)" + message.replace("(", r"\(")):
        otdr.Layout.from_toml(text, name="t.toml")


def test_the_forbidden_source_check_matches_whole_names_only():
    # "otdrs" must not match inside an allowed word such as "otdrsupport".
    otdr.Layout.from_toml(_table('[[block]]\nname = "X"\nsource = "otdrsupport notes"\n'))


def test_a_table_can_leave_versions_out_to_mean_all():
    layout = otdr.Layout.from_toml(TOY_TABLE)
    assert layout.fields_for("Info", 1)[0].versions == (1, 2)
    assert layout.fields_for("Nope", 1) == ()


# --- the rest of the table's shape: magic, count_adjust, raw blocks, fixed arrays, unit fields,
# --- disputed fields and quirks that re-read or only note. A second made-up format, "mini".

MINI_TABLE = """
schema = 1
byte_order = "little"

[layout]
directory_block = "Hd"

[[format_version]]
version = 3
magic = "MINI"
source = "mini"

[[block]]
name = "Hd"
required = true
source = "mini"

[[block]]
name = "Body"
source = "mini"

[[block]]
name = "Raw"
decode = false
source = "mini"

[[group]]
block = "Hd"
name = "entries"
count = "n"
count_adjust = -1
maps_to = "directory"
source = "mini"

[[field]]
block = "Hd"
name = "magic"
type = "str:4"
source = "mini"

[[field]]
block = "Hd"
name = "size"
type = "u16"
maps_to = "directory.size"
source = "mini"

[[field]]
block = "Hd"
name = "n"
type = "u16"
source = "mini"

[[field]]
block = "Hd"
group = "entries"
name = "name"
type = "str:4"
maps_to = "directory.block_name"
source = "mini"

[[field]]
block = "Hd"
group = "entries"
name = "size"
type = "u16"
maps_to = "directory.block_size"
source = "mini"

[[field]]
block = "Body"
name = "units"
type = "str:2"
values = { mt = "meters", kf = "kilofeet", zz = "furlongs" }
source = "mini"

[[field]]
block = "Body"
name = "span"
type = "i32"
scale = 0.1
unit = "distance_units"
unit_field = "Body.units"
maps_to = "span_m"
source = "mini"
notes = "kept for people; the reader ignores it"
verified_versions = [3]
conflicts = []

[[field]]
block = "Body"
name = "coefficients"
type = "i32[3]"
scale = 0.5
source = "mini"

[[field]]
block = "Body"
name = "maker"
type = "str"
maps_to = "instrument.maker"
source = "mini"

[[field]]
block = "Body"
name = "loss"
type = "u16"
scale = 0.01
unit = "dB"
maps_to = "total_loss_db"
status = "disputed"
source = "mini"

[[quirk]]
name = "mini-signed-loss"
maker = "Mini*"
field = "Body.loss"
type = "i16"
scale = 0.001
add = 0.5
source = "mini"

[[quirk]]
name = "span-noted"
field = "Body.span"
source = "mini"

[[source]]
id = "mini"
title = "an informational table the reader passes over, without a source key"
"""
MINI = otdr.Layout.from_toml(MINI_TABLE)


def mini(units: bytes = b"mt", maker: bytes = b"Acme", loss: int = 150) -> bytes:
    import struct

    body = (units + struct.pack("<i", 12345) + struct.pack("<3i", 2, -4, 6) + maker + b"\0"
            + struct.pack("<H", loss & 0xFFFF))  # fmt: skip
    raw = b"\x01\x02\x03"
    entries = b"Body" + struct.pack("<H", len(body)) + b"Raw\0" + struct.pack("<H", len(raw))
    size = 4 + 2 + 2 + len(entries)
    return b"MINI" + struct.pack("<HH", size, 3) + entries + body + raw


def test_magic_count_adjust_raw_blocks_and_fixed_arrays():
    t = otdr.read(mini(), layout=MINI)
    assert t.format_version == 3
    assert [b.name for b in t.raw] == ["Hd", "Body", "Raw"]
    raw = t.raw[2]
    assert raw.known and raw.data == b"\x01\x02\x03"
    assert "Raw" not in t.fields
    assert t.fields["Body"]["coefficients"] == (1.0, -2.0, 3.0)
    assert t.to_dict()["fields"]["Body"]["coefficients"] == [1.0, -2.0, 3.0]
    assert "Body.loss" in t.unconfirmed  # disputed counts as unconfirmed
    with pytest.raises(otdr.OtdrError, match="version"):
        otdr.read(b"MAXI" + mini()[4:], layout=MINI)


def test_distance_units_follow_the_unit_field():
    assert otdr.read(mini(b"mt"), layout=MINI).span_m == pytest.approx(1234.5)
    assert otdr.read(mini(b"kf"), layout=MINI).span_m == pytest.approx(1234.5 * 304.8)
    for code in (b"zz", b"??"):  # a meaning that is not a unit, and an unknown code
        t = otdr.read(mini(code), layout=MINI)
        assert t.span_m is None
        assert any("unit code" in w for w in t.warnings)


def test_a_quirk_rereads_the_bytes_as_its_type_with_its_own_scale():
    t = otdr.read(mini(maker=b"MiniCorp", loss=-200), layout=MINI)
    assert t.total_loss_db == pytest.approx(-0.2 + 0.5)
    assert any("mini-signed-loss applied" in w for w in t.warnings)
    plain = otdr.read(mini(maker=b"MiniCorp", loss=-200), layout=MINI, quirks=False)
    assert plain.total_loss_db == pytest.approx(65336 / 100)


def test_a_quirk_without_type_or_scale_is_only_noted():
    t = otdr.read(mini(), layout=MINI)
    assert t.span_m == pytest.approx(1234.5)
    assert any("span-noted noted" in w for w in t.warnings)


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (('magic = "MINI"', "magic = 7"), "magic"),
        (('unit_field = "Body.units"', 'unit_field = "Body.maker"'), "unit_field"),
        (("values = { mt", "valuez = { mt"), "unit_field"),
        (('type = "i16"\nscale = 0.001', 'type = "q8"\nscale = 0.001'), "type must be"),
        (("add = 0.5", 'add = "half"'), "add must be"),
        (('type = "i32[3]"', 'type = "i32[x]"'), "i32"),
        (("count_adjust = -1", "count_adjust = 0.5"), "count_adjust"),
    ],
)
def test_bad_rows_of_the_wider_shape_are_refused(edit, message):
    with pytest.raises(otdr.OtdrError, match=message):
        otdr.Layout.from_toml(MINI_TABLE.replace(*edit))


def test_every_truncation_of_a_mini_file_raises_otdr_error():
    data = mini()
    for n in range(len(data)):
        with pytest.raises(otdr.OtdrError):
            otdr.read(data[:n], layout=MINI)
