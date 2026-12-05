import math

import pytest

from ictdesigntools.cabling.cables import FillError, parse_cables
from ictdesigntools.pathways.conduit import CONDUIT_TYPES, TRADE_SIZES, calculate, fill_limit

INSIDE_DIAMETERS = {
    "emt": [0.622, 0.824, 1.049, 1.380, 1.610, 2.067, 2.731, 3.356, 3.834, 4.334],
    "rmc": [0.632, 0.836, 1.063, 1.394, 1.624, 2.083, 2.489, 3.090, 3.570, 4.050],
    "pvc40": [0.602, 0.804, 1.029, 1.360, 1.590, 2.047, 2.445, 3.042, 3.521, 3.998],
    "pvc80": [0.526, 0.722, 0.936, 1.255, 1.476, 1.913, 2.290, 2.864, 3.326, 3.786],
}


@pytest.mark.parametrize("slug", CONDUIT_TYPES)
def test_table_areas_match_inside_diameters(slug):
    """Catches transcription errors: each area must equal pi/4 * ID^2 (to table rounding)."""
    for size, diameter in zip(TRADE_SIZES, INSIDE_DIAMETERS[slug], strict=True):
        expected = math.pi / 4 * diameter**2
        assert CONDUIT_TYPES[slug].areas[size] == pytest.approx(expected, abs=0.006), (slug, size)


def test_fill_limits():
    assert fill_limit(1) == 0.53
    assert fill_limit(2) == 0.31
    assert fill_limit(3) == 0.40
    assert fill_limit(100) == 0.40


class TestCalculate:
    def test_four_cat6_in_one_inch_emt(self):
        r = calculate("emt", "1", parse_cables("cat6:4"))
        assert r.conduit_area == 0.864
        assert r.total_count == 4
        assert r.total_area == pytest.approx(4 * math.pi / 4 * 0.23**2)
        assert r.fill_pct == pytest.approx(19.24, abs=0.01)
        assert r.limit_pct == 40
        assert r.passes
        assert r.min_size_label == "3/4"  # 1/2" EMT would be 55% full

    def test_over_limit_and_smallest_size(self):
        lines = parse_cables("cat6a:12")
        r = calculate("emt", "1.25", lines)
        assert not r.passes
        assert r.fill_pct == pytest.approx(56.7, abs=0.1)
        assert r.remaining_area < 0
        assert r.min_size_label == "2"
        assert calculate("emt", "2", lines).passes

    def test_two_cable_limit_is_31_percent(self):
        lines = parse_cables("0.5:2")
        assert not calculate("emt", "1", lines).passes  # 45% > 31%
        assert calculate("emt", "1.25", lines).passes  # 26% <= 31%

    def test_single_cable_limit_is_53_percent(self):
        r = calculate("emt", "0.5", parse_cables("0.38:1"))  # 0.1134 / 0.304 = 37%
        assert r.limit_pct == 53
        assert r.passes

    def test_no_size_fits(self):
        r = calculate("pvc80", "4", parse_cables("rg11:200"))
        assert not r.passes
        assert r.min_size_label is None

    def test_unknown_conduit_or_size(self):
        with pytest.raises(FillError):
            calculate("steel", "1", parse_cables("cat6:1"))
        with pytest.raises(FillError):
            calculate("emt", "7", parse_cables("cat6:1"))
