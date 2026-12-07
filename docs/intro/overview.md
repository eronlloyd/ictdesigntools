# Overview

`ictdesigntools` turns the rules of ICT design into code you can test. Instead of looking up
a conduit fill table or adding up an optical loss budget by hand, you describe the design and
the library works it out, checks it against the standard, and draws it.

## What it covers

| Area | Modules | For example |
| --- | --- | --- |
| Pathways | `pathways` | Conduit and tray fill, pulling tension, duct banks, microtrenches |
| Cabling | `cabling`, `parts` | Channels, patch cords and trunks, polarity, splices, connectors |
| Optical links | `optical` | Fiber categories, loss and power budgets, dispersion, OSNR, WDM grids and filters, acceptance testing |
| Spaces | `spaces`, `identifiers` | Rack elevations and checks, TIA-606 identifiers |
| Networks | `network` | Subnets, PON split plans, leaf-spine fabrics, ROADM networks |
| Drawings | `draw`, `geometry` | SVG, PDF and DXF output; network topologies; cable cross-sections |

## Principles

**Metric first.** The library works in millimeters, meters, kilograms and newtons. Imperial
units are a translation layer for input and display. See [units and naming](../topics/units.md).

**Units in names.** Every quantity carries its unit in its name, so `length_km`, `loss_db`
and `power_dbm` can't be mixed up.

**Cited data.** Every row of reference data names the public standard or data sheet it came
from. See [reference data and citations](../topics/data.md).

**No runtime dependencies.** The core library uses only the Python standard library. PDF and
DXF output are optional extras.

**NetBox-aligned.** Racks, ports, cables and their field names follow the NetBox DCIM model,
so a design can move into NetBox.
