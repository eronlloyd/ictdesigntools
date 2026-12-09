"""Rail-optimized fabrics for GPU clusters: the topology, sized as NVIDIA's DGX SuperPOD
reference architectures size theirs, and the fiber it lights.

A rail-optimized fabric gathers its nodes into scalable units (SUs). Each node has one
fabric port per GPU, its *rails*; within an SU, every node's port on rail *r* goes to that
rail's leaf, so traffic between like GPUs is one hop. The leaves are non-blocking: half their
ports face the nodes and half the spines, and every leaf has the same number of links to
every spine. ``rail_optimized`` builds it as a ``network.topology.Topology``, each device
with its rack, so ``topology.fiber_runs`` can add up the fiber between racks and
``topology.group`` can gather an SU's nodes and leaves for drawing.

The spine count is the smallest that holds every leaf's uplinks and divides them evenly,
which is how NVIDIA's published tables come out: four SUs of 32 DGX B200 at 400G take 32
leaves and 16 spines of 64 ports, with 1,020 node and 1,024 spine cables (four of the node
cables for the UFM, which takes one node's place):

>>> f = rail_optimized(127, nodes_per_su=32, gbps=400, leaf_ports=64, management_links=4,
...                    optic="ndr-400g-sr4")
>>> r = fabric_counts(f)
>>> r.leaves, r.spines, r.node_links, r.spine_links, r.modules
(32, 16, 1020, 1024, 2044)

NVIDIA's twin-port OSFP carries two ports, so ``modules`` counts transceivers by halves of
each device's ports: 508 in the nodes and 1,536 in the switches for that fabric.
"""

from dataclasses import dataclass
from math import ceil

from .topology import Device, NetLink, Topology, fiber_runs

__all__ = ["rail_optimized", "spine_count", "FabricCounts", "fabric_counts", "by_su"]


def spine_count(leaves: int, uplinks: int, spine_ports: int) -> int:
    """The fewest spines that take ``leaves`` × ``uplinks`` links on ``spine_ports`` each,
    with each leaf's uplinks spread evenly over them.

    >>> spine_count(32, 72, 144), spine_count(64, 72, 144), spine_count(24, 32, 64)
    (18, 36, 16)
    """
    s = max(1, ceil(leaves * uplinks / spine_ports))
    while uplinks % s:
        s += 1
        if s > uplinks:
            raise ValueError(f"No spine count spreads {uplinks} uplinks evenly.")
    if leaves * uplinks / s > spine_ports:
        raise ValueError(f"{s} spines of {spine_ports} ports cannot take every uplink.")
    return s


def rail_optimized(nodes: int, *, nodes_per_su: int, rails: int = 8, gbps: float = 400,
                   leaf_ports: int = 64, spine_ports: int | None = None, optic: str = "",
                   media: str = "mmf-om4", management_links: int = 0, nodes_per_rack: int = 4,
                   name: str = "Compute fabric") -> Topology:  # fmt: skip
    """A rail-optimized, non-blocking two-tier fabric of ``nodes``, ``nodes_per_su`` to a
    scalable unit, each node with ``rails`` ports of ``gbps``. Each SU has a leaf per rail
    of ``leaf_ports``; the spines have ``spine_ports`` (the leaves' by default). Links carry
    ``optic`` (a row of ``data/optics.toml``) and ``media``, for their fiber.

    ``management_links`` links a fabric manager (NVIDIA's UFM) to the last SU's first leaves.
    Devices stand in racks: nodes ``nodes_per_rack`` to a rack (``SU1-R01`` …), each SU's
    leaves in its network rack (``SU1-NET``), the spines in ``SPINE``. Raises ValueError when
    an SU has more nodes than half a leaf's ports, or the manager no free port.
    """
    if nodes < 1 or nodes_per_su < 1 or rails < 1:
        raise ValueError("A fabric needs nodes, an SU size and at least one rail.")
    uplinks = leaf_ports // 2
    if nodes_per_su > uplinks:
        raise ValueError(f"A non-blocking leaf of {leaf_ports} ports takes at most {uplinks} "
                         f"nodes, not {nodes_per_su}.")  # fmt: skip
    sus = ceil(nodes / nodes_per_su)
    t = Topology(name)
    spines = spine_count(sus * rails, uplinks, spine_ports or leaf_ports)
    t.devices += [Device(f"spine{s}", "spine", location="SPINE") for s in range(1, spines + 1)]
    for su in range(1, sus + 1):
        leaves = [f"su{su}-leaf{r}" for r in range(1, rails + 1)]
        t.devices += [Device(n, "leaf", location=f"SU{su}-NET") for n in leaves]
        per_spine = uplinks // spines
        t.links += [NetLink(leaf, f"spine{s}", gbps, per_spine, media=media, optic=optic)
                    for leaf in leaves for s in range(1, spines + 1)]  # fmt: skip
        first = (su - 1) * nodes_per_su
        for k in range(first, min(first + nodes_per_su, nodes)):
            node = f"node{k + 1}"
            rack = f"SU{su}-R{(k - first) // nodes_per_rack + 1:02d}"
            t.devices.append(Device(node, "server", location=rack))
            t.links += [NetLink(node, leaf, gbps, media=media, optic=optic) for leaf in leaves]
        if su == sus and management_links:
            if nodes - first >= uplinks or management_links > rails:
                raise ValueError("The last SU's leaves have no port free for the fabric "
                                 "manager: leave a node out, as NVIDIA's designs do.")  # fmt: skip
            t.devices.append(Device("ufm", "server", location=f"SU{su}-NET"))
            t.links += [NetLink("ufm", leaf, gbps, media=media, optic=optic)
                        for leaf in leaves[:management_links]]  # fmt: skip
    return t


@dataclass(frozen=True, slots=True)
class FabricCounts:
    """What a fabric takes: its switches, links (cables) by tier, transceiver modules and
    fiber."""

    nodes: int
    leaves: int
    spines: int
    node_links: int  # node and manager to leaf
    spine_links: int  # leaf to spine
    modules: int  # twin-port transceivers, nodes and switches
    node_modules: int
    lit_fibers: int
    strands: int


def fabric_counts(t: Topology, ports_per_module: int = 2,
                  node_ports_per_module: int | None = None) -> FabricCounts:  # fmt: skip
    """Switches, cables, transceivers and fiber of a fabric from ``rail_optimized`` (or any
    topology of ``server``, ``leaf`` and ``spine`` devices). Transceivers are counted per
    device, ``ports_per_module`` ports to each (two for a twin-port OSFP), and in the nodes
    ``node_ports_per_module`` (the same by default; one where each GPU has its own)."""
    tiers = {d.name: d.tier for d in t.devices}
    ports = dict.fromkeys(tiers, 0)
    node_links = spine_links = 0
    for k in t.links:
        ports[k.a] += k.count
        ports[k.b] += k.count
        if "spine" in (tiers[k.a], tiers[k.b]):
            spine_links += k.count
        else:
            node_links += k.count
    per_node = node_ports_per_module or ports_per_module
    modules = {n: ceil(p / (per_node if tiers[n] == "server" else ports_per_module))
               for n, p in ports.items()}  # fmt: skip
    servers = [d for d in t.devices if d.tier == "server" and d.name != "ufm"]
    runs = fiber_runs(t, by=lambda d: d.tier)
    return FabricCounts(
        nodes=len(servers),
        leaves=sum(1 for v in tiers.values() if v == "leaf"),
        spines=sum(1 for v in tiers.values() if v == "spine"),
        node_links=node_links,
        spine_links=spine_links,
        modules=sum(modules[n] for n, v in tiers.items() if v != "server") + sum(
            modules[d.name] for d in servers),
        node_modules=sum(modules[d.name] for d in servers),
        lit_fibers=sum(r.lit_fibers for r in runs),
        strands=sum(r.strands for r in runs),
    )  # fmt: skip


def by_su(device: Device) -> str:
    """A ``topology.group`` key for a fabric from ``rail_optimized``: each SU's nodes, each
    SU's leaves, the spines, and the fabric manager.

    >>> by_su(Device("node5", "server", location="SU2-R02")), by_su(Device("s", "spine"))
    ('SU2 nodes', 'Spines')
    """
    su = device.location.split("-")[0]
    if device.tier == "spine":
        return "Spines"
    if device.name == "ufm":
        return "UFM"
    return f"{su} {'leaves' if device.tier == 'leaf' else 'nodes'}"
