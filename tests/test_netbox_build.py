"""Every GPU cluster generation built down to its interfaces, transceivers and cables."""

import pytest

from ictdesigntools.network.netbox import Cable, build, counts, superpod_build, to_netbox
from ictdesigntools.network.rail import fabric_counts, superpod, superpods
from ictdesigntools.network.topology import Device, NetLink, Topology
from ictdesigntools.spaces.racks import InterfaceTemplate, device_type


@pytest.mark.parametrize("slug", list(superpods()))
def test_every_generation_builds_sound(slug):
    b = superpod_build(slug)
    assert b.problems() == []
    compute = fabric_counts(superpod(slug))
    links = compute.node_links + compute.spine_links + compute.core_links
    assert sum(1 for c in b.cables if c.fabric == "compute") == links
    for d, dt in b.devices.items():  # every device in a rack has its management port cabled
        mgmt = [n for t in dt.interfaces if t.mgmt_only for n in t.names()]
        if mgmt and b.racks.get(d) and "oob" not in d:  # the OOB switches are the network
            assert (d, mgmt[0]) in b.used(), d
    data = to_netbox(b, site=slug)
    c = counts(data)
    assert sum(c["devices"].values()) == len(b.devices)
    assert len(c["ends"]) == len(b.cables)


def test_ports_as_nvidia_assigns_them():
    b = superpod_build("dgx-b200")
    ends = {c.a: c.b for c in b.cables}
    assert ends[("node1", "ib3")] == ("su1-r3-leaf1", "p1")  # rail 3, leaf port 1
    assert ends[("node2", "ib1")] == ("su1-r1-leaf1", "p2")
    assert ends[("su1-r1-leaf1", "p33")] == ("spine1", "p1")  # uplinks after the 32 down
    assert ends[("ufm", "ib4")] == ("su1-r4-leaf1", "p32")
    assert ends[("node1", "bmc")] == ("su1-r01-oob", "p1")
    assert ends[("su1-r01-oob", "uplink2")][0] == "oob-spine2"
    # a transceiver of the link's optic in every cabled cage: 31 nodes and the UFM, 8 leaves
    # with 32 cages each, 4 spines with 32 each
    assert len(b.modules) == 31 * 4 + 4 + 8 * 32 + 4 * 32
    assert b.modules[("node1", "osfp2")] == "ndr-400g-sr4"


def test_ethernet_and_storage_land_on_eth_ports():
    b = superpod_build("dgx-gb300")
    ends = {c.a: c.b for c in b.cables}
    assert ends[("node1", "eth1")] == ("eth-su1-leaf1", "p1")
    assert ends[("node1", "eth2")] == ("eth-su1-leaf2", "p1")
    assert ends[("eth-su1-leaf1", "p73")] == ("eth-spine1", "p1")
    storage = [c for c in b.cables if c.a[0] == "storage"]
    assert len(storage) == 2 * 64 and b.devices["storage"].model == "storage (customer)"
    assert b.racks["storage"] == ""


def test_netbox_objects_in_order():
    data = to_netbox(superpod_build("dgx-h100"), site="H100 test")
    assert list(data) == ["manufacturers", "device_roles", "device_types", "interface_templates",
                          "module_bay_templates", "module_types", "sites", "racks", "devices",
                          "modules", "cables"]  # fmt: skip
    assert {"name": "NVIDIA", "slug": "nvidia"} in data["manufacturers"]
    dgx = next(t for t in data["device_types"] if t["slug"] == "nvidia-dgx-h100")
    assert dgx["u_height"] == 8
    names = [r["name"] for r in data["interface_templates"]
             if r["device_type"] == "nvidia-dgx-h100"]  # fmt: skip
    assert names[:2] == ["ib1", "ib2"] and "bmc" in names
    cable = data["cables"][0]
    assert cable["a_terminations"][0]["object_type"] == "dcim.interface"
    assert cable["type"] == "mmf-om4" and cable["label"] == "compute-1"
    c = counts(data)
    assert c["devices"]["nvidia-dgx-h100"] == 31
    assert c["modules"] == {"ndr-400g-sr4": 512}


def test_out_of_ports_and_stand_ins():
    t = Topology("T", devices=[Device("s", "spine"), Device("a", "leaf"), Device("n", "server")],
                 links=[NetLink("a", "s", 400, 2), NetLink("n", "a", 400, 3)])  # fmt: skip
    small = device_type("nvidia-sn2201")  # 52 ports, not counting management
    t.links.append(NetLink("n", "a", 400, 50))
    with pytest.raises(ValueError, match="no free interface"):
        build([("compute", t)], lambda d: device_type("nvidia-dgx-h100") if d.tier == "server"
              else small, oob=False)  # fmt: skip
    t.links.pop()
    b = build([("ethernet", t)], lambda d: None if d.tier == "server"
              else device_type("nvidia-qm9700"), oob=False)  # fmt: skip
    assert b.devices["n"].interfaces[0].count == 3
    assert Cable(("a", "p1"), ("s", "p1")).__str__() == "a:p1 -- s:p1"


def test_interface_templates():
    tpl = InterfaceTemplate("400gbase-x-osfp", 4, "p{n}", cage="osfp{n}", per_cage=2)
    assert tpl.cages() == ["osfp1", "osfp2"] and tpl.cage_of("p3") == "osfp2"
    assert InterfaceTemplate("1000base-t").cages() == []
    assert InterfaceTemplate("1000base-t").cage_of("1") == ""
    with pytest.raises(ValueError):
        InterfaceTemplate("400gbase-x-osfp", 3, per_cage=2)


def test_device_type_payload_carries_interfaces():
    data = device_type("nvidia-qm9700").to_netbox()
    assert len(data["interface_templates"]) == 65  # 64 ports and management
    assert data["module_bay_templates"][-1] == {"device_type": "nvidia-qm9700", "name": "osfp32"}
    assert "interface_templates" not in device_type("fiber-enclosure-1u").to_netbox()
