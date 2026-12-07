import pytest

from ictdesigntools.copper.transmission import (
    Span,
    TransmissionError,
    check,
    combined_cord_length_m,
    connection_loss_db,
    limits,
    weakest,
)


def test_published_limits_at_their_frequencies():
    ch = limits("Cat 6A")
    assert (ch.max_length_m, ch.max_connections, ch.max_skew_ns) == (100, 4, 50)
    assert ch.insertion_loss_db(500) == 49.3
    assert ch.psnext_db(500) == 23.2
    assert ch.psaacrf_db(500) == 23.0
    pl = limits("cat6a", "permanent-link")
    assert (pl.max_length_m, pl.max_connections, pl.max_skew_ns) == (90, 3, 44)
    assert pl.insertion_loss_db(500) == 43.8
    assert limits("Class D").next_db(100) == 30.1
    assert limits("Cat 6").delay_ns(10) == 555
    assert limits("Cat 6").at(100) == {
        "il_db": 21.3, "next_db": 39.9, "psnext_db": 37.1, "acrf_db": 23.3,
        "psacrf_db": 20.3, "return_loss_db": 12.0, "delay_ns": 548.0,
    }  # fmt: skip


def test_limits_between_frequencies_are_interpolated():
    ch = limits("Cat 6A")
    # NEXT is straight against log f between published points
    assert ch.next_db(141.42) == pytest.approx((39.9 + 34.8) / 2, abs=0.01)
    # insertion loss on a log-log scale: the geometric mean at the geometric middle
    assert ch.insertion_loss_db(316.23) == pytest.approx((33.9 * 43.7) ** 0.5, abs=0.02)
    assert limits("Cat 6A", "permanent-link").psaacrf_db(62.5) == 41.8


def test_alien_crosstalk_lines():
    # PSAACRF is 37 - 20 log(f/100) from 4 MHz up, which shows the corrected 62.5 MHz value.
    import math

    for f in (8, 10, 62.5, 100, 200, 500):
        assert limits("Cat 6A").psaacrf_db(f) == pytest.approx(
            37 - 20 * math.log10(f / 100), abs=0.1
        )


def test_limits_are_refused_outside_what_is_published():
    with pytest.raises(TransmissionError, match="1 to 250 MHz"):
        limits("Cat 6").next_db(500)
    with pytest.raises(TransmissionError, match="no PSANEXT"):
        limits("Cat 6").psanext_db(100)
    with pytest.raises(TransmissionError, match="no channel limits"):
        limits("Cat 8")
    with pytest.raises(TransmissionError, match="not a link"):
        limits("Cat 6", "segment")
    with pytest.raises(TransmissionError, match="not twisted pair"):
        limits("rg11-ccs")


def test_connection_loss():
    assert connection_loss_db("Cat 6A", 100) == 0.2
    assert connection_loss_db("Cat 5e", 100) == 0.4
    with pytest.raises(TransmissionError, match="has no loss in this library"):
        connection_loss_db("Cat 7", 100)


def test_a_full_length_channel_of_each_category_passes():
    for c in ("Cat 5e", "Cat 6", "Cat 6A"):
        r = check([Span(c, 5, cord_awg=24), Span(c, 90), Span(c, 5, cord_awg=24)])
        assert r.passes, (c, r.failures)
        assert r.length_m == 100.0
        assert r.connections == 4


def test_a_permanent_link_passes_and_rejects_cords():
    assert check([Span("Cat 6A", 90)], "permanent-link").passes
    r = check([Span("Cat 6A", 85), Span("Cat 6A", 3, cord_awg=24)], "permanent-link")
    assert "A permanent link has no cords" in r.failures[0]


def test_lengths_cords_and_connections_are_checked():
    r = check([Span("Cat 6", 92), Span("Cat 6", 12, cord_awg=24)], connections=5)
    assert r.failures[:3] == (
        "Horizontal cable is 92 m; at most 90 m.",
        "Cords total 12 m; at most 10 m.",
        "5 connections; a channel has at most 4.",
    )
    assert "Length is 104 m; at most 100 m." in r.failures
    assert not r.item("length").passes


def test_fewer_connections_leave_more_margin():
    spans = [Span("Cat 6A", 90)]
    four = check(spans).item("insertion_loss")
    two = check(spans, connections=2).item("insertion_loss")
    assert two.margin > four.margin
    with pytest.raises(TransmissionError, match="negative"):
        check(spans, connections=-1)


def test_hot_cable_and_thin_cords_use_up_the_margin():
    cool = check([Span("Cat 6A", 90), Span("Cat 6A", 10, cord_awg=24)])
    assert cool.passes
    hot = check([Span("Cat 6A", 90, temperature_c=50), Span("Cat 6A", 10, cord_awg=24)])
    assert not hot.passes
    assert hot.item("insertion_loss").mhz == 500
    thin = check([Span("Cat 6A", 90), Span("Cat 6A", 10, cord_awg=28)])
    assert not thin.passes


def test_a_channel_performs_at_its_weakest_part():
    assert weakest(["Cat 6A", "Cat 5e", "Cat 6"]).slug == "cat5e"
    r = check([Span("Cat 6A", 90), Span("Cat 5e", 5, cord_awg=24)])
    assert r.category.slug == "cat5e"
    assert r.passes
    r = check([Span("Cat 6A", 90), Span("Cat 5e", 5, cord_awg=24)], target="Cat 6A")
    assert r.failures[0].startswith("Category 5e is below Category 6A")
    with pytest.raises(TransmissionError, match="No categories"):
        weakest([])


def test_spans_are_checked():
    with pytest.raises(TransmissionError, match="negative"):
        Span("Cat 6", -1)
    with pytest.raises(TransmissionError, match="not a known"):
        Span("Cat 9", 10)
    with pytest.raises(TransmissionError, match="at least one span"):
        check([])
    with pytest.raises(TransmissionError, match="no insertion loss limit"):
        check([Span("Cat 7", 10)], target="Cat 6A")


def test_cord_length_formula():
    assert combined_cord_length_m(90) == 10.0  # (102 - 90) / 1.2
    assert combined_cord_length_m(70, 26) == pytest.approx(21.33, abs=0.01)  # (102 - 70) / 1.5
    assert combined_cord_length_m(0) == 85.0
    assert combined_cord_length_m(10) == 76.67
    with pytest.raises(TransmissionError, match="0 to 90 m"):
        combined_cord_length_m(95)
    with pytest.raises(TransmissionError, match="No cord derating"):
        combined_cord_length_m(80, 30)
