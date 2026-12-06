import networkx as nx
import pytest

from ictdesigntools.draw import to_svg
from ictdesigntools.draw.graph import Route, topology
from ictdesigntools.network.clos import fabric_report, leaf_spine
from ictdesigntools.network.pon import gpon, ont_losses
from ictdesigntools.optical.budget import OpticalError


class TestGpon:
    def test_split_plan_shape(self):
        g = gpon([4, 8], feeder_m=1000, distribution_m=[300], drop_m=50)
        roles = [a["role"] for a in g.nodes.values()]
        assert roles.count("olt") == 1 and roles.count("splitter") == 1 + 4
        assert roles.count("ont") == 32
        assert nx.is_tree(g.to_networkx())

    def test_single_stage(self):
        g = gpon([32], feeder_m=3000, drop_m=100)
        assert sum(a["role"] == "ont" for a in g.nodes.values()) == 32

    def test_loss_matches_the_budget_formula(self):
        g = gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
        loss = ont_losses(g)["ont-1"]
        # 2.46 km × 0.30 dB/km + 6 connectors × 0.5 + 6 splices × 0.1 + (10.7 + 7.4) + 3 margin
        assert loss.loss.total_db == pytest.approx(2.46 * 0.30 + 3.0 + 0.6 + 18.1 + 3.0)
        assert loss.path == ("olt", "s1-1", "s2-1", "ont-1")
        assert loss.margin_db == pytest.approx(28 - loss.loss.total_db)
        assert g.nodes["ont-1"]["passes"] is True

    def test_long_drops_fail_the_class(self):
        g = gpon([8, 8], feeder_m=10000, distribution_m=[500], drop_m=100)
        b = ont_losses(g, pon_class="gpon-b-plus")
        c = ont_losses(g, pon_class="gpon-c-plus")
        assert not b["ont-1"].passes and c["ont-1"].passes

    def test_errors(self):
        with pytest.raises(OpticalError, match="1:3"):
            gpon([3], feeder_m=100)
        with pytest.raises(OpticalError, match="1:256"):
            gpon([16, 16], feeder_m=100)
        with pytest.raises(OpticalError, match="class"):
            ont_losses(gpon([8], feeder_m=100), pon_class="nope")

    def test_draw_with_pass_fail_and_a_route(self):
        g = gpon([4, 4], feeder_m=1500, distribution_m=[300], drop_m=60)
        ont_losses(g)
        d = topology(
            g, layout="tree", root="olt", node_label="{label}",
            node_style=lambda n, a: a["role"] if a["role"] != "ont" else
            ("ont-pass" if a["passes"] else "ont-fail"),
            node_shape={"splitter": "circle"}, edge_label="{length_m:g} m",
            routes=[Route(["olt", "s1-1", "s2-1", "ont-1"], name="ONT 1")],
        )  # fmt: skip
        svg = to_svg(d, classes=True, interactive=True)
        assert 'data-loss-db="' in svg and 'class="d-node-ont-pass"' in svg


class TestClos:
    def test_report(self):
        f = leaf_spine(spines=4, leaves=8, uplink_gbps=400, downlinks=48, downlink_gbps=100)
        r = fabric_report(f)
        assert (r.oversubscription, r.ecmp_paths, r.bisection_gbps) == (3.0, 4, 8 * 1600)

    def test_multiple_uplinks_and_servers(self):
        f = leaf_spine(2, 4, 100, 48, 25, uplinks=2, servers=3)
        assert f.multigraph and fabric_report(f).ecmp_paths == 4
        assert sum(a["role"] == "server" for a in f.nodes.values()) == 12
        G = f.to_networkx()
        assert G.number_of_edges("spine1", "leaf1") == 2
        d = topology(f, node_style="role", edge_label="{speed}")
        assert "100G ×2" in to_svg(d)

    def test_errors(self):
        with pytest.raises(ValueError):
            leaf_spine(0, 1, 100, 1, 10)
