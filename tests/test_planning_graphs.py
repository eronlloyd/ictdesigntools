"""Planning graphs: spaces, power, cooling and network as graphs, and the failure analyses."""

import importlib.util
import json

import pytest

from ictdesigntools.planning import Requirement, compose, fit_layout
from ictdesigntools.planning.graphs import (
    Graph,
    cooling_graph,
    disjoint_paths,
    failure,
    n_minus_1,
    network_graph,
    power_graph,
    single_points_of_failure,
    space_graph,
    to_networkx,
    to_topologic,
    topologic_cells,
)


def plan(availability="F3", **kw):
    return compose(Requirement("B200", system="dgx-b200", sus=4, availability=availability, **kw))


def generators(g):
    return ["utility"] + [n for n, a in g.nodes.items() if a["kind"] == "generator"]


def test_power_graph_has_one_path_below_f3_and_two_from_it():
    for label, paths in [("F0", 1), ("F1", 1), ("F2", 1), ("F3", 2), ("F4", 2)]:
        g = power_graph(plan(label))
        assert len([n for n in g.nodes if n.startswith("ats:")]) == paths
        assert disjoint_paths(g, "swgr", "space:DH-1") == paths


def test_f0_has_no_ups_and_the_ats_feeds_the_board():
    g = power_graph(plan("F0"))
    assert not [n for n, a in g.nodes.items() if a["kind"] == "ups-module"]
    assert ("ats:A", "dist:A", {}) in g.edges


def test_ups_modules_match_the_report_and_carry_the_load_with_one_out_at_n_plus_1():
    p = plan("F2")
    g = power_graph(p)
    ups = [a["capacity_kw"] for a in g.nodes.values() if a["kind"] == "ups-module"]
    load = sum(a["load_kw"] for n, a in g.nodes.items() if n.startswith("space:"))
    assert sum(ups) - max(ups) >= load


def test_spofs_with_generators_as_sources():
    for label, spof in [("F1", ["ats:A", "dist:A"]), ("F3", []), ("F4", [])]:
        g = power_graph(plan(label))
        assert single_points_of_failure(g, generators(g), ["space:DH-1"]) == spof


def test_n_minus_1_f4_carries_every_single_failure():
    assert all(f.carried for f in n_minus_1(plan("F4")))


def test_n_minus_1_f1_loses_a_module():
    lost = {f.failed for f in n_minus_1(plan("F1")) if not f.carried}
    assert ("ups:A1",) in lost and ("ats:A",) in lost


def test_n_minus_1_f3_cannot_lose_a_whole_path():
    """F3 is N+1 split over two paths: one path alone can't carry the load (a known finding)."""
    bad = {f.failed for f in n_minus_1(plan("F3")) if not f.carried}
    assert ("ats:A",) in bad and ("ups:A1",) not in bad


def test_utility_outage_is_carried_by_the_generators():
    f = failure(plan("F3"), ["utility"])
    assert f.carried and not f.lost


def test_both_paths_out_loses_the_halls():
    f = failure(plan("F3"), ["ats:A", "ats:B"])
    assert not f.carried
    assert "DH-1" in f.lost
    assert {p.kind for p in f.problems} == {"failure"}


def test_unknown_node_is_a_key_error():
    with pytest.raises(KeyError, match="No power node"):
        failure(plan(), ["ats:Z"])


def test_cooling_graph_feeds_liquid_through_cdus():
    p = compose(Requirement("GB", system="dgx-gb200", gpus=1152, availability="F3"))
    g = cooling_graph(p)
    cdus = [n for n, a in g.nodes.items() if a["kind"] == "cdu"]
    assert cdus
    assert all(g.reaches(["rejection"], n) for n in g.nodes if n.startswith("space:"))
    assert ("air", "space:DH-1", {}) in g.edges


def test_network_graph_runs_er_to_mda_to_halls_with_fibers():
    g = network_graph(plan())
    assert g.reaches(["space:ER-1"], "space:DH-1")
    assert next(e for _, b, e in g.edges if b == "space:DH-1")["fibers"] > 0


def test_space_graph_contains_every_rack_and_adjacent_rooms():
    f = fit_layout(plan())
    g = space_graph(f)
    assert len([n for n in g.nodes if n.startswith("rack:")]) == len(f.layout.racks)
    assert not g.directed
    assert ("room:DH-1", "room:MDA-1", {"relation": "adjacent"}) in g.edges
    assert all(g.reaches(["building"], n) for n in g.nodes)


def test_json_round_trip():
    g = power_graph(plan())
    data = json.loads(g.to_json())
    assert len(data["nodes"]) == len(g.nodes)
    assert {"source": "utility", "target": "transformer"} in data["edges"]


def test_disjoint_paths_on_a_diamond():
    g = Graph("diamond")
    for n in "sabct":
        g.add(n, "node")
    for a, b in ["sa", "sb", "at", "bt", "sc", "ct", "ab"]:
        g.link(a, b)
    assert disjoint_paths(g, "s", "t") == 3
    assert single_points_of_failure(g, ["s"], ["t"]) == ["s"]


def test_topologic_cells_in_meters():
    f = fit_layout(plan())
    cells = topologic_cells(f)
    assert len(cells) == len(f.rooms) + len(f.layout.racks)
    room = next(c for c in cells if c["dictionary"]["name"] == "DH-1")
    assert room["height"] == 4.5
    assert room["width"] * room["length"] == pytest.approx(f.rooms["DH-1"].area_m2, rel=1e-6)
    rack = next(c for c in cells if c["dictionary"]["kind"] == "rack")
    assert rack["height"] == 2.3 and rack["dictionary"]["phase"] == "phase-1"


@pytest.mark.skipif(importlib.util.find_spec("networkx") is None, reason="needs networkx")
def test_to_networkx():
    nx_g = to_networkx(power_graph(plan()))
    assert nx_g.number_of_nodes() == len(power_graph(plan()).nodes)


@pytest.mark.skipif(importlib.util.find_spec("topologicpy") is None, reason="needs topologicpy")
def test_to_topologic():  # pragma: no cover
    assert to_topologic(fit_layout(plan())) is not None
