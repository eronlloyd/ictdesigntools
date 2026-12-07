import pytest

from ictdesigntools.optical import interfaces as itf
from ictdesigntools.optical.dispersion import Span
from ictdesigntools.optical.interfaces import (
    InterfaceError,
    assess,
    dgd_exceed_probability,
    interface,
)


def test_g959_rows_close_their_own_power_budget():
    for i in itf.interfaces("G.959.1"):
        budget = i.launch_min_dbm - i.sensitivity_dbm - i.path_penalty_db
        assert budget == pytest.approx(i.attenuation_db[1]), i.slug
        assert i.launch_min_dbm < i.launch_max_dbm


def test_lookup():
    assert interface("P1L1-2D2").family == "G.959.1"
    assert interface("400zr").amplified and not interface("p1l1-2d2").amplified
    with pytest.raises(InterfaceError):
        interface("nope")


def test_a_link_inside_the_code_passes():
    a = assess("p1l1-2d2", [Span("G.652.D", 60)], connections=2, splices=6)
    assert a.passes
    assert a.attenuation_db == pytest.approx(60 * 0.30 + 2 * 0.5 + 6 * 0.1)
    assert a.margin_db == pytest.approx(22 - a.attenuation_db)


def test_too_long_fails_on_loss_and_dispersion():
    a = assess("p1l1-2d2", [Span("G.652.D", 100)])
    failed = [r.what for r in a.results if not r.passes]
    assert failed == ["attenuation", "chromatic dispersion at 1530 nm",
                      "chromatic dispersion at 1565 nm"]  # fmt: skip


def test_too_short_needs_an_attenuator():
    a = assess("p1s1-2d1", [Span("G.652.D", 10)], connections=2)
    (low,) = [r for r in a.results if not r.passes]
    assert low.what == "minimum attenuation" and "attenuator" in low.note


def test_amplified_interfaces_skip_the_power_budget():
    a = assess("400zr", [Span("G.652.D", 80)])
    assert a.passes and "OSNR" in a.notes[0]
    assert next(r.what for r in a.results).startswith("chromatic dispersion")
    # 400ZR tolerates no negative dispersion.
    a = assess("400zr", [Span("G.652.D", 10, compensation_ps_per_nm=-400)])
    assert not a.passes


def test_dgd_outage_follows_the_maxwellian():
    assert dgd_exceed_probability(3, 1) == pytest.approx(4.2e-5, rel=0.01)
    assert dgd_exceed_probability(1, 0) == 0.0
    # 30 ps tolerance over a very high-PMD old fibre: mean 12 ps fails.
    link = [Span("G.657.B3", 576)]  # PMDQ 0.5: 0.5 * sqrt(576) = 12 ps
    pmd = next(r for r in assess("p1l1-2d2", link).results if r.what.startswith("PMD"))
    assert pmd.value == pytest.approx(12) and not pmd.passes


def test_needs_spans_and_covered_wavelengths():
    with pytest.raises(InterfaceError):
        assess("p1l1-2d2", [])
    with pytest.raises(InterfaceError, match="no attenuation"):
        assess("p1s1-2d1", [Span("G.654.B", 10)])
