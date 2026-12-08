import itertools
import math
from dataclasses import replace

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.connections import Plant
from ictdesigntools.cabling.crossconnect import cross_connect
from ictdesigntools.draw import Polyline, to_svg
from ictdesigntools.draw.dxf import to_dxf
from ictdesigntools.draw.pdf import to_reportlab
from ictdesigntools.spaces.racks import (
    Device,
    DeviceType,
    PortTemplate,
    Rack,
    device_type,
    rack_type,
)  # fmt: skip

from .test_route import overlaps

PANEL = replace(device_type("fiber-enclosure-1u"), is_full_depth=True)  # rear ports show
SWITCH = DeviceType("Switch", front_ports=(PortTemplate("lc", 16),))
CORD = assembly("lc-lc-duplex-om4-2m")


def plant():
    rt = replace(rack_type("generic-4-post-42u"), u_height=12)
    a = Rack(rt, [Device(PANEL, 10, name="FP-A1"), Device(SWITCH, 8, name="SW-A1")], name="A")
    b = Rack(rt, [Device(PANEL, 10, name="FP-B1"), Device(SWITCH, 6, name="SW-B1")], name="B")
    p = Plant.from_racks([a, b])
    for k in range(1, 6, 2):
        pair = [str(k), str(k + 1)]
        p.connect(
            [("SW-A1", "front", n) for n in pair], [("FP-A1", "front", n) for n in pair], CORD
        )
        p.connect(
            [("FP-B1", "front", n) for n in pair], [("SW-B1", "front", n) for n in pair], CORD
        )
    p.connect([("FP-A1", "front", "20"), ("FP-A1", "front", "21")],
              [("FP-B1", "front", "20"), ("FP-B1", "front", "21")], CORD)  # fmt: skip
    p.connect([("FP-A1", "rear", "MPO 1")], [("FP-B1", "rear", "MPO 1")],
              assembly("mpo12-trunk-om4-15m"))  # fmt: skip
    return p, [a, b]


def cables(d):
    return [it for it in d.items if isinstance(it, Polyline) and it.meta.kind == "cable"]


def test_cross_connects_are_orthogonal_and_do_not_overlap():
    p, racks = plant()
    assert p.problems() == []
    d = cross_connect(p, racks)
    runs = cables(d)
    assert len(runs) == 14  # 7 duplex cords, 2 connectors each
    routes = [list(r.points) for r in runs]
    for r in routes:
        assert all(math.isclose(a[0], b[0]) or math.isclose(a[1], b[1])
                   for a, b in itertools.pairwise(r))  # fmt: skip
    assert not overlaps(routes)
    assert "MPO 1" in d.desc  # the rear trunk is not on the front face


def test_cables_are_described_and_interactive():
    p, racks = plant()
    d = cross_connect(p, racks)
    first = cables(d)[0]
    assert first.meta.id == "cable-0" and "LC-LC duplex OM4" in first.title
    svg = to_svg(d, interactive=True)
    assert 'data-id="cable-0"' in svg or 'id="cable-0"' in svg
    assert to_dxf(d) and to_reportlab(d, 500, 300) is not None


def test_the_rear_face_draws_the_trunk():
    p, racks = plant()
    d = cross_connect(p, racks, face="rear")
    assert len(cables(d)) == 1


def test_cables_are_on_the_cabling_layer_over_the_racks():
    p, racks = plant()
    tree = cross_connect(p, racks).layer_tree()
    names = [n.name for n in tree]
    assert names == ["equipment", "cabling", "notes"]
    cabling = tree[names.index("cabling")]
    assert len(cabling.items) == 14 and all(isinstance(it, Polyline) for it in cabling.items)
    subs = [s.name for s in tree[0].sublayers]
    assert subs == ["equipment/ports", "equipment/labels"]  # annotations last
