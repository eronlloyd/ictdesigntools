---
date: 2026-12-07T17:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: drawing-engine
tags:
  - draw
---

# New feature: the drawing engine, and what it draws today

An ICT design is checked by looking at it: a duct bank in section, a rack elevation, a splice
sheet, a fabric's topology. [`ictdesigntools.draw`](../../reference/draw/index.md) is the one
engine every one of those drawings goes through. This post sets out what it's for, and tours
what it can do now, from network topologies to cables routed between racks.

<!-- more -->

## The goal

The engine came out of [0.3](2026-12-05-0-3-drawing-engine.md) with four aims, and they still
hold:

- **Drawings are data.** A drawing is a list of shapes in real units (millimeters) with named
  styles. Code can test it, measure it and restyle it before a pixel is drawn, so the drawings
  in these docs are checked like any other output.
- **One description, every deliverable.** The same drawing writes SVG for a web page, PDF for
  a submittal and DXF for CAD. SVG needs only the standard library; PDF and DXF are optional
  extras.
- **Drawn like CAD.** Parts drawn once and placed many times become CAD blocks; dimensions,
  hatches and layers carry through to DXF, and [layers](2026-12-08-drawing-layers.md) switch
  on and off in PDF viewers and Inkscape too.
- **Interactive on the web.** Each part can say what it is, so a page can make a rack, a port or
  a cable hoverable and selectable, under a strict Content-Security-Policy.

What has changed since 0.3 is what sits on top: the engine now places, lays out and routes
things by itself, so a module describes *what* to draw and the engine works out *where*.

## What it can do today

| Module | What it does |
| --- | --- |
| [`draw.shapes`](../../reference/draw/shapes.md) | Rectangles, circles, rings, polygons, polylines, arcs, lines with arrowheads, text, dimensions and earth; `Group`, `Component` and `Use`; `Style`, `Hatch` and `Meta` |
| [`draw.drawing`](../../reference/draw/drawing.md) | The `Drawing`: items, styles, layers, bounds and `fit()` |
| [`draw.transform`](../../reference/draw/transform.md) | Affine transforms: translate, rotate, scale |
| [`draw.text`](../../reference/draw/text.md) | Text widths without a browser, to fit, truncate and wrap labels |
| [`draw.layout`](../../reference/draw/layout.md) | Grids, stacks, rack units and outlines around circles |
| [`draw.route`](../../reference/draw/route.md) | Orthogonal routes around obstacles, and nudging parallel runs apart |
| [`draw.graph`](../../reference/draw/graph.md) | Network topologies: layered and tree layouts, styles by attribute, highlighted routes, a legend |
| [`draw.svg`](../../reference/draw/svg.md), [`draw.pdf`](../../reference/draw/pdf.md), [`draw.dxf`](../../reference/draw/dxf.md) | The three outputs; themes and CSS classes for SVG |
| [`draw.assets`](../../reference/draw/assets.md) | The script and stylesheet that make an SVG interactive |

## Network topologies

[`draw.graph`](../../reference/draw/graph.md) draws a graph from anywhere: a networkx graph,
node-link JSON or its own `Graph`. A layered layout puts nodes in rows by an attribute and
orders each row to cut crossings, which suits Clos fabrics. Here is a two-spine, four-leaf
fabric from [`network.clos`](../../reference/network/clos.md), with a server-to-server path
highlighted:

```pycon
>>> from ictdesigntools.draw import to_svg
>>> from ictdesigntools.draw.graph import Route, topology
>>> from ictdesigntools.network.clos import leaf_spine
>>> fabric = leaf_spine(2, 4, uplink_gbps=400, downlinks=48, downlink_gbps=100, servers=2)
>>> fabric.nodes["spine2"]
{'role': 'spine', 'tier': 0}
>>> path = ["leaf1-srv1", "leaf1", "spine2", "leaf4", "leaf4-srv2"]
>>> d = topology(fabric, node_style="role", routes=[Route(path, "East-west")])
>>> d.title
'Topology: 14 nodes, 16 edges'
```

`node_style="role"` colors each node by its `role` attribute and adds a legend. Every node,
edge and route carries a `Meta`, so the interactive SVG can tell a page what was clicked:

```pycon
>>> live = to_svg(d, interactive=True)
>>> [live.count(f'data-kind="{k}"') for k in ("node", "edge", "route")]
[14, 16, 1]
```

![A leaf-spine fabric: two spines over four leaves, two servers under each leaf, with the path from a server under leaf 1 to a server under leaf 4 through spine 2 highlighted in magenta](../images/fabric.svg)

A tree layout spreads a point-to-multipoint network from its root. This GPON split plan from
[`network.pon`](../../reference/network/pon.md) labels each edge with its length, from a
template over the edge's attributes (`"{length_m:g} m"`):

![A GPON split plan: an OLT feeding a 1:2 splitter over 3000 m, two 1:4 splitters 800 m on, and eight ONTs on 120 m drops](../images/gpon.svg)

## Cables routed around equipment

[`draw.route`](../../reference/draw/route.md) finds the shortest path of horizontal and
vertical runs that keeps clear of a set of boxes, with a cost for each bend so routes turn as
little as they can:

```pycon
>>> from ictdesigntools.draw.route import orthogonal
>>> rack = (10, 0, 10, 10)  # x, y, width, height
>>> orthogonal((0, 3), (30, 3), [rack], margin=2)
[(0, 3), (0, -2), (30, -2), (30, 3)]
```

The route goes over the rack, 2 mm clear of it, because that is shorter than going under.
Where several routes share a channel, `nudge` spreads their parallel runs apart so no two lie on
top of one another. [`cabling.crossconnect`](../../reference/cabling/crossconnect.md) uses both
to draw the patch cords between rack elevations, straight from the connections in a `Plant`:

<!-- fmt:off -->
```python
from dataclasses import replace
from pathlib import Path

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.connections import Plant
from ictdesigntools.cabling.crossconnect import cross_connect
from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.spaces.racks import Device, DeviceType, PortTemplate, Rack, rack_type

--8<-- "examples/blog/drawing_engine.py:patching"

Path("cross-connect.svg").write_bytes(svg_file(patching()))
```
<!-- fmt:on -->

![Two 12U racks, A and B, each with a fiber panel and a switch: three patch cords in each rack between switch and panel, and one between the two panels, run in the channels beside the racks and spread apart](../images/cross-connect.svg)

## One drawing, three outputs

The fabric above is one `Drawing`. It writes SVG with the standard library, and PDF and DXF
with the `[pdf]` and `[dxf]` extras:

```pycon
>>> from ictdesigntools.draw import svg_file
>>> from ictdesigntools.draw.dxf import to_dxf
>>> from ictdesigntools.draw.pdf import pdf_file
>>> svg_file(d)[:38]
b'<?xml version="1.0" encoding="UTF-8"?>'
>>> pdf_file(d)[:8]
b'%PDF-1.4'
>>> b"LWPOLYLINE" in to_dxf(d)
True
```

The [0.3 post](2026-12-05-0-3-drawing-engine.md) shows the CAD side in more detail: a part
drawn once becomes a DXF block placed many times, and labels shrink to fit their boxes.

## What it draws across the library

Every drawing in the library is built on the engine. A few from other posts:

| Drawing | Module | Post |
| --- | --- | --- |
| Duct bank and conduit fill | [`pathways`](../../reference/pathways/index.md) | [0.1](2026-12-05-0-1-metric-native-pathways.md) |
| Patch panel, drawn from components | `draw` | [0.3](2026-12-05-0-3-drawing-engine.md) |
| Splice sheets and bedsheets | [`cabling.splices`](../../reference/cabling/splices.md) | [Splice diagrams](2026-12-07-splice-diagrams.md) |
| Patch cords, trunks and breakouts | [`cabling.assemblies`](../../reference/cabling/assemblies.md) | [Cable assemblies](2026-12-07-cable-assemblies.md) |
| Floor plans, rack rows and elevations | [`spaces`](../../reference/spaces/index.md) | [Data hall design](2026-12-07-data-hall-design.md) |

![A splice sheet: two cables' faces in black and white, with the splices between them](../images/splice-sheet.svg)

The data hall is where the engine does the most work at once: a floor plan with clearances,
cabinets placed in rows, routes through the cable trays and elevations of every rack. The
[data hall design](2026-12-07-data-hall-design.md) post walks through it.

## Where the engine goes next

On the [roadmap](../../roadmap.md):

- Sheets for construction documents: scales, title blocks and sheet numbering (#55), with TRACE
  detail sheets and row bedsheets on top (#53, #54).
- Channel drawings with their joins, scaled lengths and coils (#62).
- Rack and interconnect drawings to a construction-document standard (#49, #52).

## Learn more

- [`draw` reference](../../reference/draw/index.md): every shape, layout and output.
- [`draw.graph` reference](../../reference/draw/graph.md) and
  [`draw.route` reference](../../reference/draw/route.md): topologies and routing.
- [0.3: one drawing engine for every tool](2026-12-05-0-3-drawing-engine.md): components, DXF
  blocks, fitted labels and interactive SVG.
- [Data hall design](2026-12-07-data-hall-design.md): the engine drawing a whole data hall.
- [Layers in every drawing](2026-12-08-drawing-layers.md): one layer model for PDF, Inkscape
  and CAD.
- [Lay out a data hall](../../howto/floor-plan.md) and
  [coordinate a data hall in height](../../howto/hall-views.md): the how-to guides that use it.
