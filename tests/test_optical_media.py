import pytest

from ictdesigntools.optical import media
from ictdesigntools.optical.budget import LossInput, OpticalError, calculate_loss
from ictdesigntools.optical.media import FiberError, fiber


def test_names_are_read_any_common_way():
    assert fiber("G.652.D") is fiber("g652d") is fiber("ITU-T G.652.D")
    assert fiber("om4").name == "OM4"
    with pytest.raises(FiberError, match="not a known"):
        fiber("G.999")


def test_every_category_loads_with_its_mode():
    single = media.fibers("single")
    multi = media.fibers("multi")
    assert len(single) + len(multi) == len(media.fibers())
    assert all(f.single_mode and f.cutoff_nm and f.mfd_um for f in single)
    assert all(not f.single_mode and f.core_um for f in multi)
    assert all(f.pmdq_ps_per_sqrt_km for f in single)


def test_attenuation_takes_the_narrowest_range():
    f = fiber("G.652.D")
    assert f.attenuation_db_per_km(1310) == 0.40
    assert f.attenuation_db_per_km(1550) == 0.30  # 1530-1565 inside 1310-1625
    assert f.attenuation_db_per_km(1625) == 0.40
    with pytest.raises(FiberError, match="no attenuation at 850"):
        f.attenuation_db_per_km(850)
    assert fiber("OM3").attenuation_db_per_km(850) == 3.0
    assert fiber("G.654.E").attenuation_db_per_km(1600) == 0.25


def test_bounding_curves_meet_where_ranges_join():
    for f in media.fibers("single"):
        for points in (f.d_min, f.d_max):
            xs = [x for x, _ in points]
            assert xs == sorted(xs), f.slug
        for nm in (1460, 1530, 1550, 1565, 1625):
            found = f.dispersion_ps_per_nm_km(nm)
            if found:
                assert found[0] <= found[1], (f.slug, nm)


def test_dispersion_from_curves_and_from_the_slope_model():
    assert fiber("G.656").dispersion_ps_per_nm_km(1550) == pytest.approx((3.6, 9.28))
    assert fiber("G.656").dispersion_ps_per_nm_km(1505) == pytest.approx((2.3, 6.94))
    assert fiber("G.652.D").dispersion_ps_per_nm_km(1550) == (13.3, 18.6)
    # Below the curves, G.652.D falls back on S0max/4 (λ - λ0⁴/λ³) over λ0 = 1300 to 1324 nm.
    lo, hi = fiber("G.652.D").dispersion_ps_per_nm_km(1310)
    assert lo == pytest.approx(0.092 / 4 * (1310 - 1324**4 / 1310**3))
    assert hi == pytest.approx(0.092 / 4 * (1310 - 1300**4 / 1310**3))
    assert lo < 0 < hi
    assert fiber("G.654.B").dispersion_ps_per_nm_km(1550) == (0.0, 22.0)
    assert fiber("G.654.B").dispersion_ps_per_nm_km(1310) is None
    assert fiber("G.653.B").max_dispersion_ps_per_nm_km(1460) == pytest.approx(9.025)


def test_pmd_grows_with_the_square_root_of_length():
    assert fiber("G.652.D").pmd_ps(100) == pytest.approx(2.0)
    assert fiber("G.652.D").pmd_ps(400) == pytest.approx(4.0)
    with pytest.raises(FiberError):
        fiber("G.652.D").pmd_ps(-1)


def test_bend_limits_and_categories_for_a_radius():
    assert fiber("G.657.A1").min_bend_radius_mm == 10
    assert fiber("G.657.A2").min_bend_radius_mm == 7.5
    assert {b.max_db for b in fiber("G.657.A2").bend_limits(8)} == {0.5, 1.0}
    assert fiber("G.657.A2").bend_limits(5) == ()
    assert [f.slug for f in media.for_bend_radius(7.5)] == ["g657a2", "g657b3"]
    assert [f.slug for f in media.for_bend_radius(5)] == ["g657b3"]


def test_loss_budget_takes_a_fiber_category():
    r = calculate_loss(LossInput(1550, length_km=10, fiber="G.654.E"))
    assert r.attenuation_db_per_km == 0.23
    assert r.items[0].loss_db == pytest.approx(2.3)
    # An explicit coefficient still wins.
    r = calculate_loss(LossInput(1550, length_km=10, fiber="G.652.D", attenuation_db_per_km=0.2))
    assert r.attenuation_db_per_km == 0.2
    with pytest.raises(OpticalError, match="no attenuation at 1310"):
        LossInput(1310, length_km=10, fiber="G.654.E")
    with pytest.raises(OpticalError, match="not a known"):
        LossInput(1310, length_km=10, fiber="nope")


def test_cabling_design_maxima():
    from ictdesigntools.optical.media import cabling_attenuation_db_per_km

    assert cabling_attenuation_db_per_km("smf", 1310) == 1.0
    assert cabling_attenuation_db_per_km("smf-osp", 1550) == 0.5
    assert cabling_attenuation_db_per_km("mmf", 1310) == 1.5  # nearest tabulated: 1300 nm
    with pytest.raises(FiberError):
        cabling_attenuation_db_per_km("coax", 1310)


def test_iec_names_current_and_former():
    assert fiber("B-652.D") is fiber("B1.3") is fiber("g652d")
    assert fiber("A1-OM3") is fiber("A1a.2") is fiber("om3")
    assert fiber("B6_b3").name == "ITU-T G.657.B3"
    assert fiber("G.654.E").iec_former == ""
    assert fiber("G.651.1").iec == ""
    named = [f for f in media.fibers() if f.iec]
    assert len(named) == len(media.fibers()) - 1
    assert all(f.iec_source for f in named)
    # No name of one category is also a name of another.
    keys = [
        k
        for f in media.fibers()
        for k in {media._key(n) for n in (f.slug, f.name, f.iec, f.iec_former) if n}
    ]
    assert len(keys) == len(set(keys))
