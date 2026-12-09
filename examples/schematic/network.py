"""A campus network and a data center fabric, checked and drawn as logical diagrams.

    python examples/schematic/network.py [out_dir]

Writes ``campus-network.svg`` and ``fabric-network.svg``, and PDFs of them when
``ictdesigntools[pdf]`` is installed.

The campus runs a pair of core switches, a pair of distribution switches in each of two
buildings, and access switches under them, every access switch dual-homed
(``redundant=True``). ``network.topology.check`` finds three things to fix, which the
diagram numbers in red. The fabric is built by ``network.clos.leaf_spine``: six leaves of
48 × 100G server ports, each with a 400G uplink to every one of four spines, 3:1.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.network.clos import leaf_spine
from ictdesigntools.network.topology import Device, NetLink, Topology, Vlan, check, from_graph
from ictdesigntools.schematic.models import from_topology


def campus() -> Topology:
    t = Topology("Campus", redundant=True, vlans=[
        Vlan(10, "Staff", "10.10.0.0/22"), Vlan(20, "Voice", "10.20.0.0/22"),
        Vlan(30, "Building systems", "10.30.0.0/24"), Vlan(99, "Management", "10.99.0.0/24"),
    ])  # fmt: skip
    t.devices += [Device("CORE-1", "core"), Device("CORE-2", "core")]
    t.links.append(NetLink("CORE-1", "CORE-2", 100, count=2, lag="Po1", media="smf-os2"))
    for b in ("A", "B"):
        dist = [f"DIST-{b}1", f"DIST-{b}2"]
        t.devices += [Device(n, "distribution") for n in dist]
        t.links += [NetLink(n, core, 40, media="smf-os2") for n in dist
                    for core in ("CORE-1", "CORE-2")]  # fmt: skip
        for k in (1, 2):
            name = f"ACC-{b}{k}"
            t.devices.append(Device(name, "access", access_ports=48, vlans=(10, 20, 99)))
            t.links += [NetLink(name, d, 10, media="mmf-om4", vlans=(10, 20, 99))
                        for d in dist]  # fmt: skip
    # The building systems switch has one uplink, so it is single-homed, and that uplink was
    # left at 1G: two of the three things to find.
    t.devices.append(Device("ACC-B3", "access", access_ports=24, vlans=(30, 99)))
    t.links.append(NetLink("ACC-B3", "DIST-B2", 1, media="cat6a"))
    # ACC-A2's trunk to DIST-A2 was set up before the voice VLAN: the third.
    next(k for k in t.links if k.name == "ACC-A2-DIST-A2").vlans = (10, 99)
    return t


def fabric() -> Topology:
    g = leaf_spine(spines=4, leaves=6, uplink_gbps=400, downlinks=48, downlink_gbps=100)
    return from_graph(g, "Data hall fabric", media="smf-os2")


def diagram(t: Topology):
    d = from_topology(t)
    d.legend()
    d.notes([
        "Oversubscription limits are design guidance (Cisco campus and data center guides), "
        "not a standard; set your own with Topology.max_ratios.",
        "A link's VLANs are listed where they differ from those the switch below carries.",
    ])  # fmt: skip
    return d


def drawings() -> dict[str, Drawing]:
    return {"campus-network.svg": diagram(campus()).drawing(),
            "fabric-network.svg": diagram(fabric()).drawing()}  # fmt: skip


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for t in (campus(), fabric()):
        for p in check(t).problems:
            print(f"{t.name}, {p.kind}: {p.message}")
    for stem, t in (("campus-network", campus()), ("fabric-network", fabric())):
        d = diagram(t)
        for ext in (".svg", ".pdf"):
            try:
                print(f"Wrote {d.save(out / (stem + ext))}")
            except ImportError as e:
                print(f"{ext[1:].upper()} output needs an extra: {e}")
