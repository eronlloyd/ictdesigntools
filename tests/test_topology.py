"""Logical networks: capacity, oversubscription, redundancy, VLANs, and the diagram."""

import pytest

from ictdesigntools.network.clos import fabric_report, leaf_spine
from ictdesigntools.network.topology import (
    Device,
    NetLink,
    Topology,
    Vlan,
    check,
    from_graph,
    max_ratio,
    tier_rank,
)
from ictdesigntools.schematic.models import from_topology
from ictdesigntools.schematic.telecom import Link, Switch


def campus(redundant=False) -> Topology:
    t = Topology("C", redundant=redundant, vlans=[Vlan(10, "Staff"), Vlan(20, "Voice")])
    t.devices += [Device("CORE-1", "core"), Device("CORE-2", "core"),
                  Device("D1", "distribution"),
                  Device("A1", "access", access_ports=48, vlans=(10, 20))]  # fmt: skip
    t.links += [NetLink("D1", "CORE-1", 40), NetLink("D1", "CORE-2", 40),
                NetLink("A1", "D1", 10, count=2), NetLink("CORE-1", "CORE-2", 100)]  # fmt: skip
    return t


def kinds(t):
    return [p.kind for p in check(t).problems]


def test_tiers_and_ratios():
    assert [tier_rank(t) for t in ("core", "spine", "distribution", "leaf", "access")] == [
        0, 0, 1, 1, 2]  # fmt: skip
    assert [max_ratio(t) for t in ("core", "distribution", "leaf", "access")] == [
        None, 4.0, 3.0, 20.0]  # fmt: skip
    with pytest.raises(KeyError, match="No tier"):
        tier_rank("edge")


def test_capacity_counts_access_ports_and_downlinks_not_peers():
    r = check(campus())
    assert r.problems == ()
    assert (r.capacity["A1"].down_gbps, r.capacity["A1"].up_gbps, r.capacity["A1"].ratio) == (
        48, 20, 2.4)  # fmt: skip
    assert (r.capacity["D1"].down_gbps, r.capacity["D1"].up_gbps) == (20, 80)
    assert r.capacity["CORE-1"].up_gbps == 0 and r.capacity["CORE-1"].ratio == 0.0
    assert r.carried["CORE-1"] == (10, 20)


def test_oversubscription_by_tier_and_override():
    t = campus()
    t.links[2].gbps = 1  # 48G on 2G: 24:1
    assert kinds(t) == ["oversubscription"]
    assert "24:1; an access switch should be at most 20:1" in check(t).problems[0].message
    t = campus()
    t.max_ratios = {"access": 2}
    assert kinds(t) == ["oversubscription"]


def test_uplinks_and_redundancy():
    t = campus()
    t.links = [k for k in t.links if k.a != "A1"]
    assert kinds(t) == ["connect"]
    t = campus(redundant=True)
    assert kinds(t) == ["redundancy"]  # A1 goes to D1 only
    assert check(t).about("A1")[0].message == "A1's uplinks all go to D1; it needs two."


def test_vlans_pruned_and_unnamed():
    t = campus()
    t.links[2].vlans = (10,)
    r = check(t)
    assert [(p.kind, p.concerns) for p in r.problems] == [("vlan", "A1-D1")]
    assert r.carried["D1"] == (10,)
    t = campus()
    t.devices[3].vlans = (10, 30)
    assert [p.message for p in check(t).problems] == ["VLAN 30 is used but not named."]


def test_unknown_device_and_bad_link():
    t = campus()
    t.links.append(NetLink("A9", "D1", 10))
    with pytest.raises(KeyError, match="A9"):
        check(t)
    t = campus()
    t.links[0].count = 0
    with pytest.raises(ValueError):
        check(t)


def test_link_speed_and_name():
    k = NetLink("A1", "D1", 10, count=2)
    assert (k.speed, k.name, k.total_gbps) == ("2×10G", "A1-D1", 20)
    assert NetLink("A", "B", 0.1, lag="Po3").speed == "100M"
    assert NetLink("A", "B", 1, lag="Po3").name == "Po3"


def test_from_graph_matches_fabric_report():
    g = leaf_spine(spines=4, leaves=8, uplink_gbps=400, downlinks=48, downlink_gbps=100, servers=2)
    t = from_graph(g)
    assert len(t.devices) == 12  # servers left out
    r = check(t)
    assert r.capacity["leaf1"].ratio == fabric_report(g).oversubscription == 3.0
    assert r.problems == ()
    t.max_ratios = {"leaf": 1}
    assert kinds(t) == ["oversubscription"] * 8


def test_diagram():
    t = campus(redundant=True)
    t.links[2].vlans = (10,)
    d = from_topology(t)
    switches = [e for e in d.elements if isinstance(e, Switch)]
    assert sorted(s.id for s in switches) == ["A1", "CORE-1", "CORE-2", "D1"]
    assert "2.4:1 (48G/20G)" in next(s for s in switches if s.id == "A1").text
    links = [e for e in d.elements if isinstance(e, Link)]
    assert len(links) == 4
    texts = [getattr(e, "text", "") for e in d.elements]
    assert {"40G links", "2×10G links", "VLAN 10", "100G"} <= set(texts)
    assert "1. A1's uplinks all go to D1; it needs two." in texts
    assert any(e.layer_name == "checks" for e in d.elements)
    # The top row's switches sit side by side, the access tier lowest.
    y = {s.id: s._at[1] for s in switches}
    assert y["CORE-1"] == y["CORE-2"] < y["D1"] < y["A1"]
