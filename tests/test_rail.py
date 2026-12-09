"""Rail-optimized fabrics against NVIDIA's published DGX SuperPOD tables, and their fiber."""

import pytest

from ictdesigntools.network.rail import (
    by_su,
    fabric_counts,
    rail_optimized,
    spine_count,
    superpod,
    superpods,
)
from ictdesigntools.network.topology import (
    Device,
    FiberRun,
    NetLink,
    Topology,
    check,
    fiber_runs,
    group,
    optic,
)
from ictdesigntools.schematic.models import from_fiber_runs, from_topology
from ictdesigntools.schematic.telecom import Switch


def b200(nodes, **kw):
    return rail_optimized(nodes, nodes_per_su=32, gbps=400, leaf_ports=64, management_links=4,
                          optic="ndr-400g-sr4", **kw)  # fmt: skip


def b300(nodes):
    return rail_optimized(nodes, nodes_per_su=72, gbps=800, leaf_ports=144, optic="xdr-800g-sr4")


# DGX B200 SuperPOD, Table 4: SUs' nodes, leaves, spines, compute + UFM cables, spine cables.
B200 = [(31, 8, 4, 252, 256), (63, 16, 8, 508, 512), (95, 24, 16, 764, 768),
        (127, 32, 16, 1020, 1024)]  # fmt: skip
# DGX B300 XDR SuperPOD, Table 3.1: nodes, leaves, spines, node-leaf cables, leaf-spine cables.
B300 = [(72, 8, 4, 576, 576), (144, 16, 8, 1152, 1152), (288, 32, 18, 2304, 2304),
        (576, 64, 36, 4608, 4608), (1296, 144, 72, 10368, 10368)]  # fmt: skip


@pytest.mark.parametrize("slug", ["dgx-h100", "dgx-h200", "dgx-b200"])
@pytest.mark.parametrize(("nodes", "leaves", "spines", "node_links", "spine_links"), B200)
def test_ndr_superpod_tables(slug, nodes, leaves, spines, node_links, spine_links):
    """DGX H100, H200 and B200 publish the same table (Network Fabrics, Table 4)."""
    c = fabric_counts(superpod(slug, nodes=nodes))
    assert (c.leaves, c.spines, c.node_links, c.spine_links) == (
        leaves, spines, node_links, spine_links)  # fmt: skip
    assert c.nodes == nodes and c.cores == 0


# DGX GB200, Table 3: SUs, IB leaf total, IB spine total, core switches (6 core groups).
GB200 = [(2, 64, 48, 18), (4, 128, 96, 36), (8, 256, 192, 72), (16, 512, 384, 144)]
# DGX GB300, Table 3: SUs, IB leaf total, IB spine total.
GB300 = [(2, 16, 8), (4, 32, 18), (8, 64, 36), (16, 128, 72)]
# DGX Vera Rubin NVL72, Table 3: SUs, leaves per plane and total, spines per plane and total.
VERA_RUBIN = [(2, 16, 32, 9, 18), (4, 32, 64, 18, 36), (8, 64, 128, 36, 72),
              (18, 144, 288, 72, 144)]  # fmt: skip


@pytest.mark.parametrize(("sus", "leaves", "spines", "cores"), GB200)
def test_gb200_three_tier_tables(sus, leaves, spines, cores):
    c = fabric_counts(superpod("dgx-gb200", sus))
    assert (c.leaves, c.spines, c.cores) == (leaves, spines, cores)
    assert c.nodes == 144 * sus  # compute trays, 18 to a rack, 4 GPUs each
    assert c.node_links == c.spine_links == c.core_links == 576 * sus  # non-blocking


@pytest.mark.parametrize(("sus", "leaves", "spines"), GB300)
def test_gb300_tables(sus, leaves, spines):
    c = fabric_counts(superpod("dgx-gb300", sus))
    assert (c.leaves, c.spines, c.node_links) == (leaves, spines, 576 * sus)


@pytest.mark.parametrize(("sus", "per_plane", "leaves", "spines_per_plane", "spines"),
                         VERA_RUBIN)  # fmt: skip
def test_vera_rubin_twin_plane_tables(sus, per_plane, leaves, spines_per_plane, spines):
    # At two SUs NVIDIA uses 9 spines a plane where 8 would hold every uplink evenly; the
    # table gives no reason, so that size is built with its spines set (#190).
    kw = {"spines": 9} if sus == 2 else {}
    t = superpod("dgx-vera-rubin-nvl72", sus, **kw)
    c = fabric_counts(t)
    assert (c.leaves, c.spines) == (leaves, spines)
    assert sum(1 for d in t.devices if d.tier == "leaf" and d.name.startswith("p1-")) == per_plane
    assert c.node_links == 2 * 576 * sus  # each GPU's port in each plane
    if sus == 2:
        assert fabric_counts(superpod("dgx-vera-rubin-nvl72", 2)).spines == 16


def test_every_superpod_builds_and_is_non_blocking():
    for slug, row in superpods().items():
        t = superpod(slug, 2)
        report = check(t)
        assert report.problems == (), slug
        leaves = [d.name for d in t.devices if d.tier == "leaf"]
        assert all(report.capacity[n].ratio <= 1.0 for n in leaves), slug
        assert row["source"]


def test_superpod_unknown_and_too_big():
    with pytest.raises(KeyError, match="No SuperPOD"):
        superpod("dgx-a100")
    with pytest.raises(ValueError, match="evenly"):
        superpod("dgx-b300-ndr", 8)  # two tiers of 64-port switches run out


@pytest.mark.parametrize(("nodes", "leaves", "spines", "node_links", "spine_links"), B300)
def test_b300_xdr_superpod_tables(nodes, leaves, spines, node_links, spine_links):
    c = fabric_counts(b300(nodes))
    assert (c.leaves, c.spines, c.node_links, c.spine_links) == (
        leaves, spines, node_links, spine_links)  # fmt: skip


def test_b200_transceivers_and_fiber():
    c = fabric_counts(b200(127))
    assert (c.node_modules, c.modules - c.node_modules) == (508, 1536)  # NVIDIA's Table 8
    assert (c.lit_fibers, c.strands) == (2044 * 8, 2044 * 12)
    assert fabric_counts(b200(127), node_ports_per_module=1).node_modules == 1016


def test_spine_count_and_limits():
    assert [spine_count(n, 32, 64) for n in (8, 16, 24, 32)] == [4, 8, 16, 16]
    with pytest.raises(ValueError, match="evenly"):
        spine_count(10, 7, 4)
    with pytest.raises(ValueError, match="non-blocking"):
        rail_optimized(40, nodes_per_su=40, leaf_ports=64)
    with pytest.raises(ValueError):
        rail_optimized(0, nodes_per_su=32)
    with pytest.raises(ValueError, match="split evenly"):
        rail_optimized(30, nodes_per_su=30, leaves_per_rail=4)
    with pytest.raises(ValueError, match="two tiers or three"):
        rail_optimized(30, nodes_per_su=30, tiers=4)
    with pytest.raises(ValueError, match="do not spread"):
        rail_optimized(32, nodes_per_su=32, spines=5)


def test_fabric_is_non_blocking_and_placed():
    t = b200(63)
    report = check(t)
    assert report.problems == ()
    assert report.capacity["su1-r1-leaf1"].ratio == 1.0
    assert t.device("node5").location == "SU1-R02"
    assert t.device("su2-r3-leaf1").location == "SU2-NET"
    assert "ufm" in {d.name for d in t.devices}
    with pytest.raises(ValueError, match="no port free"):
        b200(64)  # 64 nodes fill two SUs' leaves


def test_optic_and_link_fibers():
    assert optic("ndr-400g-dr4")["fiber"] == "smf"
    with pytest.raises(KeyError, match="No optic"):
        optic("sr8")
    k = NetLink("a", "b", 400, count=3, optic="ndr-400g-sr4")
    assert (k.connectors, k.lit_fibers, k.strands) == (3, 24, 36)
    assert NetLink("a", "b", 400).lit_fibers == 0


def test_fiber_runs_by_rack_and_tier():
    t = b200(31)
    runs = fiber_runs(t)
    assert runs[0] == FiberRun("SPINE", "SU1-NET", 256, 256, 2048, 3072)
    assert runs[0].trunks(144) == 22
    node_racks = [r for r in runs if r.b.startswith("SU1-R")]
    assert [r.links for r in node_racks] == [32] * 7 + [24]
    by_tier = {(r.a, r.b): r.links for r in fiber_runs(t, by=lambda d: d.tier)}
    assert by_tier == {("leaf", "spine"): 256, ("leaf", "server"): 252}


def test_planes_and_three_tiers_group_apart():
    names = {d.name for d in group(superpod("dgx-vera-rubin-nvl72", 4), by_su).devices}
    assert {"P1 spines", "P2 spines", "P1 SU1 leaves", "SU1 nodes"} <= names
    names = {d.name for d in group(superpod("dgx-gb200", 2), by_su).devices}
    assert {"Cores", "SU1 spines", "SU2 leaves", "SU2 nodes"} <= names


def test_group_gathers_sus():
    g = group(b200(127), by_su)
    sizes = {d.name: d.quantity for d in g.devices}
    assert sizes == {"Spines": 16, "SU1 leaves": 8, "SU1 nodes": 32, "SU2 leaves": 8,
                     "SU2 nodes": 32, "SU3 leaves": 8, "SU3 nodes": 32, "SU4 leaves": 8,
                     "SU4 nodes": 31, "UFM": 1}  # fmt: skip
    assert sum(k.count for k in g.links) == 2044
    assert check(g).capacity["SU1 leaves"].ratio == 1.0
    redundant = Topology("R", devices=[Device("S", "spine", quantity=2), Device("L", "leaf")],
                         links=[NetLink("L", "S", 100)], redundant=True)  # fmt: skip
    assert check(redundant).problems == ()  # a group of two is two switches


def test_drawings():
    d = from_topology(group(b200(127), by_su))
    texts = [getattr(e, "text", "") for e in d.elements]
    assert "256×400G, 2,048 f" in texts and "4×400G, 32 f" in texts
    assert {"Server to leaf", "Leaf to spine", "8,160", "8,192"} <= set(texts)
    switches = {e.id: e.text for e in d.elements if isinstance(e, Switch)}
    assert switches["Spines"] == "Spines ×16"
    assert "1:1 (102.4T/102.4T)" in switches["SU1 leaves"]
    schedule = from_fiber_runs(fiber_runs(b200(127)))
    texts = [getattr(e, "text", "") for e in schedule.elements]
    assert {"Total", "2,044", "16,352", "24,528", "184"} <= set(texts)


def test_amd_helios_is_provisional_and_three_tier():
    t = superpod("amd-helios", 4)
    c = fabric_counts(t)
    assert (c.nodes, c.leaves, c.spines, c.cores) == (576, 144, 144, 72)
    assert c.node_links == c.spine_links == c.core_links == 576 * 12
    assert c.lit_fibers / (576 * 4) == 144  # 3x800G DR8 per GPU at three tiers
    assert optic("800gbase-dr8")["lit_fibers"] == 16
    assert "provisional" in superpods()["amd-helios"]["name"].lower()
    with pytest.raises(ValueError, match="evenly"):
        superpod("amd-helios", 16)
