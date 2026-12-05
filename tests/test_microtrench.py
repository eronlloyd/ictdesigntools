import pytest

from ictdesigntools.cabling.cables import FillError
from ictdesigntools.pathways.microtrench import (
    FLAT,
    ROUND,
    Product,
    TrenchInput,
    calculate,
    catalogue,
)
from ictdesigntools.units import in_to_mm, lbf_to_n

IN = 25.4


def trench(width_in, depth_in, *products, **kwargs):
    return calculate(TrenchInput(in_to_mm(width_in), in_to_mm(depth_in), products, **kwargs))


FP7 = Product.make("fp", 7, "12.7-10")


class TestProducts:
    def test_published_figures_are_converted(self):
        assert ROUND[(7, "12.7-10")].od_mm == pytest.approx(1.64 * IN)
        assert ROUND[(7, "12.7-10")].swps_n == pytest.approx(lbf_to_n(1926))
        assert FLAT[(3, "16-12")].height_mm == pytest.approx(16 + 0.1 * IN)

    def test_catalogue(self):
        cat = catalogue()
        assert cat["fp"]["24"] == ["5-3.5", "8.5-6"] and cat["flex"] == {"2": ["12.7-10"]}

    @pytest.mark.parametrize(
        "args",
        [("pipe",), ("md", 1, "9-9"), ("fp", 24, "12.7-10"), ("fp", 7, "12.7-10", 7),
         ("fp", 7, "12.7-10", 1, True)],
    )  # fmt: skip
    def test_invalid(self, args):
        with pytest.raises(FillError):
            Product.make(*args)

    def test_hybrid_is_ten_way(self):
        assert Product.make("hybrid").ways == 10


class TestTrench:
    def test_stack_cover_and_quantities(self):
        md = Product.make("md", microduct="12.7-10", count=2)
        r = trench(2, 12, FP7, md)
        assert r.pathways == 9 and r.passes
        assert r.stack_height_mm == pytest.approx(1.64 * IN + 2 * 12.7)
        assert r.top_of_ducts_mm == pytest.approx(12 * IN - 0.5 * IN - r.stack_height_mm)
        assert r.spoil_m3(1) == pytest.approx(2 * 12 * IN**2 / 1e6)
        assert r.cap_l(1) == pytest.approx(2 * 2 * IN**2 / 1e3)

    def test_too_wide_suggests_standing_on_edge(self):
        r = trench(1, 12, Product.make("flat", 3, "10-8"))
        assert not r.passes and "on edge" in r.issues[0]
        assert trench(1, 12, Product.make("flat", 3, "10-8", on_edge=True)).passes

    def test_cover(self):
        r = trench(2, 8, Product.make("fp", 7, "12.7-10", 2))
        assert r.cover_short and "minimum cover" in r.issues[0]

    def test_typical_ranges(self):
        r = trench(3, 20, Product.make("md", microduct="10-8"))
        assert not r.width_typical and not r.depth_typical

    @pytest.mark.parametrize(
        "kwargs",
        [{"width_mm": 1}, {"depth_mm": 2000}, {"products": ()}, {"products": (FP7,) * 9},
         {"fill": "gravel"}, {"cover_mm": 0}],
    )  # fmt: skip
    def test_invalid(self, kwargs):
        with pytest.raises(FillError):
            TrenchInput(**{"width_mm": 50, "depth_mm": 300, "products": (FP7,), **kwargs})
