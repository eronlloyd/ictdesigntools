import pytest

from ictdesigntools.optical.grid import (
    BANDS,
    GridError,
    Slot,
    band,
    channel_number,
    check_plan,
    cwdm_channel,
    cwdm_channels,
    fixed_grid,
    fixed_slot,
    frequency_thz,
    frequency_thz_at,
    slot_at,
    spacing_nm,
    wavelength_nm,
)


def test_fixed_grid_is_anchored_at_193_1():
    assert frequency_thz(0, 50) == pytest.approx(193.1)
    assert frequency_thz(3, 12.5) == pytest.approx(193.1375)
    assert channel_number(192.95, 50) == -3
    with pytest.raises(GridError):
        channel_number(192.95, 100)
    with pytest.raises(GridError):
        frequency_thz(0, 200)


def test_frequency_and_wavelength_round_trip():
    assert wavelength_nm(193.1) == pytest.approx(1552.524, abs=1e-3)
    assert frequency_thz_at(wavelength_nm(195.0)) == pytest.approx(195.0)
    assert spacing_nm(100) == pytest.approx(0.80, abs=0.01)


def test_fixed_grid_fits_inside_the_band():
    c100 = fixed_grid(100, "C")
    lo, hi = frequency_thz_at(BANDS["C"][1]), frequency_thz_at(BANDS["C"][0])
    assert all(lo <= f - 0.05 and f + 0.05 <= hi for f in c100)
    assert c100 == tuple(sorted(c100))
    assert len(c100) == 42 and len(fixed_grid(50, "C")) == 87
    assert fixed_grid(100, lower_thz=193.0, upper_thz=193.3) == pytest.approx((193.1, 193.2))


def test_flex_slots():
    s = slot_at(193.1, 37.5)
    assert s == Slot(0, 3)
    assert s.width_ghz == 37.5
    assert s.upper_thz - s.lower_thz == pytest.approx(0.0375)
    assert fixed_slot(1, 50) == Slot(8, 4)
    with pytest.raises(GridError):
        slot_at(193.103, 50)
    with pytest.raises(GridError):
        slot_at(193.1, 40)
    with pytest.raises(GridError):
        Slot(0, 0)


def test_overlap_and_plan_checks():
    a, b = Slot(0, 4), Slot(8, 4)  # 50 GHz slots touching at 193.125 THz
    assert not a.overlaps(b)
    assert a.overlaps(Slot(7, 4))
    assert check_plan([a, b]) == []
    wide = Slot(0, 12)  # 150 GHz overlaps both neighbours
    problems = check_plan([Slot(-8, 4), Slot(8, 4), wide])
    assert sum("overlap" in p for p in problems) == 2
    edge = Slot(-250, 4)  # 191.5375 THz, below the C band
    assert any("outside the C band" in p for p in check_plan([edge]))


def test_cwdm_grid():
    ch = cwdm_channels()
    assert len(ch) == 18 and ch[0] == 1271 and ch[-1] == 1611
    assert cwdm_channel(1547.5) == 1551
    with pytest.raises(GridError):
        cwdm_channel(1630)


def test_bands():
    assert band(1310) == "O"
    assert band(1530) == "C"
    assert band(1565) == "L"
    with pytest.raises(GridError):
        band(1700)
