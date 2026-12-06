import pytest

from ictdesigntools.draw import Polygon, Text, to_svg
from ictdesigntools.network.roadm import (
    GROUP_INDEX,
    Link,
    Network,
    Roadm,
    RoadmError,
    path_drawing,
    route_and_select,
)
from ictdesigntools.optical.filters import Filter
from ictdesigntools.optical.media import fiber
from ictdesigntools.optical.osnr import Amplifier, Stage, link_osnr


def ring(**node_kwargs):
    net = Network()
    for name in "ABCD":
        net.add(route_and_select(name, **node_kwargs))
    for a, b, km in [("A", "B", 80), ("B", "C", 70), ("C", "D", 90), ("D", "A", 300)]:
        net.link(a, b, Link("G.652.D", km))
    return net


def test_degrees_and_shortest_route():
    net = ring()
    assert [net.degree(n) for n in "ABCD"] == [2, 2, 2, 2]
    assert net.route("A", "D") == ("A", "B", "C", "D")
    assert net.route("A", "B") == ("A", "B")
    net.link("A", "C", Link("G.652.D", 100))
    assert net.degree("A") == 3
    assert net.route("A", "D") == ("A", "C", "D")


def test_filter_chain_and_loss_without_amplifiers():
    net = ring(passband_ghz=75)
    p = net.path("A", "C")
    kinds = [f.kind for f in p.filters]
    assert kinds == ["mux", "wss", "wss", "wss", "wss", "demux"]
    assert p.filter_loss_db == 4 + 6 + 12 + 6 + 4
    per_km = fiber("G.652.D").attenuation_db_per_km(1550)
    assert p.fibre_loss_db == pytest.approx(150 * per_km)
    assert p.osnr is None
    assert p.received_dbm == pytest.approx(-p.total_loss_db)
    assert p.passband_ghz == pytest.approx(75 * 4 ** (-1 / 6))


def test_osnr_matches_the_hand_built_chain():
    amp = Amplifier(5.0)
    net = ring(preamp=amp, booster=amp)
    p = net.path("A", "C", launch_dbm=1.0)
    ab, bc = (net.between(*h).loss_db() for h in [("A", "B"), ("B", "C")])
    expected = link_osnr(1.0, [Stage(10, amp), Stage(ab, amp), Stage(12, amp), Stage(bc, amp)])
    assert p.osnr.osnr_db == pytest.approx(expected.osnr_db)
    assert p.received_dbm == pytest.approx(1.0 - 10)


def test_without_boosters_the_preamp_makes_up_the_filters_too():
    amp = Amplifier(5.0)
    net = ring(preamp=amp)
    p = net.path("A", "C")
    ab = net.between("A", "B").loss_db()
    assert p.osnr.stages[0].input_dbm == pytest.approx(-10 - ab)
    assert len(p.osnr.stages) == 2


def test_latency_and_explicit_route():
    net = ring()
    p = net.path("A", "D", route=["A", "D"])
    assert p.route == ("A", "D")
    assert p.latency_us == pytest.approx(300 * GROUP_INDEX / 0.299792458)
    assert 4.8 < p.latency_us / 300 < 5.0


def test_node_latency_adds():
    net = Network()
    net.add(
        Roadm("X", add=(Filter("mux", 3),), drop=(Filter("demux", 3),), express=(), latency_us=2.0)
    )
    net.add(Roadm("Y", add=(), drop=(Filter("demux", 3),), express=(), latency_us=3.0))
    net.link("X", "Y", Link("G.652.D", 10))
    p = net.path("X", "Y")
    assert p.latency_us == pytest.approx(10 * GROUP_INDEX / 0.299792458 + 5)
    assert p.filter_loss_db == 6
    assert p.passband_ghz is None


def test_graph_for_drawing():
    g = ring().to_graph()
    assert g.nodes["A"] == {"role": "roadm", "degree": 2, "label": "A"}
    assert len(g.edges) == 4
    assert {e.attrs["length_km"] for e in g.edges} == {80, 70, 90, 300}


def test_errors():
    net = ring()
    with pytest.raises(RoadmError):
        net.link("A", "Z", Link("G.652.D", 1))
    with pytest.raises(RoadmError):
        net.link("A", "A", Link("G.652.D", 1))
    with pytest.raises(RoadmError):
        Link("G.652.D", 0)
    with pytest.raises(RoadmError):
        net.route("A", "Z")
    with pytest.raises(RoadmError):
        net.path("A", route=["A"])
    net.add(route_and_select("E"))
    with pytest.raises(RoadmError):
        net.route("A", "E")
    with pytest.raises(RoadmError):
        net.between("A", "C")


def test_levels_and_drawing():
    amp = Amplifier(5.0)
    p = ring(passband_ghz=75, preamp=amp, booster=amp).path("A", "C")
    events = [lv.event for lv in p.levels]
    assert events == ["A add port", "A add filters", "A booster", "B input", "B pre-amplifier",
                      "B express filters", "B booster", "C input", "C pre-amplifier",
                      "C drop port"]  # fmt: skip
    assert p.levels[-1].dbm == p.received_dbm
    assert [lv.km for lv in p.levels if lv.event.endswith("input")] == [80, 150]
    d = path_drawing(p)
    texts = [t.text for t in d.items if isinstance(t, Text)]
    assert any("OSNR" in t for t in texts) and "-10.0 dBm" in texts
    assert sum(isinstance(it, Polygon) and it.style == "amp" for it in d.items) == 4
    assert to_svg(d).startswith("<svg")
    plain = path_drawing(ring().path("A", "B"))
    assert not any(isinstance(it, Polygon) for it in plain.items)
