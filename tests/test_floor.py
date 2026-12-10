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
        # past Z the lines go on as AA, AB …, never back to A
        assert [g.y_label(j) for j in (25, 26, 27)] == ["Z", "AA", "AB"]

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
        assert self.kinds(lay) == ["alignment", "clearance", "floor", "grid", "height", "keepout",
                                   "load", "overlap", "pathway", "space"]  # fmt: skip
        assert any(p.warning for p in lay.check())

    def test_loads_per_caster(self):
        heavy = Rack(rack_type(CAB), [Device(device_type("ups-2u"), u) for u in range(1, 40, 2)])
        lay = Layout(room(structure=Structure(50.0, concentrated_kn=1.0, rolling_kn=1.0)))
        lay.place(heavy, 1200, 1200)
        msgs = [p.message for p in lay.check() if p.kind == "load"]
        assert len(msgs) == 2 and "concentrated" in msgs[0] and "rolling" in msgs[1]

    def test_tile_seam(self):
        lay = Layout(room())
        lay.place(cab(), 1500, 1330)  # front on a tile edge, sides off the tile lines
        assert [p.kind for p in lay.check()] == ["grid"]
        assert lay.check()[0].warning

    def test_spaces_and_hierarchy(self):
        er = Space("entrance-room", "ER", rect(0, 0, 3000, 3000))
        mda = Space("mda", "MDA", rect(3000, 0, 3000, 3000), served_by=er)
        eda = Space("eda", "EDA", rect(6000, 0, 6000, 9600), served_by=mda, min_area_m2=80)
        zda = Space("zda", "ZDA", rect(9000, 0, 1200, 1200), parent=eda, served_by=er)
        hda = Space("hda", "HDA", rect(2400, 2400, 1200, 1200), served_by=mda)
        lay = Layout(room(), [er, mda, eda, zda, hda])
        msgs = [p.message for p in lay.check()]
        assert "EDA is 57.6 m², less than the 80 m² it needs." in msgs
        assert any(m.startswith("ZDA (ZDA) is cabled from ER (ER)") for m in msgs)
        assert sum("overlap" in m for m in msgs) == 2  # the HDA overlaps the ER and the MDA
        assert not any("EDA and ZDA" in m for m in msgs)  # nested

    def test_a_missing_source(self):
        lay = Layout(room(), [Space("entrance-room", "ER", rect(0, 0, 3000, 3000)),
                              Space("mda", "MDA", rect(3000, 0, 3000, 3000))])  # fmt: skip
        (p,) = lay.check()
        assert p.kind == "hierarchy" and "has no space it is cabled from" in p.message

    def test_perforated_tiles(self):
        lay = Layout(room())
        lay.row([cab() for _ in range(4)], (1200, 1330), "south", RackGroup("a", "A"),
                clearance=COLD)  # fmt: skip
        lay.row([cab() for _ in range(4)], (1200, 3600), "north", RackGroup("b", "B"),
                clearance=COLD)  # fmt: skip
        tiles = lay.perforate()
        assert len(tiles) == 8  # one row of tiles in front of each row of four
        assert all(2400 < y < 3600 for _, y in tiles)
        assert lay.check() == []
        lay.perforated.append((1500, 5000))
        (p,) = lay.check()
        assert p.kind == "airflow" and "AC09" in p.message and p.warning
        with pytest.raises(ValueError):
            Layout(room(grids=())).perforate()

    def test_power_separation(self):
        lay = Layout(room(ceiling_mm=3600), power_separation_mm=300, pathways=[
            Pathway("Ladder", ((0, 1000), (6000, 1000)), 400, 2700),
            Pathway("Busway", ((0, 1400), (6000, 1400)), 200, 2700, service="power"),
            Pathway("Busway 2", ((0, 1000), (6000, 1000)), 200, 3200, service="power"),
        ])  # fmt: skip
        msgs = [p.message for p in lay.check()]
        assert msgs == ["Ladder is 100 mm from Busway; keep 300 mm between telecom and power."]

    def test_row_ends_across_an_aisle(self):
        lay = Layout(room())
        lay.row([cab() for _ in range(4)], (1200, 1330), "south", RackGroup("a", "A"))
        lay.row([cab() for _ in range(3)], (1200, 3600), "north", RackGroup("b", "B"))
        assert self.kinds(lay) == ["alignment"]

    def test_rows_facing_east_and_west(self):
        lay = Layout(Floor("F", rect(0, 0, 12000, 12000), grids=(Grid(),)))
        lay.row([cab() for _ in range(4)], (1330, 1200), "east", RackGroup("a", "A"),
                clearance=COLD)  # fmt: skip
        lay.row([cab() for _ in range(4)], (3600, 1200), "west", RackGroup("b", "B"),
                clearance=COLD)  # fmt: skip
        lay.row([cab() for _ in range(4)], (6130, 1200), "east", RackGroup("c", "C"))
        assert lay.aisles() == [("a", "b", "cold", 1200, (2400, 1200, 3600, 3600)),
                                ("b", "c", "hot", 1460, (4670, 1200, 6130, 3600))]  # fmt: skip
        tiles = lay.perforate()
        assert len(tiles) == 8  # one column of tiles in front of each row of four
        assert all(2400 < x < 3600 and 1200 < y < 3600 for x, y in tiles)
        assert lay.check() == []
        lay.perforated.append((5100, 2100))  # in the hot aisle
        (p,) = lay.check()
        assert p.kind == "airflow" and "is not in a cold aisle" in p.message

    def test_containment_and_row_ends_facing_east_and_west(self):
        from ictdesigntools.spaces.hall import Containment

        lay = Layout(Floor("F", rect(0, 0, 12000, 12000), grids=(Grid(),)))
        lay.row([cab() for _ in range(4)], (1330, 1200), "east", RackGroup("a", "A"))
        lay.row([cab() for _ in range(3)], (3600, 1200), "west", RackGroup("b", "B"))
        assert Containment("a", "b").box(lay) == (2400, 1200, 3600, 3000)
        assert any("Rows a and b across the cold aisle" in p.message for p in lay.check())

    def test_identifiers(self):
        lay = Layout(room(code="1DC"))
        p = lay.place(cab(), 1200, 1330)
        assert (lay.location(p), lay.identifier(p)) == ("AC04", "1DC.AC04")
        assert Layout(room()).identifier(p) == "AC04"
        assert Layout(room(grids=())).identifier(p) == ""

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

    def test_rows_facing_east_and_west(self):
        lay = Layout(room())
        found = capacity(lay, cab(), COLD, facing="east")
        assert found and all(c.facing == "east" and c.axis == "y" for c in found)
        assert {c.count for c in found} == {16}  # 9600 / 600
        rows = pack(lay, cab(), COLD, axis="y")
        assert [r.facing for r in rows][:2] == ["east", "west"]
        assert all(b[3] <= 9600 for r in rows for b in r.boxes())

    def test_bad_facing(self):
        with pytest.raises(ValueError):
            capacity(Layout(room()), cab(), facing="up")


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
    lay.perforate()
    svg = to_svg(floor_plan(lay, dimensions=True, labels="identifier", title="Setting out"))
    for text in ("Setting out", "Perforated tile", "1200"):
        assert text in svg, text
    assert clearance("generic-cold-aisle").front_mm == 1200


def test_floor_plan_as_dxf():
    pytest.importorskip("ezdxf")
    from ictdesigntools.draw.dxf import to_dxf

    lay = Layout(room(code="1DC"))
    lay.row([cab() for _ in range(2)], (1200, 1330), "south", RackGroup("a", "Row A"))
    data = to_dxf(floor_plan(lay, labels="identifier"))
    assert b"1DC.AC04" in data and b"LWPOLYLINE" in data


def test_capacity_keeps_clearances_off_placed_racks():
    lay = Layout(room())
    lay.place(cab(), 0, 3600)
    for c in capacity(lay, cab(), COLD):
        front = (c.x0, c.y, c.x1, c.y + COLD.front_mm)
        assert not any(front[0] < p.box[2] and p.box[0] < front[2] and front[1] < p.box[3]
                       and p.box[1] < front[3] for p in lay.racks)  # fmt: skip


def test_a_busway_is_not_a_cable_pathway():
    lay = Layout(room(), pathways=[Pathway("Busway", ((0, 1865), (6000, 1865)), 200, 2400,
                                           service="power")])  # fmt: skip
    lay.place(cab(), 1200, 1330)
    assert [p.kind for p in lay.check()] == ["pathway"]


def test_plan_is_on_standard_layers():
    fl = Floor("Hall", rect(0, 0, 12000, 9600), grids=(Grid(),))
    lay = Layout(fl, [Space("eda", "EDA", rect(0, 0, 12000, 9600))], name="Plan")
    lay.row([cab() for _ in range(4)], (1200, 1330), "south", RackGroup("a", "Row A"),
            clearance=COLD)  # fmt: skip
    lay.pathways.append(Pathway("Ladder", ((600, 800), (4000, 800)), 450, 2700))
    tree = floor_plan(lay, dimensions=True).layer_tree()
    names = [n.name for n in tree]
    assert names == ["spaces", "grid", "equipment", "pathways", "notes"]
    subs = {s.name for n in tree for s in n.walk()}
    for annotated in ("spaces/labels", "spaces/dimensions", "grid/labels", "equipment/labels",
                      "equipment/dimensions", "pathways/labels"):  # fmt: skip
        assert annotated in subs, annotated
