import math

import pytest

from ictdesigntools.cabling.cables import FillError
from ictdesigntools.pathways.ductbank import (
    DEFAULT_INPUT,
    calculate,
    form_values,
    parse_input,
)

TWO_BY_THREE = "4,4,4/4,4,4/rebar:perimeter:4:12:2/ties:3:24"


class TestParse:
    def test_round_trip_and_defaults_left_out(self):
        inp = parse_input("pvc40", f"{TWO_BY_THREE}/spacing:3/cover:4")
        assert inp.rows == (("4", "4", "4"), ("4", "4", "4"))
        assert inp.cover == 4 and inp.spacing == 3
        assert inp.spec == "4,4,4/4,4,4/cover:4/rebar:perimeter:4:12:2/ties:3:24"

    def test_short_rows_padded_and_sizes_normalised(self):
        inp = parse_input("eb20", "6,4.0/2")
        assert inp.rows == (("6", "4"), ("2", "-"))

    @pytest.mark.parametrize(
        "duct,spec",
        [("steel", "4"), ("pvc40", ""), ("pvc40", "-,-"), ("pvc40", "7"), ("pvc40", "4/spacing:0"),
         ("pvc40", "4/cover:x"), ("pvc40", "4/rebar:mesh"), ("pvc40", "4/rebar:corners:9"),
         ("pvc40", "4/ties:3"), ("pvc40", "4/bogus:1"), ("pvc40", "/".join(["4"] * 9)),
         ("pvc40", ",".join(["4"] * 9))],
    )  # fmt: skip
    def test_invalid(self, duct, spec):
        with pytest.raises(FillError):
            parse_input(duct, spec)


class TestGeometry:
    def test_envelope_and_concrete(self):
        r = calculate(parse_input("pvc40", "4,4,4/4,4,4"))
        assert r.width == pytest.approx(3 * 4.5 + 2 * 3 + 2 * 3)
        assert r.height == pytest.approx(2 * 4.5 + 3 + 2 * 3)
        net = r.width * r.height - 6 * math.pi / 4 * 4.5**2
        assert r.concrete_area == pytest.approx(net)
        assert r.concrete_cy == pytest.approx(net / 144 * 100 / 27)
        assert r.bars == [] and r.passes

    def test_mixed_sizes_take_the_largest_in_each_row_and_column(self):
        r = calculate(parse_input("pvc40", "6,2/2,2"))
        assert r.column_widths == [6.625, 2.375] and r.row_heights == [6.625, 2.375]
        a1, b2 = r.ducts[0], r.ducts[-1]
        assert (a1.cx, a1.cy) == (3 + 6.625 / 2, 3 + 6.625 / 2)
        assert b2.cx == pytest.approx(3 + 6.625 + 3 + 2.375 / 2)

    def test_empty_column_takes_no_room(self):
        assert (
            calculate(parse_input("pvc40", "4,-,4")).width
            == calculate(parse_input("pvc40", "4,4")).width
        )

    def test_perimeter_bars_sit_in_the_gaps(self):
        r = calculate(parse_input("pvc40", TWO_BY_THREE))
        assert len(r.bars) == 10 and r.passes
        top = sorted(b.x for b in r.bars if b.y == r.bars[0].y)
        assert top[1] == pytest.approx(3 + 4.5 + 1.5)  # centre of the first gap
        assert r.bar_weight == pytest.approx(10 * 100 * 0.668)
        assert r.tie_count == 51

    def test_corner_bars_and_clashes(self):
        assert len(calculate(parse_input("pvc40", "4,4/rebar:corners")).bars) == 4
        tight = calculate(parse_input("pvc40", "4/cover:1/rebar:corners:6:12:0.75"))
        assert tight.clashes == ["A1"] and not tight.passes

    def test_wide_gaps_are_flagged(self):
        r = calculate(parse_input("pvc40", "6,6/rebar:perimeter:4:6"))
        assert not r.spacing_ok and not r.passes


class TestForm:
    def test_form_values_round_trip(self):
        values = form_values(DEFAULT_INPUT)
        assert values["grid"] == [["4", "4", "4"], ["4", "4", "4"]] and values["tie"] == "3"


class TestBurialAndFill:
    def test_depth_check(self):
        shallow = calculate(parse_input("pvc40", "4,4/depth:18"))
        assert not shallow.passes and "Shallower than the 24 in minimum" in shallow.issues
        ok = calculate(parse_input("pvc40", "4,4/depth:18/mindepth:18"))
        assert ok.passes and ok.trench_depth == pytest.approx(18 + ok.height)

    def test_fill(self):
        r = calculate(parse_input("pvc40", "4,4/cables:A1:cat6:40/cables:A2:cat6:400"))
        a1, a2 = r.fills
        assert a1.passes and (not a2.passes) and (r.issues == ["Overfilled: A2"])

    def test_cables_need_a_conduit(self):
        with pytest.raises(FillError, match="no conduit at B1"):
            parse_input("pvc40", "4,4/cables:B1:cat6:4")
