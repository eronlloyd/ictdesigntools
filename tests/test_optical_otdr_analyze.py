"""optical.otdr.analyze: finding events in the samples (milestone 5)."""

import json
from pathlib import Path

import pytest

from ictdesigntools.optical import otdr

from .otdr_synth import link

DATA = Path(__file__).parent / "data" / "otdr"
SYNTHETIC = DATA / "synthetic"
MANIFEST = json.loads((SYNTHETIC / "manifest.json").read_text(encoding="utf-8"))
PUBLIC = DATA / "public"
needs_samples = pytest.mark.skipif(
    not (PUBLIC / "sample1310_lowDR.sor").exists(),
    reason="run scripts/fetch_otdr_samples.py for the public samples",
)
PLAN = [
    otdr.SyntheticEvent(500.0, 0.1, None, "splice"),
    otdr.SyntheticEvent(1500.0, 0.3, -45.0, "connector"),
    otdr.SyntheticEvent(2500.0, 0.5, None, "bend"),
    otdr.SyntheticEvent(3500.0, -0.1, None, "gainer"),
]


def _near(events, position_m: float, tol_m: float):
    return [e for e in events if abs(e.position_m - position_m) <= tol_m]


@pytest.mark.parametrize("pulse_width_ns", [10, 30, 100])
def test_finds_each_event_its_loss_reflectance_and_the_end(pulse_width_ns):
    t = otdr.synthesize(PLAN, 5000.0, pulse_width_ns=pulse_width_ns, seed=pulse_width_ns)
    found = otdr.analyze(t)
    tol_m = 2 * t.sample_spacing_m + 0.5
    assert len(found.events) == len(PLAN) + 1
    for want, got in zip(PLAN, found.events, strict=False):
        assert got.position_m == pytest.approx(want.position_m, abs=tol_m), want.name
        assert got.loss_db == pytest.approx(want.loss_db, abs=0.03), want.name
        assert got.is_reflective == (want.reflectance_db is not None), want.name
        assert "found by analysis" in got.kinds
    assert found.events[1].reflectance_db == pytest.approx(-45.0, abs=1.0)
    end = found.events[-1]
    assert end.kinds[:2] == ("reflective", "end of fiber")
    assert end.reflectance_db == pytest.approx(-14.7, abs=1.0)
    assert found.end_m == pytest.approx(5000.0, abs=tol_m)
    assert found.total_loss_db == pytest.approx(t.total_loss_db, abs=0.05)
    assert [s.db_per_km for s in found.sections] == pytest.approx([0.33] * 5, abs=0.015)
    assert found.noise_db == pytest.approx(0.02, abs=0.005)


def test_a_clean_noisy_fiber_has_only_its_end():
    t = otdr.synthesize([], 8000.0, noise_db=0.08, pulse_width_ns=100, seed=7)
    found = otdr.analyze(t)
    assert [e.kinds[1] for e in found.events] == ["end of fiber"]
    assert found.sections[0].start_m < 50 and found.sections[0].stop_m == found.end_m


def test_a_fiber_longer_than_the_trace_has_no_end():
    t = otdr.synthesize([otdr.SyntheticEvent(800.0, 0.4)], 2000.0, seed=2)
    cut = type(t)(**{f: getattr(t, f) for f in t.__slots__ if f != "samples"},
                  samples=t.samples[: round(1500 / t.sample_spacing_m)])  # fmt: skip
    found = otdr.analyze(cut)
    assert found.end_m is None and found.total_loss_db is None
    assert [round(e.position_m) for e in found.events] == [800]
    assert found.sections[-1].stop_m == pytest.approx(1500, abs=1)


def test_thresholds():
    t = otdr.synthesize(PLAN, 5000.0, seed=3)
    assert len(otdr.analyze(t, loss_threshold_db=0.2).events) == 3  # 0.1 dB events dropped
    quiet = otdr.analyze(t, reflectance_threshold_db=-40.0)
    connector = quiet.events[1]
    assert not connector.is_reflective and connector.reflectance_db == pytest.approx(-45, abs=1)
    big = otdr.synthesize([otdr.SyntheticEvent(1000.0, 4.0)], 3000.0, seed=3)
    assert otdr.analyze(big).end_m == pytest.approx(1000, abs=1)  # 4 dB: over the 3 dB
    assert otdr.analyze(big, end_threshold_db=5.0).end_m == pytest.approx(3000, abs=1)


def test_settings_come_from_the_file():
    t = otdr.synthesize(PLAN, 5000.0, seed=4)
    assert otdr.analyze(t) == otdr.analyze(
        t, loss_threshold_db=0.05, reflectance_threshold_db=-65.0, end_threshold_db=3.0
    )


@pytest.mark.parametrize("entry", MANIFEST, ids=[m["file"] for m in MANIFEST])
def test_fixture_events_clear_of_the_dead_zones_are_found(entry):
    trace = otdr.read(SYNTHETIC / entry["file"])
    found = otdr.analyze(trace)
    tol_m = max(5.0, trace.pulse_width_ns * 0.102) + 2 * trace.sample_spacing_m
    events = trace.events
    for k, e in enumerate(events[:-1]):
        clear = e.position_m > 50 and all(
            abs(o.position_m - e.position_m) > 20 for o in events if o is not e
        )
        if not clear:
            continue
        got = _near(found.events, e.position_m, tol_m)
        assert len(got) == 1, (k, e)
        assert got[0].loss_db == pytest.approx(e.loss_db, abs=0.03)
    if entry["fault"] == "short-fiber":
        assert found.end_m == pytest.approx(entry["fault_position_m"], abs=tol_m)
    else:
        assert found.end_m == pytest.approx(events[-1].position_m, abs=tol_m)


@pytest.mark.parametrize("fault", ["extra-splice", "bend", "short-fiber"])
def test_analyzed_events_accept_the_link_like_the_instruments(fault):
    for entry in (m for m in MANIFEST if m["fault"] == fault):
        trace = otdr.read(SYNTHETIC / entry["file"])
        ch = link(entry["feeder_m"], entry["spans"])
        result = otdr.compare(otdr.analyze(trace).apply(trace), ch)
        planted = [p for p in result.problems
                   if p.position_m is not None
                   and abs(p.position_m - entry["fault_position_m"]) <= 15]  # fmt: skip
        assert [p.kind for p in planted] == [
            {"short-fiber": "short-fiber"}.get(fault, "extra-event")
        ]


def test_apply_replaces_only_the_events():
    t = otdr.synthesize(PLAN, 5000.0, seed=5)
    found = otdr.analyze(t)
    applied = found.apply(t)
    assert applied.events == found.events
    assert applied.samples == t.samples and applied.fields == t.fields


def test_traces_without_samples_are_refused():
    t = otdr.synthesize(PLAN, 5000.0, seed=6)
    with pytest.raises(otdr.OtdrError, match="samples=True"):
        otdr.analyze(otdr.read(otdr.write(t), samples=False))


@needs_samples
def test_public_sample_matches_its_instrument():
    t = otdr.read(PUBLIC / "sample1310_lowDR.sor")
    found = otdr.analyze(t)
    splice, end = found.events
    assert splice.position_m == pytest.approx(2019.9, abs=4 * t.sample_spacing_m)
    assert splice.loss_db == pytest.approx(0.557, abs=0.01)
    assert end.position_m == pytest.approx(17065.4, abs=3 * t.sample_spacing_m)
    assert end.loss_db == pytest.approx(22.82, abs=0.1)
    assert found.total_loss_db == pytest.approx(6.39, abs=0.1)


@needs_samples
@pytest.mark.parametrize("name", ["Dem013je.sor", "Dem015je.sor", "Dem023je.sor", "Dem025je.sor"])
def test_wavetek_first_splice_and_end(name):
    t = otdr.read(PUBLIC / name)
    found = otdr.analyze(t)
    dx = t.sample_spacing_m
    first, end = t.events[0], t.events[-1]
    assert found.events[0].position_m == pytest.approx(first.position_m, abs=1.5 * dx)
    assert found.events[0].loss_db == pytest.approx(first.loss_db, abs=0.08)
    assert found.end_m == pytest.approx(end.position_m, abs=3.5 * dx)


@needs_samples
def test_long_trace_events_line_up():
    t = otdr.read(PUBLIC / "A-B.1310.500nS.50Km.sor")
    found = otdr.analyze(t)
    for position_m in (10192.0, 11426.0, 12532.0, 19679.0):
        assert len(_near(found.events, position_m, 5.0)) == 1, position_m
