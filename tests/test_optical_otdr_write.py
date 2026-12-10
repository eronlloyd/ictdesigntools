"""optical.otdr: writing trace files, and synthetic traces (milestone 2, #154)."""

import dataclasses
import json
from pathlib import Path

import pytest

from ictdesigntools.cabling.channels import Channel, Equipment
from ictdesigntools.optical import otdr
from ictdesigntools.optical.otdr._model import FrozenMap
from ictdesigntools.optical.testing import otdr_events

from .otdr_synth import CASES, link
from .otdr_toy import TOY_TABLE, Toy, build

DATA = Path(__file__).parent / "data" / "otdr"
PUBLIC = sorted((DATA / "public").glob("*.sor")) if (DATA / "public").is_dir() else []
SYNTHETIC = DATA / "synthetic"
TOY = otdr.Layout.from_toml(TOY_TABLE)


def _edit(trace: otdr.Trace, block: str, **values) -> otdr.Trace:
    fields = dict(trace.fields)
    fields[block] = FrozenMap(dict(fields[block]) | values)
    return dataclasses.replace(trace, fields=FrozenMap(fields))


# --- writing -----------------------------------------------------------------------------------


@pytest.mark.skipif(not PUBLIC, reason="run scripts/fetch_otdr_samples.py for the samples")
@pytest.mark.parametrize("path", PUBLIC, ids=lambda p: p.name)
def test_public_samples_are_rewritten_byte_for_byte(path):
    data = path.read_bytes()
    t = otdr.read(data)
    assert otdr.write(t) == data
    # A changed field re-encodes its block, the directory and the checksum.
    changed = otdr.write(_edit(t, "GenParams", comment="rewritten"))
    again = otdr.read(changed)
    assert again.fields["GenParams"]["comment"] == "rewritten"
    assert again.events == t.events
    assert again.samples == t.samples
    assert [b.name for b in again.raw] == [b.name for b in t.raw]
    assert again.checksum_ok is True
    assert otdr.write(again) == changed


def test_the_toy_format_round_trips_and_re_encodes():
    for toy in (Toy(version=1), Toy(version=2), Toy(extra_blocks=[("Vend", b"\x01\x02")])):
        data = build(toy)
        t = otdr.read(data, layout=TOY)
        assert otdr.write(t, layout=TOY) == data
        edited = _edit(t, "Info", wavelength=1550.0)
        again = otdr.read(otdr.write(edited, layout=TOY), layout=TOY)
        assert again.wavelength_nm == 1550.0
        assert again.events == t.events
        assert again.checksum_ok is True


def test_writes_a_file_when_given_a_path(tmp_path):
    t = otdr.synthesize([], 100.0, seed=1)
    path = tmp_path / "out.sor"
    data = otdr.write(t, path)
    assert path.read_bytes() == data


def test_a_trace_read_without_samples_is_not_written():
    data = otdr.write(otdr.synthesize([], 100.0))
    with pytest.raises(otdr.OtdrError, match="samples=False"):
        otdr.write(otdr.read(data, samples=False))


def test_values_that_do_not_fit_their_field_are_refused():
    t = otdr.synthesize([], 100.0)
    with pytest.raises(otdr.OtdrError, match="nominal_wavelength"):
        otdr.write(_edit(t, "GenParams", nominal_wavelength=70_000))
    with pytest.raises(otdr.OtdrError, match="NUL"):
        otdr.write(_edit(t, "GenParams", comment="a\0b"))
    with pytest.raises(otdr.OtdrError, match="language"):
        otdr.write(_edit(t, "GenParams", language="ENG"))
    with pytest.raises(otdr.OtdrError, match="window"):
        otdr.write(_edit(t, "FxdParams", window=(1, 2, 3, 4, 5)))
    with pytest.raises(otdr.OtdrError, match="blocks"):
        otdr.write(dataclasses.replace(t, raw=()))


# --- synthetic traces --------------------------------------------------------------------------


def test_synthesize_places_events_losses_and_the_end():
    events = [otdr.SyntheticEvent(400.0, 0.2, None, "splice"),
              otdr.SyntheticEvent(900.0, 0.5, -45.0, "connector")]  # fmt: skip
    t = otdr.synthesize(events, 1500.0, wavelength_nm=1550, pulse_width_ns=10, seed=3,
                        attenuation_db_per_km=0.2)  # fmt: skip
    assert t.wavelength_nm == 1550.0 and t.pulse_width_ns == 10.0
    assert [round(e.position_m, 1) for e in t.events] == [400.0, 900.0, 1500.0]
    assert [e.kind for e in t.events] == ["non-reflective", "reflective", "reflective"]
    assert "end of fiber" in t.events[-1].kinds
    assert [e.loss_db for e in t.events] == [0.2, 0.5, 0.0]
    assert t.events[1].reflectance_db == -45.0
    assert t.events[0].comment == "splice"
    assert t.total_loss_db == pytest.approx(0.2 + 0.5 + 1.5 * 0.2, abs=0.001)
    assert t.instrument.maker == "ictdesigntools"
    assert t.span_m >= 1.25 * 1500


def test_the_curve_falls_with_attenuation_and_steps_at_each_loss():
    t = otdr.synthesize([otdr.SyntheticEvent(1000.0, 0.5)], 2000.0, noise_db=0.0,
                        attenuation_db_per_km=0.3, launch_reflectance_db=None)  # fmt: skip
    db, d = t.samples_db, t.distances_m

    def at(m):
        return db[min(range(len(d)), key=lambda i: abs(d[i] - m))]

    assert at(500) - at(900) == pytest.approx(0.4 * 0.3, abs=0.002)
    assert at(990) - at(1010) == pytest.approx(0.5 + 0.02 * 0.3, abs=0.002)
    assert at(2010) < at(1900) - 20  # the noise floor after the end
    assert max(db[i] for i in range(len(d)) if 1995 <= d[i] <= 2005) > at(1990) + 10  # the peak


def test_attenuation_by_section():
    t = otdr.synthesize([], 2000.0, noise_db=0.0, launch_reflectance_db=None,
                        attenuation_db_per_km=[(1000.0, 0.2), (1000.0, 0.4)])  # fmt: skip
    assert t.total_loss_db == pytest.approx(0.6, abs=0.001)
    assert t.events[-1].slope_db_per_km == pytest.approx(0.3, abs=0.001)


def test_same_seed_same_bytes_and_read_write_round_trip():
    a = otdr.synthesize([otdr.SyntheticEvent(10.0, 0.1)], 50.0, seed=7)
    b = otdr.synthesize([otdr.SyntheticEvent(10.0, 0.1)], 50.0, seed=7)
    c = otdr.synthesize([otdr.SyntheticEvent(10.0, 0.1)], 50.0, seed=8)
    assert otdr.write(a) == otdr.write(b) != otdr.write(c)
    assert otdr.read(otdr.write(a)) == a


def test_synthesize_refuses_what_it_can_not_make():
    with pytest.raises(otdr.OtdrError, match="outside"):
        otdr.synthesize([otdr.SyntheticEvent(200.0)], 100.0)
    with pytest.raises(otdr.OtdrError, match="more than 0"):
        otdr.synthesize([], 0)
    with pytest.raises(otdr.OtdrError, match="coarser"):
        otdr.synthesize([], 100_000.0, sample_spacing_m=0.25)
    with pytest.raises(otdr.OtdrError, match="section"):
        otdr.synthesize([], 100.0, attenuation_db_per_km=[])


def test_synthetic_follows_the_design():
    ch = link(2000, spans=2)
    t = otdr.synthetic(ch, 1310, 30, rl_grade="2", seed=1)
    expected = otdr_events(ch, 1310, rl_grade="2")
    measured = t.events[:-1]
    assert [round(e.position_m, 1) for e in measured] == [e.position_m for e in expected]
    for got, want in zip(measured, expected, strict=True):
        assert got.loss_db == pytest.approx(want.loss_db * 0.5, abs=0.001)
        if want.kind == "connection":
            assert got.reflectance_db == want.reflectance_db - 5
        else:
            assert got.kind == "non-reflective"
    assert t.events[-1].position_m == pytest.approx(2010, abs=0.05)


def test_synthetic_plants_faults():
    ch = link(1000)
    clean = otdr.synthetic(ch, 1550, seed=2)
    extra = otdr.synthetic(ch, 1550, seed=2, extra=[otdr.SyntheticEvent(600.0, 0.7)])
    assert len(extra.events) == len(clean.events) + 1
    short = otdr.synthetic(ch, 1550, seed=2, length_m=400.0)
    assert short.events[-1].position_m == pytest.approx(400, abs=0.05)
    fewer = otdr.synthetic(ch, 1550, seed=2, omit=[0])
    assert len(fewer.events) == len(clean.events) - 1
    no_fiber = Channel((Equipment("A", "lc"), Equipment("B", "lc")))
    with pytest.raises(otdr.OtdrError, match="no optical fiber"):
        otdr.synthetic(no_fiber, 1310)


# --- the committed fixtures --------------------------------------------------------------------


def test_fifty_fixtures_are_committed_with_a_manifest():
    manifest = json.loads((SYNTHETIC / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest) == len(CASES) == 50
    assert {m["fault"] for m in manifest} == {None, "extra-splice", "high-loss-connector",
                                               "bend", "short-fiber"}  # fmt: skip
    assert sorted(p.name for p in SYNTHETIC.glob("*.sor")) == sorted(m["file"] for m in manifest)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_fixture_is_what_its_case_gives(case):
    data = (SYNTHETIC / f"{case.name}.sor").read_bytes()
    t = otdr.read(data)
    assert otdr.write(t) == data
    assert otdr.write(case.trace()) == data, "run scripts/make_otdr_fixtures.py"
