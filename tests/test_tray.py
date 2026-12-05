import math

import pytest

from ictdesigntools.cabling.cables import FillError, parse_cables
from ictdesigntools.pathways.tray import (
    DEPTH_CAP,
    STANDARDS,
    TRAY_WIDTHS,
    calculate,
    parse_input,
    parse_size,
)


def area(od, count):
    return count * math.pi / 4 * od**2


class TestRules:
    def test_nec_limits_by_tray_type(self):
        nec = STANDARDS["nec"]
        assert nec.max_fraction("ladder") == 0.50
        assert nec.max_fraction("basket") == 0.50
        assert nec.max_fraction("solid") == 0.40
        assert nec.target is None

    def test_tia_is_50_percent_with_25_percent_target_for_every_tray(self):
        tia = STANDARDS["tia"]
        assert {tia.max_fraction(t) for t in ("ladder", "basket", "solid")} == {0.50}
        assert tia.target == 0.25


class TestCalculate:
    def test_ladder_fill(self):
        r = calculate("nec", "ladder", "12x4", parse_cables("cat6:40/cat6a:10"))
        assert r.tray_area == 48.0
        assert r.total_count == 50
        assert r.total_area == pytest.approx(area(0.23, 40) + area(0.30, 10))
        assert r.fill_pct == pytest.approx(r.total_area / 48 * 100)
        assert r.limit_pct == 50 and r.passes
        assert r.target_pct is None and r.within_target is None
        assert r.max_area == pytest.approx(24.0)
        assert r.remaining_area == pytest.approx(24.0 - r.total_area)

    def test_solid_bottom_limit_is_40_percent(self):
        assert calculate("nec", "solid", "12x4", parse_cables("cat6:1")).limit_pct == 40
        # ~45% fill: fine for a ladder tray, over the limit for solid bottom.
        lines = parse_cables("cat6a:300")  # 21.2 sq in in 48 sq in
        assert calculate("nec", "ladder", "12x4", lines).passes
        assert not calculate("nec", "solid", "12x4", lines).passes

    def test_depth_is_capped_at_six_inches(self):
        deep = calculate("nec", "ladder", "12x8", parse_cables("cat6:10"))
        assert DEPTH_CAP == 6
        assert deep.tray_area == 72.0  # 12 x 6, not 12 x 8
        assert deep.depth_capped and deep.calc_depth == 6
        six = calculate("nec", "ladder", "12x6", parse_cables("cat6:10"))
        assert six.tray_area == 72.0 and not six.depth_capped

    def test_tia_initial_target(self):
        lines = parse_cables("cat6a:150")  # 10.6 sq in
        low = calculate("tia", "ladder", "12x4", lines)  # 22% of 48 sq in
        assert low.passes and low.within_target and low.target_pct == 25
        high = calculate("tia", "ladder", "9x4", lines)  # 29% of 36 sq in
        assert high.passes and not high.within_target
        over = calculate("tia", "ladder", "6x3", lines)  # 59% of 18 sq in
        assert not over.passes and not over.within_target

    def test_tia_ignores_the_solid_bottom_reduction(self):
        lines = parse_cables("cat6a:300")  # 44% of a 12 x 4
        assert calculate("tia", "solid", "12x4", lines).passes

    def test_narrowest_passing_width(self):
        r = calculate("nec", "ladder", "6x4", parse_cables("cat6a:300"))
        assert not r.passes
        assert r.min_width == "12"  # 9 in gives 36 sq in x 50% = 18 < 21.2; 12 in gives 24
        assert r.smallest_value == '12" wide'

    def test_no_width_is_enough(self):
        r = calculate("nec", "ladder", "6x3", parse_cables("cat6a:1000"))
        assert r.min_width is None
        assert str(TRAY_WIDTHS[-1]) in r.smallest_value

    @pytest.mark.parametrize("size", ["12", "12x", "x4", "99x4", "12x9", "12x4x1", ""])
    def test_bad_size(self, size):
        with pytest.raises(FillError):
            parse_size(size)

    def test_bad_inputs(self):
        lines = parse_cables("cat6:1")
        with pytest.raises(FillError):
            calculate("ul", "ladder", "12x4", lines)
        with pytest.raises(FillError):
            calculate("nec", "ventilated", "12x4", lines)
        with pytest.raises(FillError):
            calculate("nec", "ladder", "12x4", [])

    def test_size_parsing_is_case_insensitive(self):
        assert parse_size("12X4") == ("12", "4")


class TestLoad:
    def test_cable_load_against_default_rating(self):
        r = calculate("nec", "ladder", "12x4", parse_cables("cat6:100/cat6a:50"))
        assert r.cable_weight == pytest.approx(100 * 0.026 + 50 * 0.04)
        assert r.load_rating == 50 and r.load_default and ("12A" in r.load_basis)
        assert r.load_passes and r.load_pct == pytest.approx(r.cable_weight / 50 * 100)

    def test_default_rating_follows_tray_type(self):
        lines = parse_cables("cat6:1")
        assert calculate("nec", "basket", "12x4", lines).load_rating == 30
        assert calculate("nec", "solid", "12x4", lines).load_rating == 50

    def test_given_rating_and_weights_override_defaults(self):
        r = calculate("nec", "ladder", "12x4", parse_cables("cat6:100:w=0.1"), load=8)
        assert r.cable_weight == pytest.approx(10)
        assert (r.load_rating, r.load_default, r.load_passes) == (8, False, False)

    def test_custom_cables_without_weight_are_counted_out(self):
        r = calculate("nec", "ladder", "12x4", parse_cables("0.3:4/0.3:2:w=0.05/cat6:10"))
        assert r.unweighted_count == 4
        assert r.cable_weight == pytest.approx(0.1 + 0.26)

    def test_load_segment_round_trips(self):
        inp = parse_input("load:75/lane:4/cat6:10/lane:rest/cat6a:5:w=0.05")
        assert inp.load == 75
        assert inp.spec == "load:75/lane:4/cat6:10/lane:rest/cat6a:5:w=0.05"
        assert parse_input("cat6:3").load is None

    @pytest.mark.parametrize("spec", ["load:0/cat6:1", "load:x/cat6:1", "load:5000/cat6:1"])
    def test_bad_load_rejected(self, spec):
        with pytest.raises(FillError):
            parse_input(spec)
