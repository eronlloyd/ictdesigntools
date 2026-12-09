"""The cross-connect map: rooms, cables numbered by their ports, the schedule and circuits."""

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.connections import Plant, Termination
from ictdesigntools.schematic.models import _ports, from_plant
from ictdesigntools.schematic.telecom import Link, PatchPanel, Room, Switch
from ictdesigntools.spaces.racks import Device, DeviceType, PortTemplate, Rack, rack_type
from ictdesigntools.spaces.racks import device_type as catalog

SWITCH = DeviceType("Switch", front_ports=(PortTemplate("lc", 8),))
CORD = assembly("lc-lc-duplex-om4-2m")
TRUNK = assembly("mpo12-trunk-om4-15m")


def rooms():
    rt, fe = rack_type("generic-4-post-42u"), catalog("fiber-enclosure-1u")
    return {"MDA": [Rack(rt, [Device(fe, 40, name="FE-1"), Device(SWITCH, 38, name="SW-1")],
                         name="R1")],
            "TR": [Rack(rt, [Device(fe, 40, name="FE-2"), Device(SWITCH, 38, name="SW-2")],
                        name="R2")]}  # fmt: skip


def plant(reverse=False):
    p = Plant.from_racks([r for rs in rooms().values() for r in rs])
    p.connect([("SW-1", "front", "1"), ("SW-1", "front", "2")],
              [("FE-1", "front", "1"), ("FE-1", "front", "2")], CORD)  # fmt: skip
    p.connect([("FE-1", "rear", "MPO 1")], [("FE-2", "rear", "MPO 1")], TRUNK, length=40)
    far = ["12", "11"] if reverse else ["11", "12"]
    p.connect([("FE-2", "front", n) for n in far],
              [("SW-2", "front", "1"), ("SW-2", "front", "2")], CORD)  # fmt: skip
    return p


CIRCUIT = [(Termination("SW-1", "front", "1"), Termination("SW-1", "front", "2"))]


def texts(d):
    return [getattr(e, "text", "") for e in d.elements]


def test_port_labels():
    t = [Termination("P", "front", str(n)) for n in (3, 4, 5)]
    assert _ports(t) == "front 3–5"
    assert _ports(t[:2]) == "front 3, 4"
    assert _ports([Termination("P", "rear", "MPO 1")]) == "rear MPO 1"


def test_map_draws_rooms_devices_and_numbered_cables():
    d = from_plant(plant(), rooms(), circuits=CIRCUIT)
    assert sorted(e.text for e in d.elements if isinstance(e, Room)) == ["MDA", "TR"]
    assert {e.id for e in d.elements if isinstance(e, PatchPanel)} == {"FE-1", "FE-2"}
    assert {e.id for e in d.elements if isinstance(e, Switch)} == {"SW-1", "SW-2"}
    assert {e.id for e in d.elements if isinstance(e, Link) and e.id} == {"C1", "C2", "C3"}
    found = texts(d)
    assert {"C2 rear MPO 1", "C1 front 1, 2", "R1", "R2"} <= set(found)
    assert "MPO-12 trunk OM4, 15 m" in found and "40 m" in found
    assert "SW-1 front 1/2 to SW-2 front 2/1, crossed" in found
    assert not any(e.layer_name == "checks" for e in d.elements)


def test_uncrossed_circuit_and_plant_problems_are_flagged():
    p = plant(reverse=True)
    p.connect([("SW-2", "front", "3")], [("FE-2", "front", "11")], CORD)  # 11 is in use
    d = from_plant(p, rooms(), circuits=CIRCUIT)
    found = texts(d)
    assert any(t.endswith("not crossed") for t in found)
    listed = " ".join(t for t in found if t[:1].isdigit() and ". " in t)
    assert "cabled twice" in listed and "does not cross" in listed


def test_devices_in_no_room_get_a_column():
    d = from_plant(plant(), {"MDA": rooms()["MDA"]})
    assert "Not in a room" in [e.text for e in d.elements if isinstance(e, Room)]
    d = from_plant(plant())
    assert not [e for e in d.elements if isinstance(e, Room)]
