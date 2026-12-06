import pytest

from ictdesigntools.cabling.assemblies import (
    BOM_HEADER,
    Assembly,
    End,
    Legs,
    Profile,
    assemblies,
    assembly,
    assembly_drawing,
    bom,
    spec,
)  # fmt: skip
from ictdesigntools.draw import to_svg
from ictdesigntools.draw.dxf import to_dxf
from ictdesigntools.draw.pdf import to_reportlab


@pytest.mark.parametrize("slug", ["single-1c12p", "trunk-2c1p", "breakout-1c8p-8c1p",
                                  "single-1c1p", "trunk-4c2p"])  # fmt: skip
def test_profiles_round_trip(slug):
    assert Profile.parse(slug).slug == slug


@pytest.mark.parametrize("slug", ["single-2c1p", "trunk-1c4p", "breakout-1c8p-4c1p",
                                  "breakout-1c8p", "single-1c12p-shuffle", "nonsense"])  # fmt: skip
def test_bad_profiles_are_refused(slug):
    with pytest.raises(ValueError):
        Profile.parse(slug)


def test_profile_kinds_and_lanes():
    assert Profile.parse("breakout-1c8p-8c1p").kind == "breakout"
    assert Profile.parse("trunk-2c1p").lanes == 2
    assert Profile.parse("single-1c12p").lanes == 12


def mpo(polarity):
    return Assembly("t", "mmf-om4", Profile.parse("single-1c12p"), End("mpo", "pc"),
                    End("mpo", "pc"), 10, polarity=polarity)  # fmt: skip


def test_polarity_types_map_lanes():
    assert [lane.b[1] for lane in mpo("A").lanes()] == list(range(1, 13))
    assert [lane.b[1] for lane in mpo("B").lanes()] == list(range(12, 0, -1))
    assert [lane.b[1] for lane in mpo("C").lanes()] == [2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11]


def test_breakout_lanes_land_on_each_leg():
    asm = assembly("mpo8-lc-breakout-os2-5m")
    assert [lane.b for lane in asm.lanes()] == [(k, 1) for k in range(1, 9)]
    assert all(lane.a[0] == 1 for lane in asm.lanes())


def test_validation():
    p = Profile.parse("trunk-2c1p")
    lc = End("lc", "upc")
    with pytest.raises(ValueError, match="NetBox cable type"):
        Assembly("x", "fibre", p, lc, lc, 2)
    with pytest.raises(ValueError, match="length"):
        Assembly("x", "smf", p, lc, lc, 2, length_unit="yd")
    with pytest.raises(ValueError, match="polarity"):
        Assembly("x", "smf", p, lc, lc, 2, polarity="D")
    with pytest.raises(ValueError, match="position"):
        Assembly("x", "smf", Profile.parse("single-1c2p"), lc, lc, 2)
    with pytest.raises(ValueError, match="legs"):
        Assembly("x", "smf", p, lc, lc, 2, legs=Legs(0.5))
    with pytest.raises(ValueError, match="legs"):
        Assembly("x", "smf", Profile.parse("breakout-1c8p-8c1p"), End("mpo"), lc, 2)
    with pytest.raises(ValueError, match="even"):
        Assembly("x", "smf", Profile.parse("single-1c1p"), End("sc"), End("sc"), 2, polarity="C")
    with pytest.raises(ValueError):
        End("lc", "flat")
    with pytest.raises(ValueError):
        End("nope")
    with pytest.raises(ValueError, match="Unknown"):
        assembly("nope")


def test_length_converts_to_metres():
    asm = Assembly("x", "cat6", Profile.parse("single-1c1p"), End("8p8c"), End("8p8c"), 10,
                   length_unit="ft")  # fmt: skip
    assert asm.length_m == pytest.approx(3.048)


def test_catalogue_rows_load():
    found = assemblies()
    assert len(found) >= 6
    assert all(a.source for a in found.values())


def test_spec_and_bom():
    cord = assembly("lc-lc-duplex-om4-2m")
    rows = dict(spec(cord))
    assert rows["Profile"] == "trunk-2c1p (2 lanes)"
    assert rows["End A"] == "2 × LC/UPC"
    assert rows["Polarity"].startswith("Type B")
    breakout = dict(spec(assembly("mpo8-lc-breakout-os2-5m")))
    assert breakout["End A"] == "1 × MPO-8/APC/pinned"
    assert breakout["End B"] == "8 × LC/UPC"
    assert breakout["Legs"] == "0.5 m"
    lines = bom([cord, cord, assembly("cat6a-8p8c-3m")])
    assert len(lines[0]) == len(BOM_HEADER)
    assert lines[0][0] == 2 and lines[1][0] == 1


@pytest.mark.parametrize("slug", sorted(assemblies()))
def test_every_assembly_draws(slug):
    d = assembly_drawing(assembly(slug))
    svg = to_svg(d)
    assert svg.startswith("<svg") and "→" in svg
    assert to_dxf(d)
    assert to_reportlab(d, 500, 300) is not None


def test_detailed_drawings_use_plug_parts_and_faces():
    d = assembly_drawing(assembly("mpo8-lc-breakout-os2-5m"))
    svg = to_svg(d)
    assert "plug-side-mpo-smf-apc" in svg and "plug-side-lc-smf-upc" in svg
    assert "End A face" in svg and "plug-face-mpo-8-pinned" in svg
    simple = to_svg(assembly_drawing(assembly("mpo8-lc-breakout-os2-5m"), detail="simple"))
    assert "plug-side" not in simple
    with pytest.raises(ValueError):
        assembly_drawing(assembly("cat6a-8p8c-3m"), detail="photo")
