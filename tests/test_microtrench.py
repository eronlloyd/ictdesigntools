import pytest

from ictdesigntools.cabling.cables import FillError
from ictdesigntools.pathways.microtrench import (
    COVER_REQUIREMENTS,
    FLAT,
    FLEX,
    MICRO_CABLES,
    ROUND,
    MicroCable,
    Product,
    TrenchInput,
    calculate,
    catalogue,
    options_for,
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
        assert cat["fp"]["24"] == ["5-3.5", "8.5-6"] and cat["flex"]["8"] == ["12.7-10"]

    @pytest.mark.parametrize(
        "args",
        [("pipe",), ("md", 1, "9-9"), ("fp", 24, "12.7-10"), ("fp", 7, "12.7-10", 7),
         ("fp", 7, "12.7-10", 1, True)],
    )  # fmt: skip
    def test_invalid(self, args):
        with pytest.raises(FillError):
            Product.make(*args)

    def test_flex_comes_in_two_to_eight_ways(self):
        assert options_for("flex") == {
            2: ["12.7-10", "18-14"],
            4: ["12.7-10", "18-14"],
            6: ["12.7-10", "18-14"],
            8: ["12.7-10"],
        }
        assert FLEX[(6, "18-14")].od_mm == pytest.approx(5.37 * IN)  # width
        assert FLEX[(6, "18-14")].height_mm == pytest.approx(0.78 * IN)
        assert FLEX[(8, "12.7-10")].swps_n == pytest.approx(lbf_to_n(2563))

    @pytest.mark.parametrize("key", sorted(FLEX))
    def test_every_flex_size_lays_flat_and_on_edge(self, key):
        flat = Product.make("flex", *key)
        edge = Product.make("flex", *key, on_edge=True)
        assert flat.microducts == key[0] and flat.weight_kg_per_m > 0
        assert edge.size_mm == flat.size_mm[::-1]
        r = trench(2, 18, edge)  # stood on edge, every size fits a 2 in trench
        assert r.pathways == key[0] and r.passes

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


class TestCoverRequirement:
    def test_presets_cite_their_source(self):
        r = trench(2, 18, FP7, cover_requirement="roadway-12in")
        assert r.inp.required_cover_mm == pytest.approx(12 * IN)
        assert "1050-0" in r.inp.cover_source and "SDG-165" in r.inp.cover_source
        assert r.bottom_of_trench_mm == pytest.approx(18 * IN)
        assert COVER_REQUIREMENTS["toronto-55mm"].min_cover_mm == 55

    def test_roadway_cover_fails_a_shallow_trench(self):
        r = trench(2, 12, FP7, cover_requirement="roadway-12in")
        assert r.cover_short and not r.passes and "304.8 mm minimum cover" in r.issues[0]
        assert trench(2, 12, FP7, cover_requirement="toronto-55mm").passes

    def test_custom_is_as_entered(self):
        r = trench(2, 12, FP7, cover_mm=in_to_mm(4))
        assert r.inp.cover_source == "As entered" and r.passes

    def test_unknown_preset(self):
        with pytest.raises(FillError):
            trench(2, 12, FP7, cover_requirement="sidewalk")


class TestJetting:
    def test_ratio_by_diameter_and_status(self):
        cables = (MicroCable(1, 1, 6.0, "48F"), MicroCable(1, 2, 8.0), MicroCable(1, 7, 4.0))
        r = trench(2, 12, FP7, cables=cables)
        assert [(j.ratio, j.status) for j in r.jetting] == [
            (pytest.approx(0.6), "ok"), (pytest.approx(0.8), "high"), (pytest.approx(0.4), "low"),
        ]  # fmt: skip
        assert not r.passes and len(r.issues) == 2
        assert "fills 80% of its 10 mm MicroDuct" in r.issues[0] and "larger" in r.issues[0]
        assert "smaller" in r.issues[1]

    def test_ways_count_across_stacked_copies_and_skip_the_hybrids_conduits(self):
        two = Product.make("fp", 2, "12.7-10", count=3)
        hybrid = Product.make("hybrid")
        assert (two.microducts, hybrid.microducts) == (6, 8)
        r = trench(2, 16, two, hybrid, cables=(MicroCable(1, 6, 6), MicroCable(2, 8, 9)))
        assert [j.microduct for j in r.jetting] == ["12.7-10", "18-14"]

    @pytest.mark.parametrize("cables", [
        (MicroCable(2, 1, 6),), (MicroCable(1, 8, 6),), (MicroCable(1, 1, 6), MicroCable(1, 1, 5)),
    ])  # fmt: skip
    def test_invalid_positions(self, cables):
        with pytest.raises(FillError):
            trench(2, 12, FP7, cables=cables)

    @pytest.mark.parametrize("kwargs", [{"od_mm": 0.5}, {"od_mm": 40}, {"fibers": 0}])
    def test_invalid_cable(self, kwargs):
        with pytest.raises(FillError):
            MicroCable(1, 1, **{"od_mm": 6, **kwargs})


class TestMicroCables:
    def test_catalogue_rows(self):
        assert MICRO_CABLES["afl-microcore-144"].od_mm == 6.3
        assert MICRO_CABLES["afl-microcore-144"].fibers == 144
        for t in MICRO_CABLES.values():
            assert 3 <= t.od_mm <= 15 and t.weight_kg_per_m > 0 and t.max_tension_n > 0
            assert t.source

    def test_of_fills_in_the_type(self):
        c = MicroCable.of(1, 2, "ofs-midia-gx-288")
        assert (c.od_mm, c.fibers, c.label, c.cable_type) == (9.6, 288, "OFS MiDia Micro GX 288F",
                                                               "ofs-midia-gx-288")  # fmt: skip
        assert c.weight_kg_per_m == pytest.approx(0.08) and c.max_tension_n == 3000
        assert MicroCable(1, 1, 6.5, fibers=144).name == "144F 6.5 mm cable"
        assert MicroCable(1, 1, 6.5).weight_kg_per_m is None

    def test_unknown_type(self):
        with pytest.raises(FillError):
            MicroCable.of(1, 1, "nope")
        with pytest.raises(FillError):
            MicroCable(1, 1, 6, cable_type="nope")

    def test_every_microduct_is_reported_with_fill_by_diameter_and_area(self):
        afl = "afl-microcore-144"
        cables = (
            MicroCable.of(1, 1, afl),
            MicroCable.of(1, 3, afl),
            MicroCable(1, 2, 7.5, fibers=192),
        )
        r = trench(2, 12, FP7, Product.make("md", 1, "10-8"), cables=cables)
        fills = r.microduct_fills
        assert [(f.product, f.way, f.status) for f in fills] == [
            (1, 1, "ok"), (1, 2, "ok"), (1, 3, "ok"), (1, 4, "spare"), (1, 5, "spare"),
            (1, 6, "spare"), (1, 7, "spare"), (2, 1, "spare"),
        ]  # fmt: skip
        assert fills[0].check.ratio == pytest.approx(0.63)
        assert fills[0].check.area_ratio == pytest.approx(0.63**2)
        assert fills[7].id_mm == 8 and fills[7].cable is None
        assert r.spares == 5 and r.fibers_total == 480

    def test_cables_are_itemised_by_kind(self):
        cables = (MicroCable.of(1, 1, "afl-microcore-144"), MicroCable(1, 2, 7.5, fibers=192),
                  MicroCable.of(1, 3, "afl-microcore-144"))  # fmt: skip
        lines = trench(2, 12, FP7, cables=cables).cable_lines
        assert [(line.cable.name, line.count, line.fibers_total) for line in lines] == [
            ("AFL MicroCore 144F", 2, 288), ("192F 7.5 mm cable", 1, 192),
        ]  # fmt: skip
        assert lines[0].weight_kg(1000) == pytest.approx(78)
        assert lines[1].weight_kg(1000) is None
