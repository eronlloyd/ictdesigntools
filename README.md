# ictdesigntools

Calculations and reference data for ICT design: pathways, cabling, optical links and networks.
It is the engine behind the ICT Design Tools website, and it is meant to be used directly in scripts, notebooks and computational design
tools.

Now published on PyPI. Documentation, with a tutorial and the full API reference, is at
[docs.ictdesign.tools](https://docs.ictdesign.tools).

## Install

`pip install ictdesigntools`

Python 3.14 or later. No runtime dependencies. Drawings can also be written as PDF, DXF or PNG with
the optional extras: `pip install ictdesigntools[pdf,dxf,png]` (reportlab, ezdxf and Pillow). The `plot`
extra (matplotlib) plots OTDR traces in a notebook.

## Use

```python
from ictdesigntools.cabling.cables import CableLine
from ictdesigntools.pathways import conduit

cables = [CableLine.of("cat6a", 12), CableLine.custom(7.1, 3)]  # outside diameter in mm
result = conduit.calculate("emt", 53, cables)  # metric designator 53 is trade size 2
print(f"{result.fill_pct:.1f}% of {result.limit_pct:.0f}% allowed")
```

The library is metric-native: values are in mm, mm², m, kg/m and N, and every name carries
its unit (`od_mm`, `weight_kg_per_m`). Conduit sizes are metric designators. Imperial values
are a translation layer: `ictdesigntools.units` has the exact conversion factors, and tables
published in imperial units are converted when they load, with the published figures kept in
the source.

| Module | What it does | Sources |
| --- | --- | --- |
| `pathways.conduit` | Conduit fill | NEC Chapter 9, Tables 1 and 4 |
| `pathways.pull` | Cable pulling tension along a run | Capstan equation, IEEE 1185 practice |
| `pathways.tray` | Cable tray fill and load | NEC 392.22(A), TIA-569 / BICSI practice |
| `pathways.ductbank` | Concrete-encased duct bank layout | ASTM F512, NEMA TC 2, TC 6/8 |
| `pathways.microtrench` | Microduct and FuturePath layout in a microtrench | Dura-Line data sheets |
| `cabling.polarity` | Array polarity methods A, B, C, U1 and U2; adapter keying, pin gender and APC mating checks | ANSI/TIA-568.3-E |
| `spaces.racks` | Racks and cabinets: placement, space, weight, power and airflow checks, front and rear elevations with ports; NetBox DCIM field names | EIA/ECA-310 |
| `spaces.rack_views` | A rack or cabinet in plan, side, front and rear views on one third-angle sheet, with door swings and clearance zones | |
| `spaces.clearances` | Clearances around racks and electrical working space, as zones to draw and check | ANSI/TIA-569-E, NFPA 70 (NEC) 110.26 |
| `spaces.floor` | Floor plans: floors with keepouts, load ratings and tile and column grids, functional spaces and their cabling hierarchy, rows of racks with NetBox groups and roles, perforated tiles, layout checks, capacity studies and plan drawings | ANSI/TIA-942, ANSI/TIA-606 |
| `spaces.hall` | The data hall in height: coordination zones linked to their spaces, aisle containment, pathway tiers, overhead obstructions, height checks, row elevations and sections | NFPA 13 |
| `spaces.routes` | Cable routes through a layout's pathways: drop-outs, shortest routes and their lengths | |
| `spaces.netbox` | A layout as NetBox locations, rack groups, roles, types, racks and devices, and back | |
| `identifiers` | Names for spaces, racks, panels, ports, cables and cords, parsed and formatted | ANSI/TIA-606-B |
| `cabling.cables` | Cable types, cable lines, weights and tension limits | Manufacturer typicals |
| `cabling.assemblies` | Patch cords, trunks and breakouts with NetBox cable profiles, TIA-568 polarity lane maps, spec sheets, BOMs and drawings | NetBox cable profiles, TIA-568.3-D |
| `cabling.connections` | Cables between ports with NetBox terminations, cabling checks, lane-by-lane traces through port mappings, duplex polarity | NetBox cable model, TIA-568.3-D |
| `cabling.channels` | Whole channels through assemblies, adapters, cassettes, splitters and splices: checks, loss budgets, and drawings with scaled and coiled lengths | ANSI/TIA-568.3 |
| `cabling.catalog` | Part numbers that encode an assembly, SKU lists in TOML or CSV, spec sheets, channel kits, and whole catalogs as SVG, HTML and PDF | IEC 61753-1, TIA-568.3, TIA-598 |
| `cabling.crossconnect` | Cross-connect drawings: rack rows with cables routed orthogonally between ports | |
| `cabling.connectors` | Connector footprints, port layouts and patch panel faces as drawing components; NetBox port types | Manufacturer cutouts |
| `cabling.splices` | Fiber color code, splice plans with splitters, schedules, splice diagram sheets and bedsheets | TIA-598, Splice.me splice diagram proposal |
| `optical.budget` | Optical loss and power budgets | ITU-T G.957, G.959.1, G.984.2, G.Sup39 |
| `optical.media` | Fiber categories and their limits: attenuation by wavelength, dispersion, PMD, macrobending | ITU-T G.651.1 to G.657, ISO/IEC 11801 OM1 to OM5 |
| `optical.components` | Connector attenuation and return loss grades, splitter limits | IEC 61753-1, ITU-T G.671 |
| `optical.dispersion` | Chromatic dispersion and PMD along a link, against a receiver's tolerances | ITU-T G.65x |
| `optical.interfaces` | Transceiver interfaces and whether one works over a planned link | ITU-T G.959.1, OIF 400ZR |
| `optical.osnr` | OSNR along a chain of amplified spans | ITU-T G.Sup39 |
| `optical.grid` | DWDM fixed and flexible grids, CWDM grid, spectral bands, channel plan checks | ITU-T G.694.1, G.694.2, G.Sup39 |
| `optical.filters` | WDM filters (mux/demux, OADM, WSS): cascaded loss and passband narrowing, crosstalk | ITU-T G.671 |
| `optical.testing` | Acceptance testing from the design: Tier 1 limits, OTDR events, end-face inspection | IEC 61300-3-35, TIA-568.3 |
| `units` | Exact metric and imperial conversions | |
| `network.subnet` | IPv4 and IPv6 subnets | Python `ipaddress` |
| `network.pon` | GPON split plans and the loss to every ONT | ITU-T G.984.2 classes, G.Sup39 |
| `network.clos` | Leaf-spine fabrics: oversubscription and ECMP paths | |
| `network.roadm` | ROADM networks: routes, filter chains, OSNR, latency, span diagrams with power-level charts | ITU-T G.672 |
| `geometry.packing` | Circle packing for cable cross-sections | |
| `parts.plugs` | Detailed connector plugs (side and mating face) with fiber positions, pins and TIA-568 colors | IEC 61754 ferrules, MT ferrule pitch, FCC 68.500 (RJ45), SCTE 02 (F) |
| `draw` | Drawings described once and written as SVG, PDF (extra) or DXF (extra) | EIA/ECA-310 rack units |
| `draw.graph` | Network topologies from networkx or node-link JSON: layered and tree layouts, attribute styles, routes | |
| `draw.route` | Orthogonal connector routing around boxes, with nudging so parallel runs do not overlap | |

### Drawings

`draw` describes a drawing once, in millimeters with y down as in SVG, and writes it out as SVG
(standard library only), PDF or DXF. Groups move, turn or scale shapes together; a component is
drawn once and placed many times (SVG `<use>`, DXF blocks); named styles and themes keep
colors and line weights in one place; `Meta` marks parts with an id, a kind and data, which the
SVG carries as `data-` attributes for interactive pages.

![A single-mode channel between two switches, drawn by the draw module: LC duplex patch cords,
two patch panels and a 1.2 km permanent link shown as a coil, in TIA-598 jacket colors, with
the loss budget beneath](https://docs.ictdesign.tools/intro/images/channel.svg)

*The channel from the [tutorial](https://docs.ictdesign.tools/intro/tutorial01/), drawn by
`cabling.channels` with the `draw` module.*

```python
from ictdesigntools.draw import Component, Drawing, Meta, Rect, Circle, Use, to_svg, translate
from ictdesigntools.draw.dxf import to_dxf  # needs ictdesigntools[dxf]

jack = Component("jack", (Rect(0, 0, 10, 8, stroke="#000", rx=1.5), Circle(5, 4, 2, fill="#333")))
panel = (
    Drawing(title="6-port panel")
    .add(
        Rect(0, 0, 80, 18, stroke="#000"),
        *[
            Use(jack, translate(4 + 12.5 * i, 5), meta=Meta.of(id=f"P{i + 1}", kind="port"))
            for i in range(6)
        ],
    )
    .fit(2)
)
svg = to_svg(panel)  # <use href="#c-jack" … data-id="P1" data-kind="port"/>
dxf = to_dxf(panel)  # a "jack" block inserted six times
```

The notebooks in `notebooks/` derive the formulas with SymPy and are the start of the reference
material for each tool.

### Command line

`ictutils` runs the library from a shell, a pipeline or CI, with `--json` output and exit codes
that fail a job when a check fails:

```console
$ ictutils channel link.toml --preset 10gbase-lr
$ ictutils catalog skus.toml -o catalog/ --page A4
$ ictutils budget --preset 10gbase-lr --loss 2.71 --json
$ ictutils grid dwdm --spacing 50
```

See the [command-line reference](https://docs.ictdesign.tools/reference/commands/).

## Develop

```sh
uv sync
uv run pytest
uv run ruff check src tests
uv build && uv run twine check dist/*   # builds only; nothing is uploaded
```

## License

Apache License 2.0; see [LICENSE](LICENSE) and [NOTICE](NOTICE). Versions 0.3.1 and earlier were
released under the MIT License.
