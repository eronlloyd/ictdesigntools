import math

import pytest

from ictdesigntools.cabling.cables import CableLine, FillError
from ictdesigntools.pathways.tray import (
    DEPTH_CAP_MM,
    LOAD_CLASSES,
    STANDARDS,
    TRAY_WIDTHS_MM,
    LaneInput,
    LoadInput,
    calculate,
    calculate_lanes,
    rating_at_span,
)
from ictdesigntools.units import ft_to_m, in_to_mm, lb_per_ft_to_kg_per_m

IN, IN2 = 25.4, 25.4**2


def cables(**counts):
    return [CableLine.of(slug.replace("_", "-"), n) for slug, n in counts.items()]


def area(od_in, n):
    return n * math.pi / 4 * (od_in * IN) ** 2


def tray(standard, kind, w_in, d_in, lines, **kwargs):
    return calculate(standard, kind, in_to_mm(w_in), in_to_mm(d_in), lines, **kwargs)


class TestStandards:
    def test_limits(self):
        nec, tia = STANDARDS["nec"], STANDARDS["tia"]
        assert [nec.max_fraction(t) for t in ("ladder", "basket", "solid")] == [0.5, 0.5, 0.4]
        assert nec.target is None
        assert {tia.max_fraction(t) for t in ("ladder", "basket", "solid")} == {0.5}
        assert tia.target == 0.25


class TestFill:
    def test_ladder_fill(self):
        r = tray("nec", "ladder", 12, 4, cables(cat6=40, cat6a=10))
        assert r.tray_area_mm2 == pytest.approx(48 * IN2)
        assert r.total_count == 50
        assert r.total_area_mm2 == pytest.approx(area(0.23, 40) + area(0.30, 10))
        assert r.fill_pct == pytest.approx(r.total_area_mm2 / (48 * IN2) * 100)
        assert r.limit_pct == 50 and r.passes
        assert r.target_pct is None and r.within_target is None
        assert r.remaining_area_mm2 == pytest.approx(24 * IN2 - r.total_area_mm2)

    def test_solid_bottom_limit_is_40_percent(self):
        lines = cables(cat6a=300)  # 44% of a 12 x 4
        assert tray("nec", "ladder", 12, 4, lines).passes
        assert not tray("nec", "solid", 12, 4, lines).passes
        assert tray("tia", "solid", 12, 4, lines).passes

    def test_depth_is_capped_at_six_inches(self):
        deep = tray("nec", "ladder", 12, 8, cables(cat6=10))
        assert DEPTH_CAP_MM == pytest.approx(152.4)
        assert deep.tray_area_mm2 == pytest.approx(72 * IN2)
        assert deep.depth_capped and deep.calc_depth_mm == pytest.approx(152.4)
        assert not tray("nec", "ladder", 12, 6, cables(cat6=10)).depth_capped

    def test_tia_initial_target(self):
        lines = cables(cat6a=150)
        low = tray("tia", "ladder", 12, 4, lines)
        assert low.passes and low.within_target and low.target_pct == 25
        high = tray("tia", "ladder", 9, 4, lines)
        assert high.passes and not high.within_target
        assert not tray("tia", "ladder", 6, 3, lines).passes

    def test_narrowest_passing_width(self):
        assert tray("nec", "ladder", 6, 4, cables(cat6a=300)).min_width_mm == pytest.approx(304.8)
        assert tray("nec", "ladder", 6, 3, cables(cat6a=1000)).min_width_mm is None
        assert TRAY_WIDTHS_MM[-1] == pytest.approx(36 * IN)

    def test_metric_sizes_work_too(self):
        r = calculate("nec", "ladder", 300, 100, cables(cat6=10))
        assert r.tray_area_mm2 == 30000

    @pytest.mark.parametrize(
        "args",
        [("ul", "ladder", 300, 100), ("nec", "ventilated", 300, 100), ("nec", "ladder", 0, 100),
         ("nec", "ladder", 300, 400), ("nec", "ladder", 2000, 100)],
    )  # fmt: skip
    def test_invalid(self, args):
        with pytest.raises(FillError):
            calculate(*args, cables(cat6=1))
        with pytest.raises(FillError):
            calculate("nec", "ladder", 300, 100, [])


class TestLoad:
    def test_against_default_rating(self):
        r = tray("nec", "ladder", 12, 4, cables(cat6=100, cat6a=50))
        expected = lb_per_ft_to_kg_per_m(100 * 0.026 + 50 * 0.04)
        assert r.cable_weight_kg_per_m == pytest.approx(expected)
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(50))
        assert r.load_default and "12A" in r.load_basis and r.load_passes

    def test_default_rating_follows_tray_type(self):
        r = tray("nec", "basket", 12, 4, cables(cat6=1), load=LoadInput(span_m=ft_to_m(5)))
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(30))
        assert not r.load_extrapolated
        r = tray("nec", "basket", 12, 4, cables(cat6=1))  # 12 ft span: well past its 5 ft
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(30) * (5 / 12) ** 2)
        assert r.load_extrapolated

    @pytest.mark.parametrize("kind", ["ladder", "basket", "solid"])
    @pytest.mark.parametrize(("cls", "span_ft", "lb_ft"), [
        ("12A", 12, 50), ("12B", 10, 75), ("8C", 8, 100), ("20B", 20, 75),
        ("12C", 16, 100 * 9 / 16),
    ])  # fmt: skip
    def test_nema_class_at_the_support_span(self, kind, cls, span_ft, lb_ft):
        load = LoadInput(span_m=ft_to_m(span_ft), load_class=cls.lower())
        r = tray("tia", kind, 12, 4, cables(cat6=10), load=load)
        assert r.load_rating_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(lb_ft))
        assert r.load_class == cls and r.load_basis == f"NEMA VE 1 class {cls}"
        assert r.load_extrapolated == (span_ft > int(cls[:-1]))

    def test_manufacturer_rating_at_its_span(self):
        load = LoadInput(span_m=ft_to_m(10), rating_kg_per_m=100, rating_span_m=ft_to_m(8),
                         tray_weight_kg_per_m=5)  # fmt: skip
        r = tray("tia", "ladder", 12, 4, cables(cat6=100), load=load)
        assert r.load_rating_kg_per_m == pytest.approx(100 * (8 / 10) ** 2)
        assert r.load_extrapolated and not r.load_default
        assert r.support_load_kg == pytest.approx((r.cable_weight_kg_per_m + 5) * ft_to_m(10))

    def test_all_classes(self):
        assert len(LOAD_CLASSES) == 12
        assert LOAD_CLASSES["16B"].load_kg_per_m == pytest.approx(lb_per_ft_to_kg_per_m(75))
        assert rating_at_span(10, 3, 1.5) == 10  # no credit for a shorter span

    @pytest.mark.parametrize("kwargs", [
        {"load_class": "13A"}, {"span_m": 0.1}, {"span_m": 20}, {"rating_kg_per_m": 0},
        {"load_class": "12A", "rating_kg_per_m": 50}, {"tray_weight_kg_per_m": -1},
        {"rating_span_m": float("nan")},
    ])  # fmt: skip
    def test_bad_load_input(self, kwargs):
        with pytest.raises(FillError):
            LoadInput(**kwargs)

    def test_load_and_load_kg_per_m_are_exclusive(self):
        with pytest.raises(FillError):
            tray("nec", "ladder", 12, 4, cables(cat6=1), load_kg_per_m=5, load=LoadInput())

    def test_given_rating_and_weights(self):
        lines = [CableLine.of("cat6", 100, weight_kg_per_m=0.15)]
        r = tray("nec", "ladder", 12, 4, lines, load_kg_per_m=12)
        assert r.cable_weight_kg_per_m == pytest.approx(15)
        assert (r.load_rating_kg_per_m, r.load_default, r.load_passes) == (12, False, False)

    def test_custom_cables_without_weight_are_counted_out(self):
        lines = [CableLine.custom(7.6, 4), CableLine.custom(7.6, 2, weight_kg_per_m=0.07)]
        r = tray("nec", "ladder", 12, 4, lines + cables(cat6=10))
        assert r.unweighted_count == 4
        assert r.cable_weight_kg_per_m == pytest.approx(0.14 + lb_per_ft_to_kg_per_m(0.26))

    def test_bad_load(self):
        with pytest.raises(FillError):
            tray("nec", "ladder", 12, 4, cables(cat6=1), load_kg_per_m=0)


class TestLanes:
    def test_fixed_and_remaining_widths(self):
        lanes = [LaneInput(in_to_mm(4), cables(cat6=10), "Data"),
                 LaneInput(None, cables(cat6a=5))]  # fmt: skip
        r = calculate_lanes("nec", "ladder", in_to_mm(12), in_to_mm(4), lanes)
        assert r.lane_widths_mm == pytest.approx([4 * IN, 8 * IN])
        assert [c.label for c in r.lanes] == ["Data", "Lane 2"]
        assert [c.remaining_width for c in r.lanes] == [False, True]
        assert r.subdivided and r.min_width_mm is None

    def test_unused_width(self):
        r = calculate_lanes("nec", "ladder", 300, 100, [LaneInput(200, cables(cat6=1))])
        assert r.unused_width_mm == 100 and r.subdivided

    @pytest.mark.parametrize(
        "widths", [[None, None], [200, 200], [290, None], [10]],
    )  # fmt: skip
    def test_invalid(self, widths):
        lanes = [LaneInput(w, cables(cat6=1)) for w in widths]
        with pytest.raises(FillError):
            calculate_lanes("nec", "ladder", 300, 100, lanes)
