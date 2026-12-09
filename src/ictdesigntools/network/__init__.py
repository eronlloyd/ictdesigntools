"""Networks built on the cabling and optical layers.

* ``subnet``: IPv4 and IPv6 subnet calculations
* ``pon``: GPON split plans as a graph, and the loss to every ONT
* ``topology``: logical networks tier by tier: oversubscription, redundant uplinks and VLANs
  checked, for ``schematic.models.from_topology`` to draw
* ``clos``: leaf-spine (two-tier Clos) fabrics: oversubscription and equal-cost paths
* ``roadm``: ROADM networks: routes, filter chains, OSNR, latency, and span diagrams with
  power-level charts
"""
