# Draw a logical network diagram

A logical network diagram shows the switches tier by tier, the links between them and the
VLANs they carry: the picture a network is designed and reviewed from. This recipe models a
campus network with [`network.topology`](../reference/network/topology.md). `check` works
out each switch's oversubscription and tests its uplinks and VLANs. The result is drawn with
[`schematic.models.from_topology`](../reference/schematic/models.md). The whole script is
[`examples/schematic/network.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/network.py).

![A campus network: two core switches, two pairs of distribution switches and five access switches, the links labeled by speed, each switch with its oversubscription, the VLANs under each access switch and a table of them, and three problems numbered in red](images/campus-network.svg)

## Model the switches, links and VLANs

A `Topology` holds the `Device`s, each in a tier from
[`data/network.toml`](https://github.com/eronlloyd/ictdesigntools/blob/main/src/ictdesigntools/data/network.toml):
`core`, `distribution` and `access` for a campus, `spine` and `leaf` for a fabric. An access
switch has its access ports and the VLANs it puts them on. Each `NetLink` runs from a switch
up to one in the tier above (or to a peer in its own tier), with its speed, the number of
links bundled, and the VLANs it allows (`None` allows all):

```pycon
>>> from ictdesigntools.network.topology import Device, NetLink, Topology, Vlan, check
>>> t = Topology("Campus", redundant=True, vlans=[Vlan(10, "Staff"), Vlan(20, "Voice")])
>>> t.devices += [
...     Device("CORE-1", "core"),
...     Device("CORE-2", "core"),
...     Device("DIST-1", "distribution"),
...     Device("DIST-2", "distribution"),
...     Device("ACC-1", "access", access_ports=48, access_gbps=1, vlans=(10, 20)),
... ]
>>> t.links += [NetLink(d, c, 40) for d in ("DIST-1", "DIST-2") for c in ("CORE-1", "CORE-2")]
>>> t.links += [NetLink("ACC-1", d, 10, vlans=(10, 20)) for d in ("DIST-1", "DIST-2")]
>>> report = check(t)
>>> report.problems, report.capacity["ACC-1"].ratio
((), 2.4)
```

## What the check finds

- **Oversubscription:** a switch whose downstream capacity (its access ports, or its links
  from the tier below) is more than its tier allows over its uplinks. Cisco's campus design
  guide suggests 20:1 at the access tier and 4:1 at distribution; a leaf is held to 3:1, a
  common target. These are guidance, not a standard: set your own with
  `Topology.max_ratios`, such as `{"leaf": 1}` for a non-blocking fabric.
- **Uplinks:** a switch below the top tier with no uplink, and, with `redundant=True`, one
  whose uplinks all go to the same switch.
- **VLANs:** a VLAN that a switch carries but one of its uplinks does not allow, so it never
  reaches the tier above, and a VLAN used but never named:

```pycon
>>> t.links[-1].vlans = (10,)
>>> [p.message for p in check(t).problems]
['ACC-1-DIST-2 does not allow VLAN 20, which ACC-1 carries.']
```

## Draw the diagram

`from_topology` draws each tier as a row of switches, the core at the top, each switch with
its ports and oversubscription. Links are drawn by their media and labeled with their speed,
once beside the row where every uplink from it runs at one speed. A link's VLANs are written
on it where they differ from those of the switch below. Under the access switches go their
VLANs, and below the diagram a table of the VLANs and the problems, numbered in red where
they are:

```pycon
>>> from ictdesigntools.schematic.models import from_topology
>>> d = from_topology(t)
>>> d.save("campus-network.svg")  # doctest: +SKIP
```

## Draw a fabric

A leaf-spine fabric from [`network.clos`](../reference/network/clos.md) becomes a topology with
`from_graph`, which bundles parallel links into one `NetLink` with a count and gives each
leaf its server ports:

```pycon
>>> from ictdesigntools.network.clos import leaf_spine
>>> from ictdesigntools.network.topology import from_graph
>>> g = leaf_spine(spines=4, leaves=6, uplink_gbps=400, downlinks=48, downlink_gbps=100)
>>> fabric = from_graph(g, "Data hall fabric", media="smf-os2")
>>> check(fabric).capacity["leaf1"].ratio
3.0
```

To count the fiber a fabric lights, and to build the rail-optimized fabrics of GPU clusters,
see [plan the fiber for a GPU cluster fabric](ai-fabric.md).

![A leaf-spine fabric: four spines and six leaves, every leaf linked to every spine at 400G, each leaf 3:1](images/fabric-network.svg)
