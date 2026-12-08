import pytest

from ictdesigntools.draw import to_svg
from ictdesigntools.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Layout,
    Pathway,
    RackGroup,
    Space,
    Structure,
    floor_plan,
    rect,
)
from ictdesigntools.spaces.hall import (
    ZONE_KINDS,
    Containment,
    CoordinationZone,
    Heights,
    SectionLine,
    check_heights,
    overhead,
    row_elevation,
    section,
    tiers,
    top,
)
from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type

CAB = "generic-cabinet-42u-600x1070"  # 2000 mm tall


def hall(**kw):
    kw.setdefault("ceiling_mm", 3600)
    fl = Floor("Hall", rect(0, 0, 12000, 9600), grids=(Grid(),),
               structure=Structure(12, raised_floor_mm=600, tile_mm=600), **kw)  # fmt: skip
    lay = Layout(fl)
    srv = [Rack(rack_type(CAB), [Device(device_type("server-2u"), 10)]) for _ in range(4)]
    lay.row(srv, (1200, 1330), "south", RackGroup("a", "Row A"))
    lay.row([Rack(rack_type(CAB)) for _ in range(4)], (1200, 3600), "north",
            RackGroup("b", "Row B"))  # fmt: skip
    lay.pathways += tiers("Row A", ((600, 1865), (4200, 1865)), ("fiber", 2700, 300, 100),
                          ("copper", 2900, 450, 100))  # fmt: skip
    return lay


def kinds(lay):
    return [p.kind for p in check_heights(lay)]


def test_data_and_defaults():
    h = Heights()
    assert h.above_pathway_mm == pytest.approx(304.8)
    assert h.below_sprinkler_mm == pytest.approx(457.2)
    assert h.from_light_mm == pytest.approx(127)
    assert h.above_rack_mm is None and h.between_tiers_mm is None
    assert all(src for _, src in overhead().values())


def test_tiers():
    ways = tiers("Spine", ((0, 0), (0, 6000)), ("power", 2400, 300, 150), ("fiber", 2700, 300, 100))
    assert [w.name for w in ways] == ["Spine · tier 1 power", "Spine · tier 2 fiber"]
    assert [w.service for w in ways] == ["power", "telecom"]


def test_a_good_hall_passes():
    lay = hall()
    assert check_heights(lay) == []
    assert top(lay.racks[0]) == 2000


def test_racks_and_ceiling():
    lay = hall(ceiling_mm=1900)
    msgs = [p.message for p in check_heights(lay)]
    assert sum("over the 1900 mm clear height" in m for m in msgs) == 8
    assert any("leaves" in m and "to the ceiling" in m for m in msgs)


def test_pathway_over_racks():
    lay = hall()
    lay.pathways.append(Pathway("Low tray", ((600, 1865), (4200, 1865)), 300, 1950))
    msgs = [p.message for p in check_heights(lay)]
    assert sum(m.startswith("Low tray clashes with") for m in msgs) == 4
    lay = hall()
    lay.heights = Heights(above_rack_mm=800)
    msgs = [p.message for p in check_heights(lay)]
    assert sum("is 700 mm over" in m and "keep 800 mm" in m for m in msgs) == 4


def test_tiers_too_close_but_not_junctions():
    lay = hall()
    lay.heights = Heights(between_tiers_mm=150)
    lay.pathways.append(Pathway("Spine", ((2400, 0), (2400, 9000)), 600, 2900))  # a crossing
    msgs = [p.message for p in check_heights(lay)]
    assert msgs == ["Row A · tier 2 copper is 100 mm over Row A · tier 1 fiber; keep 150 mm "
                    "between tiers."]  # fmt: skip


def test_lights_and_sprinklers():
    lay = hall()
    lay.floor.keepouts += [
        Keepout("Sprinkler", rect(1950, 1815, 100, 100), "sprinkler", 3300, 3400),
        Keepout("Light", rect(3000, 1715, 600, 300), "lighting", 2950, 3050),
    ]
    msgs = [p.message for p in check_heights(lay)]
    assert "Row A · tier 2 copper is 300 mm from Sprinkler; keep 457.2 mm." in msgs
    assert "Row A · tier 2 copper runs through Light; keep 127 mm." in msgs
    assert "Row A · tier 1 fiber is 150 mm from Light; keep 127 mm." not in msgs  # far enough
    # an overhead keepout does not keep racks off the floor
    assert not [p for p in lay.check() if p.kind == "keepout"]


def test_containment():
    lay = hall()
    lay.containment = [Containment("a", "b", "cold")]
    c = lay.containment[0]
    assert c.box(lay) == (1200, 2400, 3600, 3600) and c.top(lay) == 2000
    assert check_heights(lay) == []
    lay.containment = [Containment("a", "b", "cold", height_mm=1800)]
    (p,) = check_heights(lay)
    assert p.message == ("8 racks in Row A and Row B are taller than the cold aisle containment "
                         "(1800 mm).") and len(p.racks) == 8  # fmt: skip
    assert Containment("a", "x").box(lay) is None


def test_zone_follows_its_space():
    hda = Space("hda", "HDA 1", rect(0, 0, 3000, 3000))
    z = CoordinationZone.over(hda, 2600, 3000, offset_mm=-300)
    assert z.name == "HDA ICT pathway zone" and z.box == (300, 300, 2700, 2700)
    hda.outline = rect(6000, 0, 3000, 3000)
    assert z.box == (6300, 300, 8700, 2700)
    with pytest.raises(ValueError):
        CoordinationZone("Z", "plumbing", 0, 1)
    with pytest.raises(ValueError):
        CoordinationZone("Z", "sprinkler", 3000, 2000, rect(0, 0, 1, 1))
    with pytest.raises(ValueError):
        CoordinationZone("Z", "sprinkler", 2000, 3000)


def test_zone_checks():
    lay = hall()
    zone = CoordinationZone("Row A zone", "ict-pathway", 2650, 3050, rect(300, 1500, 4200, 700))
    lay.zones = [zone]
    assert check_heights(lay) == []
    lay.pathways.append(Pathway("Busway", ((600, 1865), (4200, 1865)), 200, 2600, service="power",
                                depth_mm=100))  # fmt: skip
    lay.floor.keepouts.append(Keepout("Duct", rect(3000, 1500, 600, 600), "duct", 2950, 3300))
    lay.zones.append(CoordinationZone("Sprinklers", "sprinkler", 3000, 3600,
                                      rect(0, 0, 12000, 9600)))  # fmt: skip
    lay.pathways.append(Pathway("Stray tray", ((6000, 6000), (9000, 6000)), 300, 2700))
    msgs = [p.message for p in check_heights(lay) if p.kind == "zone"]
    assert "Busway (power) is in Row A zone, kept for ICT pathways." in msgs
    assert "Duct (duct) intrudes into Row A zone." in msgs
    assert "Row A zone and Sprinklers overlap." in msgs
    assert "Stray tray is not wholly inside an ICT pathway zone." in msgs
    assert not any("copper (telecom) is in Sprinklers" in m for m in msgs)  # touching, not in


def test_a_pathway_that_leaves_its_zone_is_not_wholly_inside():
    lay = hall()
    lay.zones = [CoordinationZone("Row A zone", "ict-pathway", 2650, 3050,
                                  rect(600, 1500, 3600, 700))]  # fmt: skip
    assert check_heights(lay) == []
    # in the zone at its west end, then out past its east edge
    lay.pathways.append(Pathway("Long tray", ((1200, 1865), (9000, 1865)), 300, 2700))
    msgs = [p.message for p in check_heights(lay) if p.kind == "zone"]
    assert "Long tray is not wholly inside an ICT pathway zone." in msgs
    # a second zone beside the first covers the rest: inside the two together
    lay.zones.append(CoordinationZone("Beyond", "ict-pathway", 2650, 3050,
                                      rect(4200, 1500, 4800, 700)))  # fmt: skip
    assert not any(p.kind == "zone" for p in check_heights(lay))
    assert set(ZONE_KINDS) >= {"ict-pathway", "sprinkler", "lighting", "ductwork", "power"}


def test_section_line():
    a = SectionLine("A", (100, 0), (100, 900))
    assert a.direction == (0, 1) and a.look == (1, 0)
    with pytest.raises(ValueError):
        SectionLine("X", (0, 0), (10, 10))
    with pytest.raises(ValueError):
        SectionLine("X", (0, 0), (0, 0))


def test_views():
    lay = hall()
    lay.perforate()
    lay.containment = [Containment("a", "b", "cold")]
    lay.floor.keepouts.append(Keepout("Light", rect(1200, 2700, 1200, 300), "lighting", 3300, 3400))
    lay.zones = [CoordinationZone("Row A zone", "ict-pathway", 2650, 3050,
                                  rect(600, 1500, 3600, 700))]  # fmt: skip
    for face in ("front", "rear"):
        svg = to_svg(row_elevation(lay, "a", face))
        for text in ("Row A · front" if face == "front" else "Row A · rear", "AC04", "FFL ±0",
                     "Ceiling +3600", "Slab −600", "Row A · tier 1 fiber", "Cold aisle containment",
                     "Row A zone"):  # fmt: skip
            assert text in svg, text
    a = SectionLine("A", (1500, 0), (1500, 9600))
    svg = to_svg(section(lay, a))
    names = (lay.location(lay.racks[0]), lay.location(lay.racks[4]))
    for text in ("Section A–A", "COLD AISLE", "1200", "Light", "Perforated tile", *names):
        assert text in svg, text
    b = SectionLine("B", (0, 1865), (12000, 1865))  # along row A
    assert "AF04" in to_svg(section(lay, b))
    plan = to_svg(floor_plan(lay, sections=[a, b]))
    for text in ("ICT pathway zone", "Aisle containment", "Overhead keepout"):
        assert text in plan, text
    with pytest.raises(ValueError):
        row_elevation(lay, "zz")
    with pytest.raises(ValueError):
        row_elevation(lay, "a", "top")


def test_elevation_reads_left_to_right_as_seen():
    lay = Layout(Floor("F", rect(0, 0, 9600, 7200), grids=(Grid(),)))
    for name, x in (("WEST", 1200), ("EAST", 1800)):
        lay.place(Rack(rack_type(CAB), name=name), x, 1330, group=RackGroup("a", "A"))

    def order(face):
        svg = to_svg(row_elevation(lay, "a", face))
        return "WE" if svg.index(">WEST<") < svg.index(">EAST<") else "EW"

    # south-facing: from the front (standing south, looking north) west is on the left
    assert (order("front"), order("rear")) == ("WE", "EW")


def test_underfloor_zone_and_zones_side_by_side():
    lay = hall()
    lay.zones = [CoordinationZone("UF power", "power", -600, 0, rect(0, 0, 12000, 9600))]
    assert not [p for p in check_heights(lay) if "reaches into" in p.message]
    lay.zones = [  # two ICT zones that meet at x 2400 hold the tiers between them
        CoordinationZone("West", "ict-pathway", 2650, 3050, rect(300, 1500, 2100, 700)),
        CoordinationZone("East", "ict-pathway", 2650, 3050, rect(2400, 1500, 2100, 700)),
    ]
    assert check_heights(lay) == []
    lay.zones = [CoordinationZone("Short", "ict-pathway", 2650, 3050, rect(300, 1500, 2000, 700))]
    assert len(check_heights(lay)) == 2  # each tier runs out of it


def test_containment_must_close_an_aisle_of_its_kind():
    lay = hall()
    lay.containment = [Containment("a", "b", "hot"), Containment("x", "y")]
    msgs = [p.message for p in check_heights(lay)]
    assert msgs == ["Hot aisle containment (a, b) closes a cold aisle.",
                    "Cold aisle containment (x, y) has no aisle between its rows."]  # fmt: skip


def test_markers_doors_and_drops():
    from ictdesigntools.spaces.hall import ElevationMark

    lay = hall()
    lay.containment = [Containment("a", "b", "cold")]
    a = SectionLine("A", (1500, 0), (1500, 9600), sheet="A-301")
    marks = [ElevationMark("1", "a", "front", "A-401"), ElevationMark("2", "b", "rear")]
    plan = to_svg(floor_plan(lay, sections=[a], elevations=marks))
    for text in ("A-301", "A-401", ">1<", ">2<", "Cold aisle containment: door"):
        assert text in plan, text
    assert "Section A–A · sheet A-301" in to_svg(section(lay, a))
    el = to_svg(row_elevation(lay, "a"))
    assert el.count("waterfall") == 8  # each of four racks drops from both tiers
    assert "Cold aisle containment: door" in el
    assert "waterfall" not in to_svg(row_elevation(lay, "a", drops=False))
    with pytest.raises(ValueError):
        ElevationMark("3", "a", "top")
    with pytest.raises(ValueError):
        floor_plan(lay, elevations=[ElevationMark("4", "zz")])


def test_views_are_on_standard_layers():
    lay = hall()
    lay.perforate()
    lay.containment = [Containment("a", "b", "cold")]
    cut = SectionLine("A", (1500, 0), (1500, 9600))
    for d in (row_elevation(lay, "a", "front"), section(lay, cut)):
        names = [n.name for n in d.layer_tree()]
        assert names[0] == "spaces" and "equipment" in names and names[-1] == "notes", names
        assert "0" not in names  # everything is on a named layer
