import pytest

from ictdesigntools.draw import to_svg
from ictdesigntools.spaces.floor import Floor, Grid, Layout, Pathway, floor_plan, rect
from ictdesigntools.spaces.racks import Rack, rack_type
from ictdesigntools.spaces.routes import drops, lengths, route

CAB = "generic-cabinet-42u-600x1070"


def hall():
    lay = Layout(Floor("Room", rect(0, 0, 12000, 9600), grids=(Grid(),)))
    cab = Rack(rack_type(CAB))  # 2000 mm tall: 700 mm up to a tray at 2700 mm
    a = lay.place(cab, 1200, 1330)
    b = lay.place(cab, 6000, 1330)
    c = lay.place(cab, 6000, 6130)
    lay.pathways += [
        Pathway("Row 1", ((600, 1865), (9000, 1865)), 300, 2700),
        Pathway("Spine", ((9000, 1865), (9000, 6665)), 450, 2900),
        Pathway("Row 2", ((3000, 6665), (9000, 6665)), 300, 2700),
        Pathway("Busway", ((600, 1865), (9000, 1865)), 200, 3300, service="power"),
    ]
    return lay, a, b, c


def test_drops():
    lay, _a, _b, _c = hall()
    found = drops(lay)
    assert {(d.rack, d.pathway) for d in found} == {(0, "Row 1"), (1, "Row 1"), (2, "Row 2")}
    assert all(d.vertical_mm == 700 for d in found)
    assert next(d.point for d in found if d.rack == 0) == (1500, 1865)


def test_route_along_one_pathway():
    lay, a, b, _ = hall()
    r = route(lay, a, b, slack_m=3)
    assert (r.horizontal_m, r.vertical_m, r.slack_m, r.length_m) == (4.8, 1.4, 6.0, 12.2)
    assert r.pathways == ("Row 1",)


def test_route_through_a_junction_with_a_rise():
    lay, a, _, c = hall()
    r = route(lay, a, c)
    assert r.pathways == ("Row 1", "Spine", "Row 2")
    assert r.horizontal_m == pytest.approx((9000 - 1500 + 4800 + 9000 - 6300) / 1000)
    assert r.vertical_m == pytest.approx(1.4 + 0.4)  # up 200 into the spine and down again
    assert (r.points[0], r.points[-1]) == ((1500, 1865), (6300, 6665))  # the racks' centres


def test_lengths_and_errors():
    lay, a, _b, c = hall()
    lay.place(Rack(rack_type(CAB)), 10200, 8400)  # no pathway over it
    found = lengths(lay, a)
    assert [r.a for r in found] == [1, 2]
    with pytest.raises(ValueError, match="no pathway"):
        route(lay, a, 3)
    lay.pathways = lay.pathways[:1] + lay.pathways[2:]  # take the spine away
    with pytest.raises(ValueError, match="No pathway route"):
        route(lay, a, c)


def test_drawn():
    lay, a, _, c = hall()
    svg = to_svg(floor_plan(lay, routes=[route(lay, a, c)], drops=True))
    assert "Drop-out" in svg and "m</text>" in svg


def two_racks():
    lay = Layout(Floor("F", rect(0, 0, 12000, 9600)))
    a = lay.place(Rack(rack_type(CAB), name="A"), 1200, 1330)
    b = lay.place(Rack(rack_type(CAB), name="B"), 6000, 1330)
    return lay, a, b


def test_the_end_drop_counts_when_choosing_the_route():
    lay, a, b = two_racks()
    lay.pathways.append(Pathway("T1", ((1500, 1865), (1500, 3000), (6300, 3000), (6300, 1865)),
                                300, 2700))  # fmt: skip
    alone = route(lay, a, b).length_m
    lay.pathways.append(Pathway("T2", ((1500, 2700), (6100, 2700), (6100, 1865)), 300, 3300))
    assert route(lay, a, b).length_m == alone == 8.47


def test_no_riser_between_overhead_and_underfloor():
    lay, a, b = two_racks()
    lay.pathways += [
        Pathway("OH", ((1500, 1865), (4000, 1865)), 300, 2700),
        Pathway("UF", ((4000, 1865), (9000, 1865)), 300, -600, "underfloor"),
    ]
    with pytest.raises(ValueError, match="No pathway route"):
        route(lay, a, b)


def test_pathways_with_the_same_name():
    lay, a, b = two_racks()
    lay.pathways += [Pathway("Tray", ((600, 1865), (9000, 1865)), 300, 2700),
                     Pathway("Tray", ((600, 6000), (9000, 6000)), 300, 2700)]  # fmt: skip
    assert route(lay, a, b).pathways == ("Tray",)
