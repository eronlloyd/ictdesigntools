import json

import networkx as nx
import pytest

from ictdesigntools.draw import svg_file, to_svg
from ictdesigntools.draw.graph import (
    Graph,
    Route,
    as_graph,
    from_networkx,
    from_node_link,
    label,
    layered,
    to_node_link,
    topology,
    tree,
)
from ictdesigntools.draw.shapes import Line, Polyline


def clos(spines=4, leaves=8):
    G = nx.Graph()
    for s in range(spines):
        G.add_node(f"spine{s + 1}", tier=0, role="spine")
    for leaf in range(leaves):
        G.add_node(f"leaf{leaf + 1}", tier=1, role="leaf")
        for s in range(spines):
            G.add_edge(f"spine{s + 1}", f"leaf{leaf + 1}", speed="400G", media="fiber")
    return G


def gpon():
    T = nx.Graph()
    T.add_node("olt", role="olt")
    for a in range(2):
        T.add_edge("olt", f"s1-{a}", length_m=1200)
        T.nodes[f"s1-{a}"]["role"] = "splitter"
        for b in range(4):
            T.add_edge(f"s1-{a}", f"ont{a * 4 + b}", length_m=80)
            T.nodes[f"ont{a * 4 + b}"]["role"] = "ont"
    return T


def walk(items):
    for it in items:
        yield it
        yield from walk(getattr(it, "items", ()))


class TestInput:
    def test_networkx_kinds_without_importing_it_in_the_engine(self):
        import ictdesigntools.draw.graph as mod

        assert "networkx" not in mod.__dict__
        for kind in (nx.Graph, nx.DiGraph, nx.MultiGraph, nx.MultiDiGraph):
            G = kind()
            G.add_edge("a", "b", speed="10G")
            G.add_edge("a", "b", speed="10G")
            g = from_networkx(G)
            assert g.directed == G.is_directed() and g.multigraph == G.is_multigraph()
            assert len(g.edges) == G.number_of_edges()
            assert g.edges[0].attrs == {"speed": "10G"}

    def test_node_link_round_trip_both_key_spellings(self):
        G = nx.MultiDiGraph()
        G.add_node(1, role="olt")
        G.add_edge(1, 2, key="a", length_m=10)
        data = nx.node_link_data(G, edges="edges")
        g = from_node_link(json.loads(json.dumps(data)))
        assert g.nodes[1] == {"role": "olt"} and g.edges[0].key == "a"
        assert from_node_link({**{k: v for k, v in data.items() if k != "edges"},
                               "links": data["edges"]}).edges == g.edges  # fmt: skip
        back = nx.node_link_graph(to_node_link(g), edges="edges")
        assert nx.utils.graphs_equal(back, G)
        assert nx.utils.graphs_equal(g.to_networkx(), G)

    def test_as_graph(self):
        assert as_graph(Graph()).nodes == {}
        with pytest.raises(TypeError):
            as_graph(42)


class TestLayouts:
    def test_layered_reduces_crossings(self):
        g = Graph()
        for n in "abc":
            g.add_node(n, tier=0)
        for n in "xyz":
            g.add_node(n, tier=1)
        g.add_edge("a", "z"), g.add_edge("b", "y"), g.add_edge("c", "x")
        pos = layered(g)
        order = sorted("xyz", key=lambda n: pos[n][0])
        assert order == ["z", "y", "x"]  # under a, b, c: no crossings

    def test_layered_takes_a_dict_like_multipartite_layout(self):
        g = from_networkx(clos(2, 3))
        pos = layered(g, key={"top": ["spine1", "spine2"], "bottom": ["leaf1", "leaf2", "leaf3"]},
                      order=["top", "bottom"])  # fmt: skip
        assert {pos[n][1] for n in ("spine1", "spine2")} == {0}
        assert pos["spine1"][0] == 0.5  # centered over three leaves

    def test_missing_layer_is_named(self):
        g = Graph()
        g.add_node("a", tier=0)
        g.add_node("b")
        with pytest.raises(ValueError, match="b"):
            layered(g)

    def test_tree_centers_parents_over_children(self):
        pos = tree(from_networkx(gpon()), "olt")
        assert pos["olt"][1] == 0 and pos["ont0"][1] == 2
        assert pos["s1-0"][0] == (pos["ont0"][0] + pos["ont3"][0]) / 2
        assert pos["olt"][0] == (pos["s1-0"][0] + pos["s1-1"][0]) / 2


class TestTopology:
    def test_styles_labels_meta_and_legend(self):
        d = topology(clos(), node_style="role", edge_style="media")
        svg = to_svg(d, classes=True, interactive=True)
        assert svg.count('data-kind="node"') == 12 and svg.count('data-kind="edge"') == 32
        assert 'class="d-node-spine"' in svg and 'class="d-edge-fiber"' in svg
        assert 'data-speed="400G"' in svg
        legend = [t.text for t in walk(d.items) if getattr(t, "style", "") == "legend"]
        assert legend == ["spine", "leaf", "fiber"]
        # A full mesh between rows is drawn with straight lines.
        assert not any(isinstance(it, Polyline) for it in walk(d.items))

    def test_tree_is_routed_orthogonally_on_shared_buses(self):
        d = topology(gpon(), layout="tree", root="olt", edge_label="{length_m} m")
        polys = [it for it in walk(d.items) if isinstance(it, Polyline)]
        assert len(polys) == 10
        # The four drops from one splitter share the bus height.
        bus = {
            p.points[1][1] for p in polys if p.meta.data and dict(p.meta.data)["source"] == "s1-0"
        }
        assert len(bus) == 1
        assert "80 m" in to_svg(d)

    def test_routes_are_highlighted_and_checked(self):
        G = clos(2, 2)
        path = nx.shortest_path(G, "leaf1", "leaf2")
        d = topology(G, routes=[Route(path, name="A"), Route([("leaf1", "spine2"),
                                                              ("spine2", "leaf2")])])  # fmt: skip
        svg = to_svg(d, classes=True, interactive=True)
        assert 'data-id="route-0"' in svg and 'data-id="route-1"' in svg
        assert 'class="d-route-0"' in svg and 'class="d-route-1"' in svg
        with pytest.raises(ValueError, match="no edge"):
            topology(G, routes=[Route(["leaf1", "leaf2"])])

    def test_parallel_edges_merge_with_a_count(self):
        G = nx.MultiGraph()
        G.add_node("a", tier=0)
        G.add_node("b", tier=1)
        G.add_edge("a", "b", speed="100G")
        G.add_edge("a", "b", speed="100G")
        d = topology(G, edge_label="{speed}")
        assert "100G ×2" in to_svg(d)
        assert "×2" not in to_svg(topology(G, edge_label="{speed}", merge_parallel=False))

    def test_directed_edges_get_arrows(self):
        G = nx.DiGraph()
        G.add_edge("a", "b")
        nx.set_node_attributes(G, {"a": 0, "b": 1}, "tier")
        lines = [it for it in walk(topology(G).items) if isinstance(it, Line)]
        assert lines and all(line.arrow == "end" for line in lines)

    def test_given_positions_from_a_networkx_layout(self):
        R = nx.cycle_graph(6)
        d = topology(R, pos=nx.circular_layout(R), node_label="R{id}")
        assert "R0" in to_svg(d) and d.view[2] > 0

    def test_label_templates(self):
        assert label("{name} · {speed}", "x", {"name": "leaf1"}) == "leaf1"
        assert label("{length_m:g} m", "x", {}) == "m"
        assert label(lambda n, a: f"<{n}>", "x", {}) == "<x>"

    def test_pdf_and_dxf(self):
        from ictdesigntools.draw.dxf import to_dxf
        from ictdesigntools.draw.pdf import pdf_file

        route = Route(["olt", "s1-1", "ont5"])
        d = topology(gpon(), layout="tree", root="olt", node_style="role",
                     node_shape={"splitter": "circle"}, routes=[route])  # fmt: skip
        assert pdf_file(d).startswith(b"%PDF") and b"ENTITIES" in to_dxf(d)
        assert svg_file(d).startswith(b"<?xml")
