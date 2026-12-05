import math

import pytest

from ictdesigntools.cabling.cables import (
    CABLE_TYPES,
    CableLine,
    Compartment,
    FillError,
    merge_lines,
)


class TestCableLine:
    def test_typical_type_is_converted_from_published_inches(self):
        line = CableLine.of("cat6", 12)
        assert line.od_mm == pytest.approx(0.23 * 25.4)
        assert line.weight_kg_per_m == pytest.approx(0.026 * 1.48816394, rel=1e-8)
        assert line.max_tension_n == pytest.approx(25 * 4.4482216152605)
        assert line.label == "Cat 6 UTP" and line.cable_type == "cat6"
        assert line.area_total_mm2 == pytest.approx(12 * math.pi / 4 * line.od_mm**2)
        assert line.weight_total_kg_per_m == pytest.approx(12 * line.weight_kg_per_m)

    def test_given_values_replace_the_typical_ones(self):
        line = CableLine.of("cat6", 2, weight_kg_per_m=0.1, max_tension_n=200, label="x")
        assert (line.weight_kg_per_m, line.max_tension_n, line.label) == (0.1, 200, "x")

    def test_custom(self):
        line = CableLine.custom(7.1, 3)
        assert line.label == "Custom 7.1 mm OD" and line.cable_type is None
        assert line.weight_kg_per_m is None and line.weight_total_kg_per_m is None

    @pytest.mark.parametrize(
        "kwargs",
        [{"count": 0}, {"count": 1001}, {"od_mm": 1}, {"od_mm": 51}, {"od_mm": math.nan},
         {"weight_kg_per_m": 0}, {"weight_kg_per_m": 8}, {"max_tension_n": -1},
         {"max_tension_n": 1e6}, {"cable_type": "bogus"}],
    )  # fmt: skip
    def test_invalid(self, kwargs):
        with pytest.raises(FillError):
            CableLine(**{"label": "x", "od_mm": 6, "count": 1, **kwargs})

    def test_unknown_type(self):
        with pytest.raises(FillError):
            CableLine.of("cat9", 1)

    def test_every_type_is_valid(self):
        for slug in CABLE_TYPES:
            CableLine.of(slug, 1)


def test_merge_adds_counts_of_the_same_cable():
    a, b = CableLine.of("cat6", 2), CableLine.of("cat6", 3)
    heavy = CableLine.of("cat6", 1, weight_kg_per_m=0.1)
    merged, maps = merge_lines([[a, heavy], [b]])
    assert [line.count for line in merged] == [5, 1]
    assert maps == [[0, 1], [0]]


def test_compartment():
    c = Compartment("Lane 1", [CableLine.custom(10, 4)], container_area_mm2=1000, limit_pct=50,
                    target_pct=25)  # fmt: skip
    assert c.cable_area_mm2 == pytest.approx(4 * math.pi * 25)
    assert c.fill_pct == pytest.approx(c.cable_area_mm2 / 10)
    assert c.passes and not c.within_target
    assert c.remaining_area_mm2 == pytest.approx(500 - c.cable_area_mm2)
    assert c.contents == "Custom 10 mm OD × 4"
