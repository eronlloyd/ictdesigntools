"""Drawing OTDR traces, from synthetic ``Trace`` values only: no trace files and no field table."""

import random
from array import array

import pytest

from ictdesigntools.cabling.assemblies import End
from ictdesigntools.cabling.channels import Bulk, Channel, Equipment, Part
from ictdesigntools.draw import Circle, Line, Polygon, Polyline, Text, to_svg
from ictdesigntools.optical.otdr import Event, Trace
from ictdesigntools.optical.otdr.draw import (
    FAIL,
    EventCheck,
    Limits,
    OtdrDrawError,
    check,
    plot,
    trace_drawing,
)

SCALE_DB = 0.001  # dB per count


def synthetic(*, spacing_m=1.0, end_m=8000.0, tail_m=2000.0, slope_db_per_km=0.35,
              events=((2000.0, 0.10, None), (5000.0, 0.60, -40.0)), rising=True, seed=1,
              noise_db=0.02):  # fmt: skip
    """A seeded trace: backscatter with a slope, step losses, Fresnel peaks at reflective
    events and the end, then the noise floor. ``rising`` stores it as loss growing with
    distance; otherwise as a level falling with it."""
    r = random.Random(seed)
    n = int((end_m + tail_m) / spacing_m)
    reflective = [(p, -8.0) for p, _, refl in events if refl is not None] + [(end_m, -12.0)]
    samples = array("H")
    for i in range(n):
        m = i * spacing_m
        if m > end_m + 20:
            loss = 30.0 + r.gauss(0, 1.0)
        else:
            loss = 5.0 + slope_db_per_km * m / 1000 + sum(db for p, db, _ in events if m > p)
            loss += sum(peak for p, peak in reflective if 0 <= m - p < 10)
            loss += r.gauss(0, noise_db)
        level = loss if rising else 40.0 - loss
        samples.append(max(0, min(65535, round(level / SCALE_DB))))
    evs = tuple(
        Event(
            i + 1,
            p,
            "connection" if refl is not None else "splice",
            loss_db=db,
            reflectance_db=refl,
            slope_db_per_km=slope_db_per_km,
        )  # fmt: skip
        for i, (p, db, refl) in enumerate(events)
    ) + (Event(len(events) + 1, end_m, "end", reflectance_db=-25.0),)
    total = slope_db_per_km * end_m / 1000 + sum(db for _, db, _ in events)
    return Trace(2, wavelength_nm=1310.0, pulse_width_ns=30.0, sample_spacing_m=spacing_m,
                 group_index=1.4677, span_m=end_m, total_loss_db=round(total, 3), orl_db=38.5,
                 sample_scale_db=SCALE_DB, events=evs, samples=samples)  # fmt: skip


def metas(d, kind="otdr-event"):
    return {it.meta.id: dict(it.meta.data) for it in d.items
            if getattr(it, "meta", None) and it.meta.kind == kind}  # fmt: skip


def texts(d):
    return [it.text for it in d.items if isinstance(it, Text)]


def curves(d):
    return [it for it in d.items if isinstance(it, Polyline)]


def test_drawing_has_the_curve_markers_header_and_table():
    t = synthetic()
    d = trace_drawing(t)
    assert d.title == "OTDR trace, 1310 nm, 30 ns pulse"
    assert "span 8.000 km" in d.desc and "ORL 38.5 dB" in d.desc
    (curve,) = curves(d)
    assert len(curve.points) <= 2 * 1200  # thinned from 10,000 samples
    assert set(metas(d)) == {"event-1", "event-2", "event-3"}
    assert metas(d)["event-2"]["position_m"] == "5000.0"
    words = texts(d)
    assert {"Events", "Loss dB", "Refl. dB", "dB/km", "5.000", "0.60", "-40.0"} <= set(words)
    assert "Result" not in words  # no limits, no result column
    # Reflective events are triangles; non-reflective ones circles.
    assert sum(isinstance(it, Polygon) for it in d.items) == 2
    assert to_svg(d).startswith("<svg")


def test_thinning_keeps_a_one_sample_reflection():
    t = synthetic(events=())
    spike = array("H", t.samples)
    spike[3000] = 0  # a one-sample peak in the level (a dip in the stored loss)
    t2 = Trace(2, sample_spacing_m=1.0, sample_scale_db=SCALE_DB, samples=spike,
               events=t.events)  # fmt: skip
    (curve,) = curves(trace_drawing(t2, table=False))
    assert len(curve.points) < len(spike)
    assert min(y for _, y in curve.points) == min(y for _, y in curves(trace_drawing(t2))[0].points)
    top = min(y for _, y in curve.points)  # y is down: the highest level
    assert any(y == top for _, y in curve.points)
    peak_x = next(x for x, y in curve.points if y == top)
    d = trace_drawing(t2, table=False)
    frame = next(it for it in d.items if getattr(it, "style", "") == "frame")
    assert peak_x == pytest.approx(frame.x + 3000 / 10000 * frame.w, abs=0.5)


@pytest.mark.parametrize("rising", [True, False])
def test_the_curve_falls_whichever_way_the_samples_are_stored(rising):
    (curve,) = curves(trace_drawing(synthetic(rising=rising), table=False))
    start = [y for x, y in curve.points[50:100]]
    later = [y for x, y in curve.points[600:650]]
    assert sum(later) / len(later) > sum(start) / len(start)  # y is down: lower on the page


def test_descending_overrides_the_guess():
    t = synthetic(rising=True)
    (guessed,) = curves(trace_drawing(t, table=False))
    (forced,) = curves(trace_drawing(t, table=False, descending=True))
    assert guessed.points[100][1] != forced.points[100][1]


def test_reversed_overlay_lines_up_with_the_a_end():
    a = synthetic()
    b = synthetic(events=((3000.0, 0.55, -42.0), (6000.0, 0.12, None)), seed=2)
    d = trace_drawing(a, overlay=b, reverse_overlay=True)
    m = metas(d)
    assert m["overlay-event-1"]["position_m"] == "5000.0"  # 8000 - 3000
    assert m["overlay-event-2"]["position_m"] == "2000.0"
    assert m["overlay-event-3"]["position_m"] == "0.0"
    assert {"A to B", "B to A", "A to B events", "B to A events"} <= set(texts(d))
    assert [c.style for c in curves(d)] == ["trace", "overlay"]


def test_before_and_after_overlay_keeps_distances():
    before, after = synthetic(), synthetic(seed=3)
    d = trace_drawing(before, overlay=after, labels=("Before", "After"))
    assert metas(d)["overlay-event-2"]["position_m"] == "5000.0"
    assert "After events" in texts(d)


def test_check_against_limits():
    t = synthetic()
    cks = check(t, Limits(event_loss_db=0.3, reflective_loss_db=0.5, reflectance_db=-45.0))
    assert [c.passed for c in cks] == [True, False, None]  # the end is not checked
    assert cks[1].reasons == ("loss 0.60 dB is over 0.50 dB",
                              "reflectance -40.00 dB is over -45.00 dB")  # fmt: skip
    assert isinstance(cks[0], EventCheck)
    assert check(t, Limits(), end_event=False)[2].passed is None  # nothing to check
    assert check(t, Limits(reflectance_db=-20.0), end_event=False)[2].passed is True


def test_events_without_values_are_not_checked():
    t = Trace(2, events=(Event(1, 100.0), Event(2, 200.0, loss_db=float("inf")), Event(3, 300.0)))
    assert [c.passed for c in check(t, Limits(event_loss_db=0.1))] == [None, None, None]
    d = trace_drawing(t, limits=Limits(event_loss_db=0.1))
    assert texts(d).count("–") >= 6  # dashes for the values the trace doesn't give


def test_failures_are_drawn_and_summarized():
    t = synthetic()
    d = trace_drawing(t, limits=Limits(event_loss_db=0.3, reflective_loss_db=0.5,
                                       total_loss_db=3.0))  # fmt: skip
    words = texts(d)
    verdict = next(w for w in words if w.startswith(("PASS", "FAIL")))
    assert verdict == "FAIL: 1 of 2 events fail; total loss 3.50 dB fails (3.00 dB)."
    assert any(isinstance(it, Line) and it.style == "fail-marker" for it in d.items)
    assert metas(d)["event-2"]["result"] == "fail"
    assert "fail: loss 0.60 dB is over 0.50 dB" in words
    ok = trace_drawing(t, limits=Limits(event_loss_db=1.0, reflective_loss_db=1.0))
    assert "PASS: 2 events pass." in texts(ok)


def test_overlay_failures_are_checked_too():
    a, b = synthetic(), synthetic(events=((3000.0, 0.9, -42.0),), seed=2)
    d = trace_drawing(a, overlay=b, reverse_overlay=True, limits=Limits(reflective_loss_db=0.75))
    verdict = next(w for w in texts(d) if w.startswith(("PASS", "FAIL")))
    assert verdict == "FAIL: A to B: 1 events pass. B to A: 1 of 1 events fail."


@pytest.mark.parametrize(
    "kwargs",
    [{"event_loss_db": -0.1}, {"total_loss_db": float("nan")}, {"reflectance_db": 35.0}],
)
def test_limits_reject_bad_values(kwargs):
    with pytest.raises(OtdrDrawError):
        Limits(**kwargs)


def test_window_zooms_in():
    t = synthetic()
    d = trace_drawing(t, window_m=(4500.0, 5500.0), table=False)
    assert set(metas(d)) == {"event-2"}
    (curve,) = curves(d)
    frame = next(it for it in d.items if getattr(it, "style", "") == "frame")
    xs = [x for x, _ in curve.points]
    assert min(xs) == pytest.approx(frame.x) and max(xs) == pytest.approx(frame.x + frame.w)
    assert len(curve.points) > 900  # thinned within the window, not before it
    with pytest.raises(OtdrDrawError, match="window_m"):
        trace_drawing(t, window_m=(5000.0, 5000.0))


def test_events_only_trace_and_empty_trace():
    t = Trace(2, events=(Event(1, 1500.0, "splice", loss_db=0.05), Event(2, 4000.0, "end")))
    d = trace_drawing(t)
    assert not curves(d) and set(metas(d)) == {"event-1", "event-2"}
    with pytest.raises(OtdrDrawError, match="samples=True"):
        trace_drawing(Trace(2))
    with pytest.raises(OtdrDrawError, match="width_mm"):
        trace_drawing(t, width_mm=0)
    bare = Trace(2, sample_spacing_m=1.0, sample_scale_db=SCALE_DB,
                 samples=array("H", range(500)))  # fmt: skip
    assert "The trace has no events." in texts(trace_drawing(bare))


def test_expected_events_from_the_design():
    from ictdesigntools.optical.testing import Event as Expected

    expected = [Expected(2000.0, 1, "splice", "Splice 1", 0.3),
                Expected(5000.0, 3, "connection", "Panel B", 0.75, -35.0)]  # fmt: skip
    d = trace_drawing(synthetic(), expected=expected)
    marks = metas(d, "otdr-expected")
    assert [v["position_m"] for v in marks.values()] == ["2000.0", "5000.0"]
    assert "design" in texts(d)
    assert sum(isinstance(it, Circle) and it.style == "expected" for it in d.items) == 2


def test_expected_events_from_a_channel():
    from ictdesigntools.optical.testing import otdr_events

    ch = Channel((Equipment("ODF A", "lc"), Bulk("Pigtail", "smf-os2", 2, a=End("lc")),
                  Part("fusion-splice-40"), Bulk("Feeder", "smf-os2", 5000),
                  Part("fusion-splice-40"), Bulk("Pigtail", "smf-os2", 2, b=End("lc")),
                  Equipment("ODF B", "lc")))  # fmt: skip
    d = trace_drawing(synthetic(), expected=otdr_events(ch, 1310))
    assert [v["position_m"] for v in metas(d, "otdr-expected").values()] == ["2.0", "5002.0"]


def test_svg_pdf_and_dxf_output():
    from ictdesigntools.draw.dxf import to_dxf
    from ictdesigntools.draw.pdf import pdf_file

    d = trace_drawing(synthetic(), limits=Limits(reflective_loss_db=0.5))
    svg = to_svg(d, interactive=True)
    assert 'data-id="event-2"' in svg and FAIL in svg
    assert pdf_file(d).startswith(b"%PDF")
    assert b"LWPOLYLINE" in to_dxf(d) or b"POLYLINE" in to_dxf(d)


def test_plot_on_matplotlib(tmp_path):
    mpl = pytest.importorskip("matplotlib")
    mpl.use("Agg")
    a = synthetic()
    b = synthetic(events=((3000.0, 0.9, -42.0),), seed=2)
    ax = plot(a, overlay=b, reverse_overlay=True, limits=Limits(reflective_loss_db=0.75),
              window_m=(1000.0, 7000.0))  # fmt: skip
    assert [ln.get_label() for ln in ax.get_lines() if ln.get_label()[0] != "_"] == [
        "A to B", "B to A"]  # fmt: skip
    assert ax.get_xlim() == (1.0, 7.0)
    assert any(t.get_text().startswith("FAIL") for t in ax.texts)
    out = tmp_path / "trace.png"
    ax.figure.savefig(out)
    assert out.read_bytes().startswith(b"\x89PNG")
