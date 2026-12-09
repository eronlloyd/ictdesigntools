"""Single line diagrams and schematics, drawn in code by adding elements one after another.

The API follows `schemdraw <https://schemdraw.readthedocs.io/>`_, which draws electronic
circuits this way: open a ``Schematic``, add elements, and each is placed where the last one
ended, in the direction it is given. Chaining methods say where an element goes
(``right``, ``left``, ``up``, ``down``, ``theta``, ``at``, ``to``, ``tox``, ``toy``,
``length``, ``anchor``, ``drop``, ``hold``) and ``label`` names it; ``push`` and ``pop``
branch from a point and come back. Once placed, an element's anchors (``box.south``,
``line.end``) are points for the next element's ``at``.

Schematics are built on the drawing engine, ``draw``: the result is a ``Drawing`` with its
elements on the standard layers (boxes on *equipment*, lines and junctions on *cabling*, each
element's labels on its layer's *labels* sublayer), written as SVG, PDF or DXF with no
dependency beyond the engine's own extras.

Elements:

* ``Line``, ``Arrow`` and ``Gap``: two-terminal elements that run from ``start`` to ``end``.
* ``Box``: a block with text, sized to fit it, with anchors on its sides and corners.
* ``Dot``: a junction, or an open terminal.
* ``Label``: text on its own.
* ``Element`` and ``Element2Term``: the bases for elements of your own.

Telecom symbols, in ``schematic.telecom``: ``Room``, ``Cabinet``, ``PatchPanel``, ``Switch``,
``Carrier``, ``SpliceClosure``, ``Outlet``, ``Demarc``, and ``Link``, a cable drawn by its
media, which take their TIA-606 identifiers as ``ident``; and the TIA-607 bonding busbars and
conductors, ``Busbar`` and ``Bond``, with ``BuildingSteel`` and ``BondingGrid``.

A legend and general notes, in ``schematic.legend``: ``Schematic.legend()`` lists every symbol
used, drawn small beside what it means, and ``Schematic.notes()`` adds numbered notes.

Power symbols, in ``schematic.power`` (after IEEE 315): ``Breaker``, ``Fuse``,
``Disconnect``, ``Transformer``, ``Battery``, ``Feeder``, ``Utility``, ``Generator``,
``TransferSwitch``, ``UPS``, ``Panelboard``, ``RackPDU`` and ``Ground``. Each takes its ratings
as keywords, drawn as a label, and ``device``, its IEEE C37.2 device number.

>>> from ictdesigntools.schematic import Arrow, Box, Schematic
>>> with Schematic(title="Uplink") as d:
...     d += (sw := Box("SW-2-01"))
...     d += Arrow().right().length(30).label("2 × 100G")
...     d += Box("Core-1")
>>> sw.east, d.here
((14.0, 0.0), (56.0, 0.0))
>>> d.to_svg().count('inkscape:groupmode="layer"')
4
"""

from .elements import (
    DIRECTIONS,
    LOCS,
    Arrow,
    Box,
    Context,
    Dot,
    Element,
    Element2Term,
    Gap,
    Label,
    Line,
    Placed,
    Point,
    SchematicError,
)
from .power import (
    UPS,
    Battery,
    Breaker,
    Disconnect,
    Feeder,
    Fuse,
    Generator,
    Ground,
    Panelboard,
    RackPDU,
    TransferSwitch,
    Transformer,
    Utility,
)
from .schematic import LINE_WIDTHS_MM, NCS_LAYERS, STYLES, SYMBOL_LOOKS, Schematic, ncs_layer
from .telecom import (
    MEDIA,
    Bond,
    BondingGrid,
    BuildingSteel,
    Busbar,
    Cabinet,
    Carrier,
    Demarc,
    Link,
    Outlet,
    PatchPanel,
    Room,
    SpliceClosure,
    Switch,
)

__all__ = [
    # the schematic
    "Schematic", "STYLES", "SchematicError", "LINE_WIDTHS_MM", "NCS_LAYERS", "ncs_layer",
    "SYMBOL_LOOKS",
    # elements
    "Line", "Arrow", "Gap", "Box", "Dot", "Label",
    # telecom symbols
    "Room", "Cabinet", "PatchPanel", "Switch", "Carrier", "SpliceClosure", "Outlet", "Link",
    "Demarc", "Busbar", "Bond", "BuildingSteel", "BondingGrid", "MEDIA",
    # power symbols
    "Breaker", "Fuse", "Disconnect", "Transformer", "Battery", "Feeder", "Utility", "Generator",
    "TransferSwitch", "UPS", "Panelboard", "RackPDU", "Ground",
    # for elements of your own
    "Element", "Element2Term", "Context", "Placed", "Point", "DIRECTIONS", "LOCS",
]  # fmt: skip
