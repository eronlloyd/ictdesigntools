"""Calculations and reference data for ICT design.

Subpackages:

* ``pathways``: conduit fill, cable tray fill and load, pulling tension, duct banks, microtrenches
* ``cabling``: cable lists and presets, fibre and twisted-pair cable types
* ``transmission``: optical loss and power budgets
* ``network``: IPv4 and IPv6 subnets
* ``geometry``: circle packing for cable cross-sections
* ``draw``: drawings described once and written as SVG, PDF or DXF
* ``locations``, ``projects``: sites and project planning (early work)

The package has no runtime dependencies. ``draw`` writes SVG with the standard library; its PDF
and DXF outputs need the optional extras ``ictdesigntools[pdf]`` (reportlab) and
``ictdesigntools[dxf]`` (ezdxf).
"""

__version__ = "0.3.0"
