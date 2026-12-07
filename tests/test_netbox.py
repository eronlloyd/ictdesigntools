import json

from ictdesigntools.spaces.floor import Floor, Grid, Layout, RackGroup, RackRole, Space, rect
from ictdesigntools.spaces.netbox import from_netbox, slugify, to_netbox
from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type

CAB = "generic-cabinet-42u-600x1070"


def layout():
    fl = Floor("Data hall 1", rect(0, 0, 12000, 9600), grids=(Grid(),), code="1DC")
    mda = Space("mda", "Main distribution area", rect(0, 0, 3000, 9600))
    eda = Space("eda", "Equipment distribution area", rect(3000, 0, 9000, 9600), served_by=mda)
    lay = Layout(fl, [mda, eda])
    srv = RackRole("server", "Server", "#6250d6")
    racks = [Rack(rack_type(CAB), [Device(device_type("server-2u"), 10, name="web-1")])
             for _ in range(3)]  # fmt: skip
    lay.row(racks, (3600, 1330), "south", RackGroup("row-a", "Row A"), role=srv, space=eda,
            tags=("pod-1",))  # fmt: skip
    lay.place(Rack(rack_type(CAB), name="MDA-01"), 1200, 1330, facing="east", space=mda)
    return lay


def test_slugify():
    assert slugify("Data hall 1 · Row A") == "data-hall-1-row-a"
    assert slugify("···") == "x"


def test_to_netbox():
    data = to_netbox(layout(), "hq", status="planned")
    json.dumps(data)  # plain data
    assert [loc["slug"] for loc in data["locations"]] == [
        "data-hall-1", "data-hall-1-main-distribution-area",
        "data-hall-1-equipment-distribution-area",
    ]  # fmt: skip
    eda = data["locations"][2]
    assert eda["parent"] == "data-hall-1"
    assert eda["custom_fields"]["served_by"] == "data-hall-1-main-distribution-area"
    assert [r["name"] for r in data["racks"]] == ["1DC.AG04", "1DC.AH04", "1DC.AI04", "MDA-01"]
    r = data["racks"][0]
    assert (r["group"], r["role"], r["status"], r["tags"]) == ("row-a", "server", "planned",
                                                               ["pod-1"])  # fmt: skip
    assert r["custom_fields"] == {"plan_x_mm": 3600, "plan_y_mm": 1330, "facing": "south",
                                  "grid_location": "AG04", "clearance": None}  # fmt: skip
    assert data["rack_types"][0]["outer_unit"] == "mm"
    d = data["devices"][0]
    assert (d["rack"], d["device_type"], d["position"], d["name"]) == (
        "1DC.AG04", "server-2u", 10, "web-1")  # fmt: skip


def test_round_trip():
    lay = layout()
    back = from_netbox(to_netbox(lay, "hq"), lay.floor)
    assert [(p.x, p.y, p.facing) for p in back.racks] == [(p.x, p.y, p.facing) for p in lay.racks]
    assert [p.rack.name for p in back.racks] == ["", "", "", "MDA-01"]
    assert [len(p.rack.devices) for p in back.racks] == [1, 1, 1, 0]
    assert back.racks[0].group.slug == "row-a" and back.racks[0].role.color == "#6250d6"
    mda, eda = back.spaces
    assert (mda.kind, eda.kind, eda.served_by is mda) == ("mda", "eda", True)
    assert eda.outline == lay.spaces[1].outline
    assert back.racks[0].space is eda
    assert back.check() == lay.check()


def test_racks_without_a_place_are_left_out():
    lay = layout()
    data = to_netbox(lay, "hq")
    data["racks"][0]["custom_fields"] = {}
    assert len(from_netbox(data, lay.floor).racks) == 3


def test_round_trip_keeps_kinds_heights_names_and_types():
    from ictdesigntools.spaces.clearances import clearance
    from ictdesigntools.spaces.racks import RackType

    fl = Floor("Room", rect(0, 0, 6000, 6000))  # no tile grid: racks named by their model
    er = Space("entrance-room", "ER", rect(0, 0, 3000, 3000), floor_mm=-300, min_area_m2=3)
    lay = Layout(fl, [er])
    own = RackType("Own frame", 42, "4-post-frame", slug="")  # not in the library's data
    lay.place(Rack(rack_type(CAB), [Device(device_type("server-2u"), 10)]), 0, 0, space=er,
              clearance=clearance("tia-569-equipment-room"))  # fmt: skip
    lay.place(Rack(rack_type(CAB), [Device(device_type("server-2u"), 20)]), 600, 0)
    lay.place(Rack(own), 1200, 0)
    data = to_netbox(lay, "hq")
    names = [r["name"] for r in data["racks"]]
    assert len(set(names)) == 3 and names[1].endswith("(2)")
    back = from_netbox(data, fl)
    (sp,) = back.spaces
    assert (sp.kind, sp.floor_mm, sp.min_area_m2) == ("entrance-room", -300, 3)
    assert [[d.position for d in p.rack.devices] for p in back.racks] == [[10], [20], []]
    assert back.racks[0].clearance.slug == "tia-569-equipment-room"
    assert back.racks[2].rack.rack_type.model == "Own frame"


def test_entrance_and_equipment_rooms_keep_their_kind():
    fl = Floor("Hall", rect(0, 0, 9000, 6000))
    er = Space("entrance-room", "Entrance room", rect(0, 0, 3000, 3000))
    eq = Space("equipment-room", "Equipment room", rect(3000, 0, 3000, 3000), served_by=er)
    back = from_netbox(to_netbox(Layout(fl, [er, eq]), "hq"), fl)
    assert [s.kind for s in back.spaces] == ["entrance-room", "equipment-room"]
