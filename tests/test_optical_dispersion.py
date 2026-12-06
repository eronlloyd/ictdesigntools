import pytest

from ictdesigntools.optical.dispersion import (
    DispersionError,
    Span,
    check,
    chromatic_dispersion,
    pmd_ps,
)


def test_cd_adds_linearly_with_compensation():
    link = [Span("G.652.D", 80, compensation_ps_per_nm=-1300)]
    cd = chromatic_dispersion(link, 1550)
    assert (cd.min_ps_per_nm, cd.max_ps_per_nm) == pytest.approx(
        (13.3 * 80 - 1300, 18.6 * 80 - 1300)
    )
    assert cd.worst_ps_per_nm == pytest.approx(13.3 * 80 - 1300)


def test_mixed_spans_and_either_sign():
    link = [Span("G.656", 50), Span("G.655.C", 10)]
    cd = chromatic_dispersion(link, 1550)
    assert cd.min_ps_per_nm == pytest.approx(3.6 * 50 - 10.0 * 10)
    assert cd.max_ps_per_nm == pytest.approx(9.28 * 50 + 10.0 * 10)


def test_pmd_adds_in_quadrature():
    assert pmd_ps([Span("G.652.D", 100)]) == pytest.approx(2.0)
    two = pmd_ps([Span("G.652.D", 100), Span("G.653.A", 100)])
    assert two == pytest.approx((0.2**2 * 100 + 0.5**2 * 100) ** 0.5)


def test_check_against_tolerances():
    link = [Span("G.652.D", 80)]
    ok = check(link, 1550, cd_tolerance_ps_per_nm=1600, pmd_tolerance_ps=5)
    assert ok.passes and ok.cd_margin_ps_per_nm == pytest.approx(1600 - 18.6 * 80)
    bad = check(link, 1550, cd_tolerance_ps_per_nm=(-400, 800))
    assert bad.cd_passes is False and not bad.passes and bad.pmd_passes is None
    assert check(link, 1550, pmd_tolerance_ps=1).pmd_passes is False
    with pytest.raises(DispersionError):
        check(link, 1550, cd_tolerance_ps_per_nm=(10, -10))


def test_errors():
    with pytest.raises(DispersionError, match="not a known"):
        Span("nope", 1)
    with pytest.raises(DispersionError, match="negative"):
        Span("G.652.D", -1)
    with pytest.raises(DispersionError, match="no dispersion limit"):
        chromatic_dispersion([Span("G.654.B", 10)], 1310)
