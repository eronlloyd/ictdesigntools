"""Draw the images in the drawing engine feature post.

    python examples/blog/drawing_engine.py [out_dir]

Writes ``fabric.svg`` (a leaf-spine fabric drawn by ``draw.graph``, with a route highlighted),
``gpon.svg`` (a GPON split plan drawn as a tree) and ``cross-connect.svg`` (patch cords routed
between two racks by ``draw.route`` and spread apart where they share a channel).
"""

import sys
from dataclasses import replace
from pathlib import Path

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.connections import Plant
from ictdesigntools.cabling.crossconnect import cross_connect
from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.draw.graph import Route, topology
from ictdesigntools.network.clos import leaf_spine
from ictdesigntools.network.pon import gpon
from ictdesigntools.spaces.racks import Device, DeviceType, PortTemplate, Rack, rack_type


def fabric() -> Drawing:
    """Two spines and four leaves, each leaf with two servers, and the path from a server
    under leaf 1 to one under leaf 4 through spine 2."""
    g = leaf_spine(2, 4, uplink_gbps=400, downlinks=48, downlink_gbps=100, servers=2)
    path = ["leaf1-srv1", "leaf1", "spine2", "leaf4", "leaf4-srv2"]
    return topology(g, node_style="role", routes=[Route(path, "East-west")],
                    title="Leaf-spine fabric, 2 × 4 at 400G")  # fmt: skip


def split_plan() -> Drawing:
    """A 1:2 then 1:4 GPON split, eight ONTs, drawn from the OLT down."""
    g = gpon([2, 4], feeder_m=3000, distribution_m=[800], drop_m=120)
    return topology(g, layout="tree", root="olt", node_style="role",
                    edge_label="{length_m:g} m", title="GPON split plan, 1:8")  # fmt: skip


# --8<-- [start:patching]
def patching() -> Drawing:
    """Two racks, each with a fiber panel and a switch: three cords in each rack and two
    between the panels, routed around the racks and nudged apart."""
    panel = DeviceType("Fiber panel", front_ports=(PortTemplate("lc", 24),))
    switch = DeviceType("Switch", front_ports=(PortTemplate("lc", 16),))
    cord = assembly("lc-lc-duplex-om4-2m")
    rt = replace(rack_type("generic-4-post-42u"), u_height=12)
    a = Rack(rt, [Device(panel, 10, name="FP-A1"), Device(switch, 8, name="SW-A1")], name="A")
    b = Rack(rt, [Device(panel, 10, name="FP-B1"), Device(switch, 6, name="SW-B1")], name="B")
    plant = Plant.from_racks([a, b])
    for k in range(1, 6, 2):
        pair = [str(k), str(k + 1)]
        plant.connect([("SW-A1", "front", n) for n in pair],
                      [("FP-A1", "front", n) for n in pair], cord)  # fmt: skip
        plant.connect([("FP-B1", "front", n) for n in pair],
                      [("SW-B1", "front", n) for n in pair], cord)  # fmt: skip
    plant.connect([("FP-A1", "front", "20"), ("FP-A1", "front", "21")],
                  [("FP-B1", "front", "20"), ("FP-B1", "front", "21")], cord)  # fmt: skip
    return cross_connect(plant, [a, b], title="Cross-connect, racks A and B")


# --8<-- [end:patching]


def drawings() -> dict[str, Drawing]:
    """The post's images, by file name."""
    return {"fabric.svg": fabric(), "gpon.svg": split_plan(), "cross-connect.svg": patching()}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
