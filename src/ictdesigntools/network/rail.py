"""Rail-optimized fabrics for GPU clusters: the topology, sized as NVIDIA's DGX SuperPOD
reference architectures size theirs, and the fiber it lights.

A rail-optimized fabric gathers its nodes into scalable units (SUs). Each node has one
fabric port per GPU, its *rails*; within an SU, every node's port on rail *r* goes to that
rail's leaf (or, where an SU outgrows one switch, to one of the rail's leaves), so traffic
between like GPUs is one hop. The leaves are non-blocking, with as many links up as down,
and every leaf has the same number of links to every spine above it. A *twin-plane* fabric
repeats all of it once per plane, each GPU with a port in each.

Two tiers put every leaf under one set of spines. Three tiers, as the DGX GB200 SuperPOD
does, give each rail of each SU its own spine-leaf group (SLG) and join the SLGs through core
groups: core group *g* holds the *g*-th spine of every SLG.

``rail_optimized`` builds it as a ``network.topology.Topology``, each device in a rack, so
``topology.fiber_runs`` can add up the fiber between racks and ``topology.group`` (with
``by_su``) can gather it for drawing. ``superpod`` builds a generation from
``data/superpods.toml``. Spine counts are the fewest that hold every uplink and spread each
leaf's evenly, which is how NVIDIA's published tables come out: four SUs of 32 DGX B200 take
32 leaves and 16 spines, with 1,020 node and 1,024 spine cables (four of the node cables for
the UFM, which takes one node's place):

>>> r = fabric_counts(superpod("dgx-b200", nodes=127))
>>> r.leaves, r.spines, r.node_links, r.spine_links
(32, 16, 1020, 1024)
"""

from dataclasses import dataclass
from math import ceil

from .topology import Device, NetLink, Topology, fiber_runs

__all__ = ["rail_optimized", "spine_count", "superpod", "superpods", "FabricCounts",
           "fabric_counts", "by_su"]  # fmt: skip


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
                   leaf_ports: int = 64, spine_ports: int | None = None,
                   leaves_per_rail: int = 1, planes: int = 1, tiers: int = 2,
                   spines: int | None = None, optic: str = "", media: str = "mmf-om4",
                   management_links: int = 0, nodes_per_rack: int = 4,
                   name: str = "Compute fabric") -> Topology:  # fmt: skip
    """A rail-optimized, non-blocking fabric of ``nodes``, ``nodes_per_su`` to a scalable
    unit, each node with ``rails`` ports of ``gbps`` in each of ``planes``. An SU has
    ``leaves_per_rail`` leaves on each rail, of ``leaf_ports``, each taking its share of the
    SU's nodes and as many uplinks; the spines (and core switches) have ``spine_ports``, the
    leaves' by default. ``tiers=3`` gives each rail of each SU its own spines, joined by core
    groups. ``spines`` sets the spines per plane of a two-tier fabric instead of the fewest.
    Links carry ``optic`` (a row of ``data/optics.toml``) and ``media``.

    ``management_links`` links a fabric manager (NVIDIA's UFM) to the last SU's leaves, one
    rail each. Devices stand in racks: nodes ``nodes_per_rack`` to a rack (``SU1-R01`` …),
    each SU's leaves in its network rack (``SU1-NET``), a three-tier SU's spines in
    ``SU1-SPINE``, and the spines or cores in ``SPINE`` or ``CORE`` (one per plane, ``-P1``).
    Raises ValueError when a leaf cannot take its nodes and uplinks, or the manager has no
    free port.
    """
    if nodes < 1 or nodes_per_su < 1 or rails < 1 or planes < 1 or leaves_per_rail < 1:
        raise ValueError("A fabric needs nodes, an SU size, rails, planes and leaves.")
    if nodes_per_su % leaves_per_rail:
        raise ValueError(f"{nodes_per_su} nodes do not split evenly over {leaves_per_rail} "
                         "leaves per rail.")  # fmt: skip
    if tiers not in (2, 3):
        raise ValueError("A rail-optimized fabric has two tiers or three.")
    per_leaf = nodes_per_su // leaves_per_rail
    if 2 * per_leaf > leaf_ports:
        raise ValueError(f"A non-blocking leaf of {leaf_ports} ports takes at most "
                         f"{leaf_ports // 2} nodes, not {per_leaf}.")  # fmt: skip
    spine_ports = spine_ports or leaf_ports
    sus = ceil(nodes / nodes_per_su)
    if management_links and (nodes - (sus - 1) * nodes_per_su > nodes_per_su - 1
                             or management_links > rails):  # fmt: skip
        raise ValueError("The last SU's leaves have no port free for the fabric manager: "
                         "leave a node out, as NVIDIA's designs do.")  # fmt: skip
    t = Topology(name)

    def link(a: str, b: str, count: int = 1) -> NetLink:
        return NetLink(a, b, gbps, count, media=media, optic=optic)

    for p in range(1, planes + 1):
        pre = f"p{p}-" if planes > 1 else ""
        tag = f"-P{p}" if planes > 1 else ""
        leaves = {(su, r, k): f"{pre}su{su}-r{r}-leaf{k}" for su in range(1, sus + 1)
                  for r in range(1, rails + 1) for k in range(1, leaves_per_rail + 1)}  # fmt: skip
        t.devices += [Device(n, "leaf", location=f"SU{su}-NET{tag}")
                      for (su, _, _), n in leaves.items()]  # fmt: skip
        if tiers == 2:
            s = spines or spine_count(len(leaves), per_leaf, spine_ports)
            if per_leaf % s:
                raise ValueError(f"{s} spines do not spread {per_leaf} uplinks evenly.")
            names = [f"{pre}spine{i}" for i in range(1, s + 1)]
            t.devices += [Device(n, "spine", location=f"SPINE{tag}") for n in names]
            t.links += [link(leaf, sp, per_leaf // s) for leaf in leaves.values() for sp in names]
        else:
            s = spine_count(leaves_per_rail, per_leaf, spine_ports // 2)
            down = leaves_per_rail * per_leaf // s  # each spine's links down, and as many up
            cores = spine_count(sus * rails, down, spine_ports)
            for g in range(1, s + 1):
                t.devices += [Device(f"{pre}core{g}-{c}", "super-spine", location=f"CORE{tag}")
                              for c in range(1, cores + 1)]  # fmt: skip
            for su in range(1, sus + 1):
                for r in range(1, rails + 1):
                    for g in range(1, s + 1):
                        sp = f"{pre}su{su}-r{r}-spine{g}"
                        t.devices.append(Device(sp, "spine", location=f"SU{su}-SPINE{tag}"))
                        t.links += [link(leaves[(su, r, k)], sp, per_leaf // s)
                                    for k in range(1, leaves_per_rail + 1)]  # fmt: skip
                        t.links += [link(sp, f"{pre}core{g}-{c}", down // cores)
                                    for c in range(1, cores + 1)]  # fmt: skip

    for su in range(1, sus + 1):
        first = (su - 1) * nodes_per_su
        for k in range(first, min(first + nodes_per_su, nodes)):
            node = f"node{k + 1}"
            rack = f"SU{su}-R{(k - first) // nodes_per_rack + 1:02d}"
            t.devices.append(Device(node, "server", location=rack))
            leaf = (k - first) // per_leaf + 1
            for p in range(1, planes + 1):
                pre = f"p{p}-" if planes > 1 else ""
                t.links += [link(node, f"{pre}su{su}-r{r}-leaf{leaf}") for r in range(1, rails + 1)]
    if management_links:
        t.devices.append(Device("ufm", "server", location=f"SU{sus}-NET"))
        t.links += [link("ufm", f"su{sus}-r{r}-leaf{leaves_per_rail}")
                    for r in range(1, management_links + 1)]  # fmt: skip
    return t


def superpods() -> dict[str, dict]:
    """The rows of ``data/superpods.toml``, by slug."""
    from ..data import rows

    return {row["slug"]: row for row in rows("superpods", "superpod")}


def superpod(slug: str, sus: int = 1, *, nodes: int | None = None, **kw) -> Topology:
    """The compute fabric of an NVIDIA DGX SuperPOD generation (a row of
    ``data/superpods.toml``) at ``sus`` scalable units, or at ``nodes`` nodes; ``**kw``
    overrides the row (``spines=9``, ``nodes_per_rack=4``). Where the generation has a UFM,
    it takes one node's place, as NVIDIA's designs do.

    >>> fabric_counts(superpod("dgx-gb200", 2)).cores
    18
    """
    row = superpods().get(slug)
    if row is None:
        raise KeyError(f"No SuperPOD {slug!r}; use one of {', '.join(sorted(superpods()))}.")
    keys = ("nodes_per_su", "nodes_per_rack", "rails", "leaves_per_rail", "planes", "gbps",
            "tiers", "optic")  # fmt: skip
    args = {k: row[k] for k in keys}
    args["leaf_ports"] = row["switch_ports"]
    args["management_links"] = row.get("management_links", 0)
    args.update(kw)
    if nodes is None:
        nodes = sus * row["nodes_per_su"] - (1 if args["management_links"] else 0)
    return rail_optimized(nodes, name=f"{row['name']}, compute fabric", **args)


@dataclass(frozen=True, slots=True)
class FabricCounts:
    """What a fabric takes: its switches, links (cables) by tier, transceiver modules and
    fiber."""

    nodes: int
    leaves: int
    spines: int
    cores: int
    node_links: int  # node and manager to leaf
    spine_links: int  # leaf to spine
    core_links: int  # spine to core
    modules: int  # twin-port transceivers, nodes and switches
    node_modules: int
    lit_fibers: int
    strands: int


def fabric_counts(t: Topology, ports_per_module: int = 2,
                  node_ports_per_module: int | None = None) -> FabricCounts:  # fmt: skip
    """Switches, cables, transceivers and fiber of a fabric from ``rail_optimized`` (or any
    topology of ``server``, ``leaf``, ``spine`` and ``super-spine`` devices). Transceivers
    are counted per device, ``ports_per_module`` ports to each (two for a twin-port OSFP),
    and in the nodes ``node_ports_per_module`` (the same by default)."""
    tiers = {d.name: d.tier for d in t.devices}
    ports = dict.fromkeys(tiers, 0)
    by_tier = {"node": 0, "spine": 0, "core": 0}
    for k in t.links:
        ports[k.a] += k.count
        ports[k.b] += k.count
        ends = {tiers[k.a], tiers[k.b]}
        kind = "core" if "super-spine" in ends else "spine" if "spine" in ends else "node"
        by_tier[kind] += k.count
    per_node = node_ports_per_module or ports_per_module
    modules = {n: ceil(p / (per_node if tiers[n] == "server" else ports_per_module))
               for n, p in ports.items()}  # fmt: skip
    servers = [d.name for d in t.devices if d.tier == "server" and d.name != "ufm"]
    runs = fiber_runs(t, by=lambda d: d.tier)
    count = {tier: sum(1 for v in tiers.values() if v == tier) for tier in set(tiers.values())}
    return FabricCounts(
        nodes=len(servers), leaves=count.get("leaf", 0), spines=count.get("spine", 0),
        cores=count.get("super-spine", 0), node_links=by_tier["node"],
        spine_links=by_tier["spine"], core_links=by_tier["core"],
        modules=sum(modules.values()) - modules.get("ufm", 0),
        node_modules=sum(modules[n] for n in servers),
        lit_fibers=sum(r.lit_fibers for r in runs), strands=sum(r.strands for r in runs),
    )  # fmt: skip


def by_su(device: Device) -> str:
    """A ``topology.group`` key for a fabric from ``rail_optimized``: each SU's nodes, each
    SU's leaves (and, in three tiers, spines), the spines or cores, the fabric manager, and
    each plane apart.

    >>> by_su(Device("node5", "server", location="SU2-R02")), by_su(Device("s", "spine"))
    ('SU2 nodes', 'Spines')
    >>> by_su(Device("p2-su1-r1-leaf1", "leaf", location="SU1-NET-P2"))
    'P2 SU1 leaves'
    """
    if device.name == "ufm":
        return "UFM"
    plane = device.location.rsplit("-P", 1)[1] if "-P" in device.location else ""
    pre = f"P{plane} " if plane else ""
    su = device.location.split("-")[0] if device.location.startswith("SU") else ""
    kind = {"leaf": "leaves", "spine": "spines", "super-spine": "cores"}.get(device.tier,
                                                                            "nodes")  # fmt: skip
    label = f"{pre}{su} {kind}".strip() if su else f"{pre}{kind}"
    return label[0].upper() + label[1:]
