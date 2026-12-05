import math

import pytest

from ictdesigntools.cabling.cables import CableLine, FillError
from ictdesigntools.pathways.ductbank import (
    BARS,
    DEPTH_REQUIREMENTS,
    DuctBankInput,
    Rebar,
    calculate,
)
from ictdesigntools.units import ft_to_m, in_to_mm, lb_to_kg

IN = 25.4
FOUR = 103  # metric designator of trade size 4
GRID = ((FOUR, FOUR, FOUR), (FOUR, FOUR, FOUR))
PERIMETER = Rebar("perimeter", tie="10")
HUNDRED_FT = ft_to_m(100)


def bank(rows=GRID, **kwargs):
    return calculate(DuctBankInput("pvc40", rows, **kwargs))


class TestInput:
    @pytest.mark.parametrize(
        "kwargs",
        [{"duct": "clay"}, {"rows": ()}, {"rows": ((FOUR,),) * 9}, {"rows": ((FOUR,) * 9,)},
         {"rows": ((FOUR, FOUR), (FOUR,))}, {"rows": ((100,),)}, {"rows": ((None,),)},
         {"spacing_mm": 10}, {"cover_mm": 700}, {"depth_mm": -1},
         {"cables": (("B1", (CableLine.of("cat6", 4),)),)},
         {"cables": (("A1", ()), ("A1", ()))}],
    )  # fmt: skip
    def test_invalid(self, kwargs):
        with pytest.raises(FillError):
            DuctBankInput(**{"duct": "pvc40", "rows": ((FOUR,),), **kwargs})

    @pytest.mark.parametrize(
        "kwargs",
        [{"layout": "mesh"}, {"layout": "corners", "bar": "4"}, {"layout": "none", "tie": "10"},
         {"layout": "corners", "max_spacing_mm": 10}, {"layout": "corners", "clear_cover_mm": 1}],
    )  # fmt: skip
    def test_invalid_rebar(self, kwargs):
        with pytest.raises(FillError):
            Rebar(**kwargs)

    def test_bars_are_soft_metric_with_their_imperial_size(self):
        assert BARS["13"].imperial == "4" and BARS["13"].diameter_mm == pytest.approx(12.7)


class TestLayout:
    def test_envelope_and_concrete(self):
        r = bank()
        assert r.width_mm == pytest.approx((3 * 4.5 + 2 * 3 + 2 * 3) * IN)
        assert r.height_mm == pytest.approx((2 * 4.5 + 3 + 2 * 3) * IN)
        net = r.width_mm * r.height_mm - 6 * math.pi / 4 * (4.5 * IN) ** 2
        assert r.concrete_area_mm2 == pytest.approx(net)
        assert r.concrete_m3(10) == pytest.approx(net / 1e6 * 10)
        assert r.bars == [] and r.passes and not r.checked

    def test_mixed_sizes_take_the_largest_in_each_row_and_column(self):
        r = bank(((155, 53), (53, 53)))
        assert r.column_widths_mm == pytest.approx([6.625 * IN, 2.375 * IN])
        a1, b2 = r.ducts[0], r.ducts[3]
        assert (a1.cx_mm, a1.cy_mm) == pytest.approx(((3 + 6.625 / 2) * IN,) * 2)
        assert b2.cx_mm == pytest.approx((3 + 6.625 + 3 + 2.375 / 2) * IN)
        assert a1.trade_size == "6" and r.counts == [(155, 1), (53, 3)]

    def test_empty_column_takes_no_room(self):
        assert bank(((FOUR, None, FOUR),)).width_mm == pytest.approx(bank(((FOUR, FOUR),)).width_mm)


class TestRebar:
    def test_perimeter_bars_sit_in_the_gaps(self):
        r = bank(rebar=PERIMETER)
        assert len(r.bars) == 10 and r.passes
        top = sorted(b.x_mm for b in r.bars if b.y_mm == r.bars[0].y_mm)
        assert top[1] == pytest.approx((3 + 4.5 + 1.5) * IN)
        assert r.bar_kg(HUNDRED_FT) == pytest.approx(lb_to_kg(10 * 100 * 0.668))
        assert r.tie_count(HUNDRED_FT) == 51

    def test_corner_bars_and_clashes(self):
        assert len(bank(((FOUR, FOUR),), rebar=Rebar("corners")).bars) == 4
        tight = bank(((FOUR,),), cover_mm=in_to_mm(1),
                     rebar=Rebar("corners", "19", in_to_mm(12), in_to_mm(0.75)))  # fmt: skip
        assert tight.clashes == ["A1"] and not tight.passes

    def test_wide_gaps_are_flagged(self):
        r = bank(((155, 155),), rebar=Rebar("perimeter", max_spacing_mm=in_to_mm(6)))
        assert not r.spacing_ok and not r.passes


class TestChecks:
    def test_depth(self):
        shallow = bank(((FOUR, FOUR),), depth_mm=in_to_mm(18))
        assert not shallow.passes and not shallow.depth_passes
        ok = bank(((FOUR, FOUR),), depth_mm=in_to_mm(18), min_depth_mm=in_to_mm(18))
        assert ok.passes and ok.trench_depth_mm == pytest.approx(18 * IN + ok.height_mm)
        assert ok.excavation_m3(1) == pytest.approx(ok.trench_depth_mm * ok.width_mm / 1e6)

    def test_fill(self):
        cables = (("A1", (CableLine.of("cat6", 40),)), ("A2", (CableLine.of("cat6", 400),)))
        r = bank(((FOUR, FOUR),), cables=cables)
        a1, a2 = r.fills
        assert a1.passes and not a2.passes and r.overfilled == ["A2"]


class TestM1Checks:
    def test_every_occupied_conduit_has_fill_and_the_rest_are_spares(self):
        cables = (("A1", (CableLine.of("cat6", 40),)), ("B3", (CableLine.of("fiber-osp", 2),)))
        r = bank(cables=cables)
        assert [(f.duct.name, f.passes) for f in r.fills] == [("A1", True), ("B3", True)]
        assert all(0 < f.fill_pct < f.limit_pct for f in r.fills)
        assert r.spares == ["A2", "A3", "B1", "B2"]

    @pytest.mark.parametrize(("key", "inches"), [
        ("nec-rmc", 6), ("nec-nonmetallic", 18), ("nec-roadway", 24), ("owner", 24),
    ])  # fmt: skip
    def test_depth_against_a_named_requirement(self, key, inches):
        just = bank(depth_mm=in_to_mm(inches), depth_requirement=key, min_depth_mm=0)
        short = bank(depth_mm=in_to_mm(inches) - 1, depth_requirement=key)
        assert just.depth_passes and not short.depth_passes
        assert just.inp.depth_source == DEPTH_REQUIREMENTS[key].source
        assert "Table 300.5" in just.inp.depth_source or key == "owner"

    def test_custom_depth_says_so(self):
        r = bank(depth_mm=in_to_mm(30), min_depth_mm=in_to_mm(36))
        assert not r.depth_passes and r.inp.depth_source == "As entered"

    def test_unknown_requirement(self):
        with pytest.raises(FillError):
            bank(depth_requirement="nec-moon")
