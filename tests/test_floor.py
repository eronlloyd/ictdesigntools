import pytest

from ictdesigntools.draw import to_svg
from ictdesigntools.spaces.clearances import Clearance, clearance
from ictdesigntools.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Layout,
    Pathway,
    PlacedRack,
    RackGroup,
    RackRole,
    Space,
    Structure,
    capacity,
    floor_plan,
    pack,
    polygon_area,
    rect,
)
from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type

CAB = "generic-cabinet-42u-600x1070"
COLD = Clearance(1200, 900, name="cold aisle")


def cab(name=""):
    return Rack(rack_type(CAB), name=name)


def room(**kw):
    kw.setdefault("grids", (Grid(),))
    return Floor("Room", rect(0, 0, 12000, 9600), **kw)


class TestGrid:
    def test_tia_606_locations(self):
        g = Grid()
        assert g.location(0, 0) == "AA01"
        assert g.location(650, 1250) == "AB03"
        assert g.location(26 * 600 + 1, 1) == "BA01"
        assert g.point("AB03") == (600, 1200)

    def test_column_grid(self):
        g = Grid("Columns", pitch=7200, pitch_y=6600, kind="columns")
        assert g.location(8000, 7000) == "B-2"
        assert (g.x_label(0), g.y_label(2)) == ("1", "C")

    def test_snap_and_lines(self):
        g = Grid(origin=(100, 0))
        assert g.snap(1000) == 1300 and g.on_line(700) and not g.on_line(750)
        xs, ys = g.lines((0, 0, 1300, 600))
        assert [x for _, x in xs] == [100, 700, 1300] and [y for _, y in ys] == [0, 600]

    def test_bad_grids(self):
        with pytest.raises(ValueError):
            Grid(pitch=0)
        with pytest.raises(ValueError):
            Grid(kind="hex")
        with pytest.raises(ValueError):
            Grid().point("12")


class TestFloor:
    def test_areas(self):
        fl = room(keepouts=[Keepout("Column", rect(5700, 4500, 600, 600), "column")])
        assert fl.area_m2 == 115.2 and fl.net_area_m2 == pytest.approx(114.84)

    def test_l_shaped_floor(self):
        outline = ((0, 0), (6000, 0), (6000, 3000), (3000, 3000), (3000, 6000), (0, 6000))
        assert polygon_area(outline) == 27e6
        fl = Floor("L", outline)
        assert fl.free((0, 0, 1000, 1000)) and not fl.free((2500, 2500, 3500, 3500))
        assert not fl.free((4000, 4000, 4500, 4500))

    def test_space_kinds(self):
        s = Space("mda", "MDA", rect(0, 0, 4800, 4800))
        assert s.abbreviation == "MDA" and s.area_m2 == 23.04
        assert s.holds((0, 0, 600, 1070)) and not s.holds((4500, 0, 5100, 1070))
        with pytest.raises(ValueError, match="Unknown space kind"):
            Space("lobby", "Lobby", rect(0, 0, 1, 1))


class TestPlacement:
    @pytest.mark.parametrize(("facing", "size", "front_right"), [
        ("south", (600, 1070), (600, 1070)),
        ("north", (600, 1070), (0, 0)),
        ("east", (1070, 600), (1070, 0)),
        ("west", (1070, 600), (0, 600)),
    ])  # fmt: skip
    def test_footprint_and_front_right_corner(self, facing, size, front_right):
        p = PlacedRack(cab(), 0, 0, facing=facing)
        assert p.size == size
        assert p.front_right == pytest.approx(front_right)

    def test_clearance_zones_follow_the_facing(self):
        south = dict(PlacedRack(cab(), 0, 0, "south", clearance=COLD).zones())
        assert south["front"] == (0, 1070, 600, 2270) and south["rear"] == (0, -900, 600, 0)
        east = dict(PlacedRack(cab(), 0, 0, "east", clearance=COLD).zones())
        assert east["front"] == (1070, 0, 2270, 600)

    def test_row_and_location(self):
        lay = Layout(room())
        row = lay.row([cab() for _ in range(3)], (1200, 1330), "south", RackGroup("a", "Row A"))
        assert [p.x for p in row] == [1200, 1800, 2400]
        assert [lay.location(p) for p in row] == ["AC04", "AD04", "AE04"]
        assert lay.label(row[0]) == "AC04"

    def test_select_by_netbox_fields(self):
        lay = Layout(room())
        net = RackRole("network", "Network")
        lay.row([cab(), cab()], (0, 1330), group=RackGroup("a", "Row A"), role=net,
                status="active", tags=("pod-1",))  # fmt: skip
        lay.place(cab(), 0, 6000, status="planned")
        assert len(lay.select(group="a")) == 2
        assert len(lay.select(role="Network", status="active", tag="pod-1")) == 2
        assert len(lay.select(status="planned")) == 1

    def test_bad_fields(self):
        with pytest.raises(ValueError):
            PlacedRack(cab(), 0, 0, facing="up")
        with pytest.raises(ValueError):
            PlacedRack(cab(), 0, 0, status="broken")


class TestCheck:
    def kinds(self, lay):
        return sorted({p.kind for p in lay.check()})

    def test_a_good_layout_passes(self):
        lay = Layout(room())
        lay.row([cab() for _ in range(4)], (1200, 1330), "south", RackGroup("a", "A"),
                clearance=COLD)  # fmt: skip
        lay.row([cab() for _ in range(4)], (1200, 3600), "north", RackGroup("b", "B"),
                clearance=COLD)  # fmt: skip
        assert lay.check() == []
        ((a, b, kind, width, _),) = lay.aisles()
        assert (a, b, kind, width) == ("a", "b", "cold", 1200)

    def test_each_problem(self):
        fl = room(keepouts=[Keepout("Column", rect(3000, 3000, 600, 600), "column")],
                  structure=Structure(1.0))  # fmt: skip
        lay = Layout(fl, pathways=[Pathway("Tray", ((0, 100), (100, 100)))])
        mda = Space("mda", "MDA", rect(0, 0, 1000, 1000))
        heavy = Rack(rack_type(CAB), [Device(device_type("ups-2u"), u) for u in range(1, 40, 2)])
        lay.place(heavy, 11500, 0)  # off the floor's east edge
        lay.place(cab(), 3000, 2800)  # on the column
        lay.place(cab(), 3300, 2800)  # overlaps the last
        lay.place(cab(), 6000, 100, clearance=COLD, space=mda)  # rear clearance off the floor
        lay.row([cab(), cab()], (8000, 5000), "south", RackGroup("r", "R"))
        lay.place(cab(), 9200, 5050, group=RackGroup("r", "R"))  # out of line, off grid
        assert self.kinds(lay) == ["alignment", "clearance", "floor", "grid", "keepout", "load",
                                   "overlap", "pathway", "space"]  # fmt: skip
        assert any(p.warning for p in lay.check())

    def test_clearance_blocked_by_a_rack(self):
        lay = Layout(room())
        lay.place(cab(), 0, 1330, clearance=COLD)
        lay.place(cab(), 0, 2530, facing="south")
        (p,) = lay.check()
        assert p.kind == "clearance" and "front clearance is blocked" in p.message


class TestCapacity:
    def test_rows_on_an_empty_floor(self):
        lay = Layout(room())
        found = capacity(lay, cab(), COLD)
        assert found and all(c.count == 20 for c in found)
        assert all(c.y % 600 == 0 for c in found)

    def test_keepouts_split_rows(self):
        fl = room(keepouts=[Keepout("Column", rect(5700, 0, 600, 9600), "column")])
        found = capacity(Layout(fl), cab(), COLD)
        assert {c.count for c in found} == {9}

    def test_pack_alternates_facings(self):
        rows = pack(Layout(room()), cab(), COLD)
        assert [r.facing for r in rows][:3] == ["south", "north", "south"]
        assert rows[1].y - rows[0].y == 1200  # the cold aisle
        footprints = [b for r in rows for b in r.boxes()]
        assert len(footprints) == sum(r.count for r in rows)

    def test_pack_in_a_space(self):
        lay = Layout(room())
        eda = Space("eda", "EDA", rect(6000, 0, 6000, 9600))
        rows = pack(lay, cab(), COLD, space=eda)
        assert rows and all(r.x0 >= 6000 for r in rows)

    def test_only_rows_facing_north_or_south(self):
        with pytest.raises(ValueError):
            capacity(Layout(room()), cab(), facing="east")


def test_floor_plan_draws_everything():
    fl = room(keepouts=[Keepout("PDU", rect(10800, 8400, 1200, 1200), "electrical")],
              grids=(Grid(), Grid("Columns", pitch=6000, kind="columns")))  # fmt: skip
    lay = Layout(fl, [Space("eda", "EDA", rect(0, 0, 12000, 9600))], name="Plan")
    lay.row([cab() for _ in range(4)], (1200, 1330), "south", RackGroup("a", "Row A"),
            role=RackRole("server", "Server", "#6250d6"), clearance=COLD)  # fmt: skip
    lay.row([cab() for _ in range(4)], (1200, 3600), "north", RackGroup("b", "Row B"),
            clearance=COLD)  # fmt: skip
    lay.pathways.append(Pathway("Ladder", ((600, 800), (4000, 800)), 450, 2700))
    svg = to_svg(floor_plan(lay, candidates=capacity(lay, cab(), COLD)[:1]))
    for text in (
        "Row A",
        "COLD AISLE",
        "AC04",
        "EDA · EDA",
        "Ladder · 450 wide",
        "N",
        "Possible rack position",
        "Server",
    ):
        assert text in svg, text
    assert to_svg(floor_plan(lay, color_by="status", show=lay.select(group="a")))
    assert clearance("generic-cold-aisle").front_mm == 1200
