"""The other fabrics of a GPU cluster: the converged Ethernet fabric that carries storage and
in-band management, and the out-of-band (OOB) management network, sized as NVIDIA's DGX
SuperPOD reference architectures size theirs.

The converged fabric is two tiers of Ethernet switches. Each scalable unit (SU) has its own
compute leaves, every node with ``node_ports`` ports spread over them; a group of storage
leaves takes the storage appliances, non-blocking; a pair of management leaves takes the
management nodes; and every leaf has uplinks to every spine. The fabric routes with weighted
ECMP, so a leaf's uplinks need not split evenly over the spines: each spine takes its share,
one more on the first few where they don't.

The OOB network puts a 1 GbE switch (NVIDIA's SN2201) at the top of every rack, for the
nodes' BMCs, the rack's other managed devices and the switches' management ports, joined
by a pair of OOB spines.

``ethernet_fabric`` and ``out_of_band`` build each as a ``network.topology.Topology``;
``superpod_ethernet`` and ``superpod_oob`` build a generation's from
``data/superpods.toml``, at the size NVIDIA tabulates. Two SUs of DGX GB300 NVL72 take four
spines, eight compute leaves, two storage leaves and two management leaves (NVIDIA's Table 4):

>>> c = ethernet_counts(superpod_ethernet("dgx-gb300", 2))
>>> c.spines, c.compute_leaves, c.storage_leaves, c.management_leaves
(4, 8, 2, 2)
"""

from dataclasses import dataclass
from math import ceil

from .rail import superpod, superpods
from .topology import Device, NetLink, Topology

__all__ = ["ethernet_fabric", "out_of_band", "superpod_ethernet", "superpod_oob",
           "EthernetCounts", "ethernet_counts", "spread"]  # fmt: skip


def spread(links: int, over: int) -> list[int]:
    """``links`` shared over ``over`` switches as weighted ECMP shares them: as evenly as they
    go, one more on the first where they don't.

    >>> spread(24, 4), spread(64, 12)
    ([6, 6, 6, 6], [6, 6, 6, 6, 5, 5, 5, 5, 5, 5, 5, 5])
    """
    if over < 1:
        raise ValueError("Links need at least one switch to go to.")
    q, r = divmod(links, over)
    return [q + (1 if i < r else 0) for i in range(over)]


def ethernet_fabric(nodes: int, *, nodes_per_su: int, node_ports: int = 2, gbps: float = 400,
                    leaves_per_su: int = 4, leaf_uplinks: int = 24, storage_leaves: int = 2,
                    storage_links: int = 64, management_leaves: int = 2,
                    management_uplinks: int | None = 24, spines: int | None = None,
                    switch_ports: int = 128, optic: str = "", media: str = "smf",
                    nodes_per_rack: int = 18,
                    name: str = "Converged Ethernet fabric") -> Topology:  # fmt: skip
    """The storage and in-band fabric of ``nodes``, ``nodes_per_su`` to an SU, each node with
    ``node_ports`` of ``gbps``. Each SU has ``leaves_per_su`` compute leaves with
    ``leaf_uplinks`` each; ``storage_leaves`` each take ``storage_links`` from the storage
    and as many up; ``management_leaves`` each take ``management_uplinks`` from the
    management nodes and as many up (None: one to each spine). ``spines`` sets the spine
    count; by default it is the fewest whose ``switch_ports`` (counted at ``gbps``) take every
    uplink. Devices stand in racks: nodes ``nodes_per_rack`` to a rack (``SU1-R01`` …), each
    SU's leaves in its network rack (``SU1-NET``), and the storage and management leaves and
    the spines in ``ETH``; the storage appliances and management nodes (``storage`` and
    ``management-nodes``, one device each) have no rack, being the customer's. Raises
    ValueError when a leaf or the spines run out of ports.
    """
    if nodes < 1 or nodes_per_su < 1 or node_ports < 1 or leaves_per_su < 1:
        raise ValueError("A fabric needs nodes, an SU size, node ports and leaves.")
    if leaves_per_su % node_ports:
        raise ValueError(f"{leaves_per_su} leaves do not take {node_ports} ports a node evenly.")
    groups = leaves_per_su // node_ports  # each node's ports go to one group's leaves
    down = ceil(nodes_per_su / groups)
    if down + leaf_uplinks > switch_ports:
        raise ValueError(f"A compute leaf of {switch_ports} ports cannot take {down} nodes "
                         f"and {leaf_uplinks} uplinks.")  # fmt: skip
    if 2 * storage_links > switch_ports:
        raise ValueError(f"A storage leaf of {switch_ports} ports cannot take {storage_links} "
                         "links each way.")  # fmt: skip
    sus = ceil(nodes / nodes_per_su)
    leaves = [f"eth-su{su}-leaf{k}" for su in range(1, sus + 1)
              for k in range(1, leaves_per_su + 1)]  # fmt: skip
    storage = [f"eth-storage-leaf{k}" for k in range(1, storage_leaves + 1)]
    management = [f"eth-mgmt-leaf{k}" for k in range(1, management_leaves + 1)]
    fixed = len(leaves) * leaf_uplinks + len(storage) * storage_links
    mgmt = management_uplinks or 0
    s = spines or max(1, ceil((fixed + len(management) * mgmt) / switch_ports))
    mgmt = management_uplinks or s
    total = fixed + len(management) * mgmt
    if total > s * switch_ports:
        raise ValueError(f"{s} spines of {switch_ports} ports cannot take {total} uplinks.")
    t = Topology(name, redundant=True)

    def link(a: str, b: str, count: int) -> NetLink:
        return NetLink(a, b, gbps, count, media=media, optic=optic)

    names = [f"eth-spine{i}" for i in range(1, s + 1)]
    t.devices += [Device(n, "spine", location="ETH") for n in names]
    for leaf, ups in ([(n, leaf_uplinks) for n in leaves] + [(n, storage_links) for n in storage]
                      + [(n, mgmt) for n in management]):  # fmt: skip
        unit = leaf.split("-")[1].upper() if leaf.startswith("eth-su") else ""
        t.devices.append(Device(leaf, "leaf", location=f"{unit}-NET" if unit else "ETH"))
        t.links += [link(leaf, sp, c) for sp, c in zip(names, spread(ups, s), strict=True) if c]
    if storage:
        t.devices.append(Device("storage", "server"))  # the appliances, the customer's
        t.links += [link("storage", n, storage_links) for n in storage]
    if management:
        t.devices.append(Device("management-nodes", "server"))
        t.links += [link("management-nodes", n, mgmt) for n in management]
    for su in range(1, sus + 1):
        first = (su - 1) * nodes_per_su
        for k in range(first, min(first + nodes_per_su, nodes)):
            node = f"node{k + 1}"
            rack = f"SU{su}-R{(k - first) // nodes_per_rack + 1:02d}"
            t.devices.append(Device(node, "server", location=rack))
            g = (k - first) // down
            t.links += [link(node, f"eth-su{su}-leaf{g * node_ports + p}", 1)
                        for p in range(1, node_ports + 1)]  # fmt: skip
    return t


def out_of_band(topologies: list[Topology], *, node_ports: int = 1, rack_ports: int = 0,
                switch_ports: int = 48, uplinks: int = 2, uplink_gbps: float = 100,
                spines: int = 2, name: str = "Out-of-band management") -> Topology:  # fmt: skip
    """The OOB network of the devices in ``topologies``: a 1 GbE switch of ``switch_ports``
    at the top of every rack (more where one runs out), each with ``uplinks`` of
    ``uplink_gbps`` spread over ``spines``. Every server takes ``node_ports`` (its BMC, and
    a DPU's), every switch one, and every rack that holds servers ``rack_ports`` more for
    its other managed devices (NVLink switch trays, power shelves, PDUs). A group from
    ``topology.group`` counts its ``quantity``.
    """
    ports: dict[str, int] = {}
    racks_with_servers: set[str] = set()
    seen: set[str] = set()
    for topology in topologies:
        for d in topology.devices:
            if d.name in seen or not d.location:
                continue
            seen.add(d.name)
            each = node_ports if d.tier == "server" else 1
            ports[d.location] = ports.get(d.location, 0) + each * d.quantity
            if d.tier == "server":
                racks_with_servers.add(d.location)
    for rack in racks_with_servers:
        ports[rack] += rack_ports
    t = Topology(name)  # a BMC has one port: each rack's switch has an uplink to each spine
    names = [f"oob-spine{i}" for i in range(1, spines + 1)]
    t.devices += [Device(n, "spine", location="OOB") for n in names]
    for rack in sorted(ports):
        count = ceil(ports[rack] / switch_ports)
        for k, share in enumerate(spread(ports[rack], count), 1):
            sw = f"oob-{rack.lower()}" + (f"-{k}" if count > 1 else "")
            t.devices.append(Device(sw, "leaf", location=rack))
            managed = f"{sw}-managed"
            t.devices.append(Device(managed, "server", location=rack, quantity=share))
            t.links.append(NetLink(managed, sw, 1, share, media="cat6a"))
            shares = zip(names, spread(uplinks, spines), strict=True)
            t.links += [NetLink(sw, sp, uplink_gbps, c, media="smf") for sp, c in shares if c]
    return t


def _size(row: dict, sus: int) -> int:
    sizes = row["eth_sus"]
    fits = [i for i, n in enumerate(sizes) if n >= sus]
    if not fits:
        raise ValueError(f"{row['name']} tabulates its Ethernet fabric to {sizes[-1]} SUs, "
                         f"not {sus}.")  # fmt: skip
    return fits[0]


def _row(slug: str) -> dict:
    row = superpods().get(slug)
    if row is None:
        raise KeyError(f"No SuperPOD {slug!r}; use one of {', '.join(sorted(superpods()))}.")
    if "eth_sus" not in row:
        raise KeyError(f"{row['name']} has no Ethernet fabric in data/superpods.toml: NVIDIA "
                       "publishes no counts for it (#190).")  # fmt: skip
    return row


def superpod_ethernet(slug: str, sus: int = 1, **kw) -> Topology:
    """A generation's converged Ethernet (storage and in-band) fabric at ``sus`` SUs, with
    the spines and storage leaves NVIDIA tabulates for the smallest size that holds them;
    ``**kw`` overrides ``ethernet_fabric``'s arguments. Raises KeyError for a generation
    with no Ethernet row."""
    row = _row(slug)
    i = _size(row, sus)
    args = {
        "nodes_per_su": row["nodes_per_su"], "nodes_per_rack": row["nodes_per_rack"],
        "node_ports": row["eth_node_ports"], "gbps": row["eth_gbps"],
        "leaves_per_su": row["eth_leaves_per_su"], "leaf_uplinks": row["eth_leaf_uplinks"],
        "storage_leaves": row["eth_storage_leaves"][i], "storage_links": row["eth_storage_links"],
        "management_leaves": row["eth_management_leaves"],
        "management_uplinks": row.get("eth_management_uplinks"),
        "spines": row["eth_spines"][i], "switch_ports": row["eth_switch_ports"],
    }  # fmt: skip
    args.update(kw)
    nodes = sus * row["nodes_per_su"]
    return ethernet_fabric(nodes, name=f"{row['name']}, converged Ethernet fabric", **args)


def superpod_oob(slug: str, sus: int = 1) -> Topology:
    """A generation's OOB network at ``sus`` SUs: a switch in every rack of its compute and
    Ethernet fabrics, as ``data/superpods.toml`` counts the ports."""
    row = _row(slug)
    fabrics = [superpod(slug, sus), superpod_ethernet(slug, sus)]
    return out_of_band(fabrics, node_ports=row["oob_node_ports"],
                       rack_ports=row.get("oob_rack_ports", 0), spines=row["oob_spines"],
                       name=f"{row['name']}, out-of-band management")  # fmt: skip


@dataclass(frozen=True, slots=True)
class EthernetCounts:
    """The switches and cables of a converged Ethernet fabric."""

    spines: int
    compute_leaves: int
    storage_leaves: int
    management_leaves: int
    node_links: int
    storage_links: int  # storage to its leaves, each the bandwidth of one port
    uplinks: int  # leaf to spine
    storage_gbps: float


def ethernet_counts(t: Topology) -> EthernetCounts:
    """Switches and cables of a fabric from ``ethernet_fabric``."""
    leaves = [d.name for d in t.devices if d.tier == "leaf"]
    up = [k for k in t.links if k.b.startswith("eth-spine")]
    storage = [k for k in t.links if k.a == "storage"]
    nodes = [k for k in t.links if k.a.startswith("node")]
    return EthernetCounts(
        spines=sum(1 for d in t.devices if d.tier == "spine"),
        compute_leaves=sum(1 for n in leaves if n.startswith("eth-su")),
        storage_leaves=sum(1 for n in leaves if n.startswith("eth-storage")),
        management_leaves=sum(1 for n in leaves if n.startswith("eth-mgmt")),
        node_links=sum(k.count for k in nodes), storage_links=sum(k.count for k in storage),
        uplinks=sum(k.count for k in up),
        storage_gbps=sum(k.total_gbps for k in storage),
    )  # fmt: skip
