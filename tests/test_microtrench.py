import pytest

from ictdesigntools.cabling.cables import FillError
from ictdesigntools.pathways.microtrench import (
    DEFAULT_INPUT,
    FLAT,
    ROUND,
    calculate,
    catalogue,
    form_values,
    parse_input,
)


class TestCatalogue:
    def test_published_figures(self):
        assert ROUND[(7, "12.7-10")].od == 1.64 and ROUND[(7, "12.7-10")].swps == 1926
        assert FLAT[(3, "16-12")].od == 1.98
        assert FLAT[(3, "16-12")].height == pytest.approx(16 / 25.4 + 0.1)

    def test_catalogue_for_the_form(self):
        cat = catalogue()
        assert cat["fp"]["24"] == ["5-3.5", "8.5-6"] and cat["flex"] == {"2": ["12.7-10"]}


class TestParse:
    def test_round_trip(self):
        inp = parse_input(
            "2x12", "fp:7:12.7-10/flat:3:10-8:edge:x2/md:10-8/hybrid:10/bed:1/fill:grout"
        )
        assert inp.spec == "fp:7:12.7-10/flat:3:10-8:edge:x2/md:10-8/hybrid:10/bed:1/fill:grout"
        assert inp.size == "2x12"

    @pytest.mark.parametrize(
        "size,spec",
        [("2", "md:10-8"), ("0x12", "md:10-8"), ("2x99", "md:10-8"), ("2x12", ""),
         ("2x12", "md:9-9"), ("2x12", "fp:5:10-8"), ("2x12", "fp:24:12.7-10"),
         ("2x12", "md:10-8:edge"), ("2x12", "md:10-8:x9"), ("2x12", "fill:mud/md:10-8"),
         ("2x12", "cover:0/md:10-8"), ("2x12", "bogus:1")],
    )  # fmt: skip
    def test_invalid(self, size, spec):
        with pytest.raises(FillError):
            parse_input(size, spec)


class TestFit:
    def test_stack_cover_and_quantities(self):
        r = calculate(parse_input("2x12", "fp:7:12.7-10/md:12.7-10:x2"))
        assert r.pathways == 9 and r.passes
        assert r.stack_height == pytest.approx(1.64 + 2 * 0.5)
        assert r.top_of_ducts == pytest.approx(12 - 0.5 - r.stack_height)
        assert r.spoil_cy == pytest.approx(2 * 12 / 144 * 1000 / 27)
        assert r.cap_gal == pytest.approx(2 * 2 * 12000 / 231)

    def test_too_wide_suggests_standing_on_edge(self):
        r = calculate(parse_input("1x12", "flat:3:10-8"))
        assert not r.passes and "on edge" in r.issues[0]
        assert calculate(parse_input("1x12", "flat:3:10-8:edge")).passes

    def test_cover(self):
        r = calculate(parse_input("2x8", "fp:7:12.7-10:x2/cover:6"))
        assert not r.passes and "minimum cover" in r.issues[0]

    def test_typical_range_notes(self):
        assert calculate(parse_input("3x20", "md:10-8")).notes


class TestForm:
    def test_defaults_fit(self):
        assert calculate(DEFAULT_INPUT).passes
        assert form_values(DEFAULT_INPUT)["rows"][0]["ways"] == "7"
