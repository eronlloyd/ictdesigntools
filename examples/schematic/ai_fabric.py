"""GPU cluster compute fabrics after NVIDIA's DGX SuperPOD reference architectures, with the
fiber they light, drawn and scheduled.

    python examples/schematic/ai_fabric.py [out_dir]

Writes ``b200-fabric.svg`` (127 DGX B200 at 400G NDR in four scalable units),
``b200-fiber-runs.svg`` (its fiber, rack by rack) and ``b300-fabric.svg`` (576 DGX B300 at
800G XDR in eight), and PDFs of them when ``ictdesigntools[pdf]`` is installed.

The switch and cable counts match NVIDIA's published tables; the script checks them. The
rack placement (four nodes to a rack, each SU's leaves in its own network rack, the spines in
one) and the XDR optics' fibers are assumptions: see ``data/optics.toml``.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.network.rail import by_su, fabric_counts, rail_optimized
from ictdesigntools.network.topology import Topology, fiber_runs, group
from ictdesigntools.schematic.models import from_fiber_runs, from_topology


def b200() -> Topology:
    """127 DGX B200, 32 to an SU, eight 400G rails each, on 64-port NDR leaves and spines;
    the UFM takes the 128th node's place."""
    return rail_optimized(127, nodes_per_su=32, rails=8, gbps=400, leaf_ports=64,
                          management_links=4, optic="ndr-400g-sr4",
                          name="DGX B200 SuperPOD compute fabric, 127 nodes")  # fmt: skip


def b300() -> Topology:
    """576 DGX B300, 72 to an SU, eight 800G rails each, on 144-port XDR leaves and spines."""
    return rail_optimized(576, nodes_per_su=72, rails=8, gbps=800, leaf_ports=144,
                          nodes_per_rack=2, optic="xdr-800g-sr4",
                          name="DGX B300 SuperPOD compute fabric, 576 nodes")  # fmt: skip


# What NVIDIA's reference architectures publish, to check the models against.
PUBLISHED = {
    "b200": {"leaves": 32, "spines": 16, "node_links": 1020, "spine_links": 1024,
             "node_modules": 508, "modules": 508 + 1536},
    "b300": {"leaves": 64, "spines": 36, "node_links": 4608, "spine_links": 4608},
}  # fmt: skip


def checked(name: str, t: Topology) -> Topology:
    counts = fabric_counts(t)
    for field, value in PUBLISHED[name].items():
        if getattr(counts, field) != value:
            raise AssertionError(f"{name}: {field} is {getattr(counts, field)}, not {value}.")
    return t


def fabric(t: Topology):
    d = from_topology(group(t, by_su))
    d.legend()
    d.notes([
        "After NVIDIA's DGX SuperPOD reference architecture: switch and cable counts as it "
        "publishes them; rack placement and optics as data/optics.toml states.",
        "Fibers lit: transmit and receive, 8 per 4-lane port; each port's MPO-12 holds 12.",
    ])  # fmt: skip
    return d


def runs():
    """The B200 fabric's fiber, rack to rack."""
    t = b200()
    return from_fiber_runs(fiber_runs(t), "DGX B200 SuperPOD fiber, rack to rack")


def drawings() -> dict[str, Drawing]:
    return {"b200-fabric.svg": fabric(checked("b200", b200())).drawing(),
            "b200-fiber-runs.svg": runs().drawing(),
            "b300-fabric.svg": fabric(checked("b300", b300())).drawing()}  # fmt: skip


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, t in (("b200", b200()), ("b300", b300())):
        print(fabric_counts(checked(name, t)))
    for stem, d in (("b200-fabric", fabric(b200())), ("b200-fiber-runs", runs()),
                    ("b300-fabric", fabric(b300()))):  # fmt: skip
        for ext in (".svg", ".pdf"):
            try:
                print(f"Wrote {d.save(out / (stem + ext))}")
            except ImportError as e:
                print(f"{ext[1:].upper()} output needs an extra: {e}")
