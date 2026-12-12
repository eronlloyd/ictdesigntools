"""Calculations and reference data for ICT design.

Subpackages:

* ``pathways``: conduit fill, cable tray fill and load, pulling tension, duct banks, microtrenches
* ``cabling``: cable types and lines, assemblies and channels, connectors and panels, polarity,
  fiber splices
* ``optical``: fiber classes and optical loss and power budgets
* ``copper``: twisted-pair categories and coaxial cables, with their limits across frequency
* ``network``: IPv4 and IPv6 subnets, GPON split plans, leaf-spine fabrics
* ``spaces``: racks and cabinets, with NetBox DCIM names
* ``geometry``: circle packing for cable cross-sections
* ``draw``: drawings described once and written as SVG, PDF or DXF, and network topologies
* ``schematic``: single line diagrams and schematics, drawn by adding elements one after
  another

The package has no runtime dependencies. ``draw`` writes SVG with the standard library; its PDF
and DXF outputs need the optional extras ``ictdesigntools[pdf]`` (reportlab) and
``ictdesigntools[dxf]`` (ezdxf).

Every error the library raises for a value it rejects is an ``ICTDesignError`` (a
``ValueError``), from ``ictdesigntools.errors``; each module raises its own subclass of it.
"""

from .errors import ICTDesignError

__version__ = "0.4.0"
__all__ = ["ICTDesignError", "__version__"]
