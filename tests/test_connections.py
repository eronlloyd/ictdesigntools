from dataclasses import replace

import pytest

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.connections import Cable, Plant, Termination
from ictdesigntools.spaces.racks import (
    Device,
    DeviceType,
    PortTemplate,
    Rack,
    device_type,
    rack_type,
)

PANEL = device_type("fiber-enclosure-1u")  # 48 LC front ports, 4 MPO-12 rear ports
SWITCH = DeviceType("Switch", front_ports=(PortTemplate("lc", 8),))
CORD = assembly("lc-lc-duplex-om4-2m")  # type B
TRUNK = assembly("mpo12-trunk-om4-15m")  # type B


def plant():
    p = Plant({"P1": PANEL, "P2": PANEL, "S1": SWITCH, "S2": SWITCH})
    p.connect([("P1", "rear", "MPO 1")], [("P2", "rear", "MPO 1")], TRUNK)
    return p


def ends(p, device, port):
    return str(p.trace(Termination(device, "front", port))[-1])


def test_trace_crosses_the_trunk_by_its_polarity():
    p = plant()
    steps = p.trace(Termination("P1", "front", "13"))  # MPO 2: no trunk there
    assert [str(s) for s in steps] == ["P1 front 13", "P1 rear MPO 2.1"]
    assert ends(p, "P1", "1") == "P2 front 12"
    assert ends(p, "P2", "12") == "P1 front 1"
    assert p.trace(Termination("P1", "front", "1"))[2].cable == 0


def test_duplex_channel_needs_an_odd_number_of_flips():
    p = plant()
    p.connect([("S1", "front", "1"), ("S1", "front", "2")],
              [("P1", "front", "1"), ("P1", "front", "2")], CORD)  # fmt: skip
    tx, rx, crossed = p.duplex(Termination("S1", "front", "1"), Termination("S1", "front", "2"))
    assert (str(tx), str(rx)) == ("P2 front 11", "P2 front 12")
    assert not crossed  # a B cord and a B trunk: straight through
    p.connect([("P2", "front", "11"), ("P2", "front", "12")],
              [("S2", "front", "1"), ("S2", "front", "2")], CORD)  # fmt: skip
    tx, rx, crossed = p.duplex(Termination("S1", "front", "1"), Termination("S1", "front", "2"))
    assert (str(tx), str(rx)) == ("S2 front 2", "S2 front 1")
    assert crossed  # three flips: transmit meets receive


def test_a_type_a_trunk_keeps_lanes():
    p = Plant({"P1": PANEL, "P2": PANEL})
    straight = assembly("mpo12-trunk-om4-15m")
    p.connect([("P1", "rear", "MPO 1")], [("P2", "rear", "MPO 1")], replace(straight, polarity="A"))
    assert ends(p, "P1", "5") == "P2 front 5"


def test_a_breakout_lands_each_lane_on_its_leg():
    lc8 = DeviceType("Leaf", front_ports=(PortTemplate("lc", 8),))
    mpo = DeviceType("Spine", front_ports=(PortTemplate("mpo", 1, "MPO {n}", positions=8),))
    p = Plant({"S": mpo, "L": lc8})
    p.connect([("S", "front", "MPO 1")], [("L", "front", str(n)) for n in range(1, 9)],
              assembly("mpo8-lc-breakout-os2-5m"))  # fmt: skip
    assert p.problems() == [], p.problems()
    assert str(p.trace(Termination("S", "front", "MPO 1"), 3)[-1]) == "L front 3"


def test_problems():
    p = plant()
    p.connect([("P1", "rear", "MPO 1")], [("P2", "rear", "MPO 2")], TRUNK)  # MPO 1 again
    p.connect([("P1", "front", "1"), ("P1", "front", "2")],
              [("P1", "rear", "MPO 3")], CORD)  # LC plugs on an MPO port  # fmt: skip
    p.connect([("P9", "front", "1")], [("P1", "front", "99")])
    p.connect([("P1", "front", "40")], [("P1", "rear", "MPO 4")])  # 1 position against 12
    p.connect([("S1", "front", "3"), ("S1", "front", "4")], [("S2", "front", "3")])
    kinds = [x.kind for x in p.problems()]
    assert kinds.count("double") == 1
    assert "connector" in kinds and "count" in kinds and "positions" in kinds
    assert kinds.count("unknown") == 2
    assert plant().problems() == []


def test_polished_port_types_must_match():
    apc = DeviceType("APC panel", front_ports=(PortTemplate("lc-apc", 2),))
    upc = DeviceType("UPC panel", front_ports=(PortTemplate("lc-upc", 2),))
    p = Plant({"A": apc, "U": upc})
    p.connect([("U", "front", "1"), ("U", "front", "2")],
              [("A", "front", "1"), ("A", "front", "2")], CORD)  # UPC plugs  # fmt: skip
    found = p.problems()
    assert [x.kind for x in found] == ["connector", "connector"]
    assert all("A front" in x.message for x in found)


def test_cable_fields_are_netboxs():
    t1, t2 = Termination("P1", "front", "1"), Termination("P2", "front", "1")
    assert t1.object_type == "dcim.frontport"
    c = Cable((t1,), (t2,), CORD)
    assert c.cable_type == "mmf-om4" and c.cable_length == (2, "m")
    with pytest.raises(ValueError):
        Cable((t1,), (t2,), status="live")
    with pytest.raises(ValueError):
        Cable((t1,), (t2,), type="fiber")
    with pytest.raises(ValueError):
        Cable((t1,), (t1,))
    with pytest.raises(ValueError):
        Cable((), (t2,))
    with pytest.raises(ValueError):
        Termination("P1", "side", "1")


def test_from_racks_needs_unique_names():
    r = Rack(rack_type("generic-4-post-42u"), [Device(PANEL, 40, name="P1"),
                                               Device(PANEL, 39, name="P2")])  # fmt: skip
    assert set(Plant.from_racks([r]).devices) == {"P1", "P2"}
    with pytest.raises(ValueError, match="named"):
        Plant.from_racks([r, r])


def test_a_duplex_interface_takes_both_plugs_of_a_duplex_cord():
    # One port with two positions (transmit, receive) meets a cord's two LC plugs in order.
    switch = DeviceType("Switch", 1, front_ports=(PortTemplate("lc", 4, "Eth{n}", positions=2),))
    p = Plant({"P1": PANEL, "S1": switch})
    p.connect(
        [("S1", "front", "Eth1")],
        [("P1", "front", "1"), ("P1", "front", "2")],
        assembly("lc-lc-duplex-om4-2m"),
    )
    assert p.problems() == []
    lanes = p.lanes(0)
    assert {lanes[(Termination("S1", "front", "Eth1"), k)][0].port for k in (1, 2)} == {"1", "2"}
    # A plain cable joins the lanes in order; three plugs for two positions is a count problem.
    p.connect([("S1", "front", "Eth2")], [("P1", "front", "3"), ("P1", "front", "4")])
    assert p.problems() == []
    p.connect([("S1", "front", "Eth3")], [("P1", "front", n) for n in ("5", "6", "7")])
    assert [x.kind for x in p.problems()] == ["count"]
