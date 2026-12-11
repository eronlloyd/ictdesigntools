"""The converged Ethernet and out-of-band fabrics, against NVIDIA's published tables."""

import pytest

from ictdesigntools.network.frontend import (
    ethernet_counts,
    ethernet_fabric,
    out_of_band,
    spread,
    superpod_ethernet,
    superpod_oob,
)
from ictdesigntools.network.rail import fabric_counts, superpod
from ictdesigntools.network.topology import check

# DGX GB300 and Vera Rubin NVL72, Table 4: SUs, spines, compute leaves, storage leaves;
# two management leaves and two OOB spines at every size.
GB300 = [(2, 4, 8, 2), (4, 8, 16, 2), (8, 12, 32, 4), (16, 24, 64, 8)]
VERA_RUBIN = [(2, 4, 8, 2), (4, 8, 16, 2), (8, 12, 32, 4), (18, 24, 72, 8)]
# DGX Rubin NVL8, Table 4: SUs, spines, compute leaves (InfiniBand), N/S leaves and spines.
RUBIN_NVL8 = [(1, 4, 8, 4, 2), (2, 8, 16, 8, 4), (4, 18, 32, 16, 8), (8, 36, 64, 32, 16)]


@pytest.mark.parametrize(("slug", "table"), [("dgx-gb300", GB300),
                                             ("dgx-vera-rubin-nvl72", VERA_RUBIN)])  # fmt: skip
def test_nvl72_ethernet_tables(slug, table):
    for sus, spines, leaves, storage in table:
        t = superpod_ethernet(slug, sus)
        c = ethernet_counts(t)
        assert (c.spines, c.compute_leaves, c.storage_leaves, c.management_leaves) == (
            spines, leaves, storage, 2)  # fmt: skip
        assert c.node_links == 2 * 144 * sus  # 2x400G a compute tray
        report = check(t)
        assert report.problems == ()
        assert report.capacity["eth-su1-leaf1"].ratio == 3.0  # NVIDIA's 1:3
        assert report.capacity["eth-storage-leaf1"].ratio == 1.0
        oob = superpod_oob(slug, sus)
        assert check(oob).problems == ()
        assert sum(1 for d in oob.devices if d.tier == "spine") == 2


def test_storage_bandwidth_matches_where_it_can():
    # Table 4's maximum storage bandwidth: 128 and 256 x 400GbE at four and eight SUs.
    bandwidth = [ethernet_counts(superpod_ethernet("dgx-gb300", n)).storage_gbps / 400
                 for n in (4, 8)]  # fmt: skip
    assert bandwidth == [128, 256]


@pytest.mark.parametrize(("sus", "spines", "leaves", "ns_leaves", "ns_spines"), RUBIN_NVL8)
def test_rubin_nvl8_tables(sus, spines, leaves, ns_leaves, ns_spines):
    c = fabric_counts(superpod("dgx-rubin-nvl8", sus))
    assert (c.spines, c.leaves) == (spines, leaves)
    t = superpod_ethernet("dgx-rubin-nvl8", sus)
    e = ethernet_counts(t)
    assert (e.compute_leaves, e.spines) == (ns_leaves, ns_spines)
    report = check(t)
    assert report.problems == ()
    assert report.capacity["eth-su1-leaf1"].ratio == 1.5  # 2:3 uplink to downlink
    mgmt = [k for k in t.links if k.a == "eth-mgmt-leaf1"]
    assert len(mgmt) == ns_spines and all(k.count == 1 for k in mgmt)


def test_oob_racks_and_ports():
    oob = superpod_oob("dgx-gb300", 2)
    racks = {d.location for d in oob.devices if d.tier == "leaf"}
    assert {"SU1-R01", "SU2-R08", "SU1-NET", "SPINE", "ETH"} == racks & {
        "SU1-R01", "SU2-R08", "SU1-NET", "SPINE", "ETH"}  # fmt: skip
    managed = {d.location: d.quantity for d in oob.devices if d.tier == "server"}
    assert managed["SU1-R01"] == 18 + 9  # tray BMCs and NVLink switch trays
    assert managed["SU1-NET"] == 8 + 4  # InfiniBand and Ethernet leaves, a port each
    assert managed["ETH"] == 4 + 2 + 2  # spines, storage and management leaves
    assert len(racks) == 16 + 4
    for sw in (d.name for d in oob.devices if d.tier == "leaf"):
        assert {k.b for k in oob.links if k.a == sw} == {"oob-spine1", "oob-spine2"}


def test_spread_and_limits():
    assert spread(5, 2) == [3, 2]
    with pytest.raises(ValueError):
        spread(4, 0)
    with pytest.raises(ValueError, match="cannot take"):
        ethernet_fabric(144, nodes_per_su=144, leaves_per_su=2, node_ports=2)
    with pytest.raises(ValueError, match="evenly"):
        ethernet_fabric(10, nodes_per_su=10, leaves_per_su=3, node_ports=2)
    with pytest.raises(ValueError, match="spines"):
        ethernet_fabric(144, nodes_per_su=144, spines=1)
    with pytest.raises(ValueError, match="storage leaf"):
        ethernet_fabric(10, nodes_per_su=10, storage_links=80)
    with pytest.raises(ValueError, match="tabulates"):
        superpod_ethernet("dgx-gb300", 17)
    with pytest.raises(KeyError, match="no Ethernet"):
        superpod_ethernet("dgx-b200")
    with pytest.raises(KeyError, match="No SuperPOD"):
        superpod_oob("dgx-a100")


def test_default_spines_and_big_racks():
    t = ethernet_fabric(144, nodes_per_su=144)
    assert ethernet_counts(t).spines == 3  # 96 + 128 + 48 uplinks on 128-port spines
    oob = out_of_band([t], node_ports=2, switch_ports=48)
    assert sum(1 for d in oob.devices if d.location == "SU1-R01" and d.tier == "leaf") == 1
    big = out_of_band([t], node_ports=3, rack_ports=0)
    assert [d.name for d in big.devices if d.location == "SU1-R01" and d.tier == "leaf"] == [
        "oob-su1-r01-1", "oob-su1-r01-2"]  # fmt: skip
