"""optical.otdr.compare: accepting a link from its traces (milestone 3, #155)."""

import dataclasses
import json
from pathlib import Path

import pytest

from ictdesigntools.cabling.channels import Channel, Equipment
from ictdesigntools.optical import otdr

from .otdr_synth import CASES, link

SYNTHETIC = Path(__file__).parent / "data" / "otdr" / "synthetic"
MANIFEST = json.loads((SYNTHETIC / "manifest.json").read_text(encoding="utf-8"))
SINGLE = {
    "extra-splice": "extra-event",
    "high-loss-connector": "loss",
    "bend": "extra-event",
    "short-fiber": "short-fiber",
}


def _errors(result: otdr.Comparison) -> list[otdr.Problem]:
    return [p for p in result.problems if p.severity == "error"]


def _mirror(trace: otdr.Trace) -> otdr.Trace:
    """The same fiber shot from the other end: every event at the end's distance less its
    own, in the opposite order."""
    end_m = trace.events[-1].position_m
    events = [otdr.SyntheticEvent(end_m - e.position_m, e.loss_db or 0.0,
                                  e.reflectance_db if e.is_reflective else None)
              for e in trace.events[:-1]]  # fmt: skip
    return otdr.synthesize(events, end_m, wavelength_nm=trace.wavelength_nm,
                           pulse_width_ns=trace.pulse_width_ns, seed=99,
                           sample_spacing_m=trace.sample_spacing_m)  # fmt: skip


@pytest.mark.parametrize("entry", MANIFEST, ids=[m["file"] for m in MANIFEST])
def test_each_committed_fixture_is_judged_as_planted(entry):
    trace = otdr.read(SYNTHETIC / entry["file"])
    result = otdr.compare(trace, link(entry["feeder_m"], entry["spans"]))
    errors = _errors(result)
    if entry["fault"] is None:
        assert result.passes, result.lines()
        assert result.problems == ()
        assert result.length_m == pytest.approx(result.design_length_m, abs=0.5)
        return
    assert not result.passes
    assert [p.kind for p in errors] == [SINGLE[entry["fault"]]]
    assert errors[0].position_m == pytest.approx(entry["fault_position_m"], abs=1.0)


def _case(fault: str, nm: int, feeder_m: int = 2500) -> object:
    return next(
        c for c in CASES if c.fault == fault and c.wavelength_nm == nm and c.feeder_m == feeder_m
    )


@pytest.mark.parametrize("feeder_m", [500, 2500, 12000])
def test_a_second_wavelength_tells_a_bend_from_a_splice(feeder_m):
    for main_nm, other_nm in ((1310, 1550), (1550, 1310)):
        bend = _case("bend", main_nm, feeder_m)
        other = _case("bend", other_nm, feeder_m).trace()
        result = otdr.compare(bend.trace(), bend.channel, other=other)
        assert [p.kind for p in _errors(result)] == ["bend"]
        assert "0.80 dB at the longer wavelength against 0.15 dB" in _errors(result)[0].message
        splice = _case("extra-splice", main_nm, feeder_m)
        other = _case("extra-splice", other_nm, feeder_m).trace()
        result = otdr.compare(splice.trace(), splice.channel, other=other)
        assert [p.kind for p in _errors(result)] == ["extra-splice"]


def test_a_bend_seen_at_one_wavelength_only_is_still_a_bend():
    case = _case("bend", 1550)
    clean = _case("", 1310).trace()
    result = otdr.compare(case.trace(), case.channel, other=clean)
    assert [p.kind for p in _errors(result)] == ["bend"]


def test_bidirectional_losses_are_the_mean_of_both_ends():
    case = _case("high-loss-connector", 1310)
    a = case.trace()
    b = _mirror(a)
    result = otdr.compare(a, case.channel, b_to_a=b)
    assert [p.kind for p in _errors(result)] == ["loss"]
    for m in result.matches:
        assert m.measured is not None and m.measured_b_to_a is not None
        assert m.loss_db == pytest.approx((m.measured.loss_db + m.measured_b_to_a.loss_db) / 2)
    clean = _case("", 1310)
    a = clean.trace()
    assert otdr.compare(a, clean.channel, b_to_a=_mirror(a)).passes


def test_a_gainer_reads_true_with_the_other_end():
    clean = _case("", 1550)
    a = clean.trace()
    splice = next(e for e in a.events if e.kind == "non-reflective" and e.position_m > 100)
    # A fiber change: the A end reads 0.3 dB more and the B end 0.3 dB less (a gainer).
    worse = [otdr.SyntheticEvent(e.position_m, (e.loss_db or 0) + (0.3 if e is splice else 0),
                                 e.reflectance_db if e.is_reflective else None)
             for e in a.events[:-1]]  # fmt: skip
    end_m = a.events[-1].position_m
    a2 = otdr.synthesize(worse, end_m, wavelength_nm=1550, pulse_width_ns=30,
                         sample_spacing_m=a.sample_spacing_m)  # fmt: skip
    better = [otdr.SyntheticEvent(end_m - e.position_m,
                                  max(0.0, (e.loss_db or 0) - (0.3 if e is splice else 0)),
                                  e.reflectance_db if e.is_reflective else None)
              for e in a.events[:-1]]  # fmt: skip
    b2 = otdr.synthesize(better, end_m, wavelength_nm=1550, pulse_width_ns=30,
                         sample_spacing_m=a.sample_spacing_m)  # fmt: skip
    assert not otdr.compare(a2, clean.channel).passes
    assert otdr.compare(a2, clean.channel, b_to_a=b2).passes


def test_reflectance_limits_come_from_the_return_loss_grade():
    case = _case("high-loss-connector", 1310)
    result = otdr.compare(case.trace(), case.channel, rl_grade="2")
    assert sorted(p.kind for p in _errors(result)) == ["loss", "reflectance"]
    assert otdr.compare(_case("", 1310).trace(), case.channel, rl_grade="2").passes


def test_an_extra_reflection_and_a_missing_connection():
    ch = link(1200)
    t = otdr.synthetic(ch, 1310, 10, extra=[otdr.SyntheticEvent(700.0, 0.3, -45.0)], seed=3)
    assert [p.kind for p in _errors(otdr.compare(t, ch))] == ["extra-reflection"]
    missing = otdr.synthetic(ch, 1310, 10, omit=[0], seed=3)
    result = otdr.compare(missing, ch)
    assert [p.kind for p in result.problems] == ["missing"]
    assert result.matches[0].measured is None and result.matches[0].loss_db is None


def test_a_missing_splice_is_a_warning():
    ch = link(1200)
    t = otdr.synthetic(ch, 1310, 10, omit=[1], seed=3)
    result = otdr.compare(t, ch)
    assert result.passes
    assert [(p.kind, p.severity) for p in result.problems] == [("missing", "warning")]


def test_long_fiber_no_end_and_attenuation():
    ch = link(1200)
    long = otdr.synthetic(ch, 1310, 10, length_m=1300.0, seed=4)
    assert "long-fiber" in [p.kind for p in otdr.compare(long, ch).problems]
    lossy = otdr.synthetic(ch, 1310, 10, attenuation_fraction=2.0, seed=4)
    assert "attenuation" in [p.kind for p in otdr.compare(lossy, ch).problems]


def test_the_result_reads_as_lines_and_as_json():
    case = _case("short-fiber", 1550)
    result = otdr.compare(case.trace(), case.channel)
    lines = result.lines()
    assert lines[0].startswith("OTDR acceptance at 1550 nm: FAIL (fiber 1,505.0 m")
    assert any("error: the fiber ends at 1,505.0 m" in line for line in lines)
    data = json.loads(json.dumps(result.to_dict()))
    assert data["passes"] is False
    assert data["problems"][0]["kind"] == "short-fiber"
    assert len(data["matches"]) == len(result.matches)


def test_traces_that_do_not_suit_are_refused():
    case = _case("", 1310)
    t = case.trace()
    with pytest.raises(otdr.OtdrError, match="second wavelength"):
        otdr.compare(t, case.channel, other=t)
    with pytest.raises(otdr.OtdrError, match="b_to_a is at 1550"):
        otdr.compare(t, case.channel, b_to_a=_case("", 1550).trace())
    with pytest.raises(otdr.OtdrError, match="no wavelength"):
        otdr.compare(dataclasses.replace(t, wavelength_nm=None), case.channel)
    with pytest.raises(otdr.OtdrError, match="no end of fiber"):
        otdr.compare(t, case.channel, b_to_a=dataclasses.replace(t, events=t.events[:-1]))
    no_fiber = Channel((Equipment("A", "lc"), Equipment("B", "lc")))
    with pytest.raises(otdr.OtdrError, match="no optical fiber"):
        otdr.compare(t, no_fiber)


def test_an_event_seen_without_its_own_loss_is_not_missing():
    case = _case("", 1310)
    t = case.trace()
    events = list(t.events)
    events[-2] = dataclasses.replace(events[-2], loss_db=None)  # grouped with the end
    result = otdr.compare(dataclasses.replace(t, events=tuple(events)), case.channel)
    assert result.passes and result.problems == ()
    assert "(LC adapter): seen, loss not measured" in result.lines()[-1]
