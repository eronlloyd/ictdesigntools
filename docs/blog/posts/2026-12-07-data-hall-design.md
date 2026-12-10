---
date: 2026-12-07T18:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: data-hall-design
tags:
  - spaces
  - draw
---

# New feature: data hall design, from an empty floor to sections

A data hall is designed in plan and checked in height. Where do the cabinets go, how many fit,
which ones block a column's clearance or a PDU's working space, and will the cable trays clear
the sprinklers? [`ictdesigntools.spaces`](../../reference/spaces/index.md) answers those
questions in code, then draws the answers: capacity studies, floor plans, cable routes, cabinet
views, row elevations and sections. It's the biggest showcase of the [drawing
engine](2026-12-07-drawing-engine.md) so far.

<!-- more -->

## What it's for

A data hall layout is usually drawn by hand in CAD, then checked by eye against TIA-942,
TIA-569, the NEC and the floor's ratings. That makes every change expensive: move a row, and
every clearance, route and section must be checked and drawn again. `spaces` keeps the design
as a model instead, so the checks run on each change and every drawing comes from the same
model:

| Module | What it does |
| --- | --- |
| [`spaces.floor`](../../reference/spaces/floor.md) | The floor, its grids, keepouts and spaces; capacity studies; rows of racks; checks; the floor plan |
| [`spaces.clearances`](../../reference/spaces/clearances.md) | TIA-569 rack clearances, cold aisles and NEC 110.26 working space, from [`clearances.toml`](../../reference/data/clearances.md) |
| [`spaces.routes`](../../reference/spaces/routes.md) | Pathways as a network: cable routes between racks and their lengths |
| [`spaces.hall`](../../reference/spaces/hall.md) | Heights: tiers, obstructions, containment, coordination zones; row elevations and sections |
| [`spaces.rack_views`](../../reference/spaces/rack_views.md) | One cabinet in plan, side, front and rear, with its clearances |
| [`spaces.netbox`](../../reference/spaces/netbox.md) | The layout as NetBox objects, and back |

## Start with the floor

A `Floor` has an outline in millimeters, keepouts where nothing may stand, a structure with its
load rating, and grids. The first grid is the 600 mm tile grid, lettered and numbered so a
rack's location reads as TIA-606 gives it:

```pycon
>>> from ictdesigntools.spaces.floor import Floor, Grid, Keepout, Structure, rect
>>> floor = Floor(
...     "Data hall 1",
...     rect(0, 0, 19200, 13200),
...     keepouts=[Keepout("Column B-2", rect(6900, 6300, 600, 600), "column")],
...     structure=Structure(12.0, raised_floor_mm=600, tile_mm=600),
...     grids=(Grid(), Grid("Columns", pitch=7200, pitch_y=6600, kind="columns")),
... )
>>> floor.area_m2
253.44
```

## How many cabinets fit

Before placing a single cabinet, `pack` fills a space with rows in hot and cold aisle pairs,
each row's front on a tile edge and clear of the keepouts:

```pycon
>>> from ictdesigntools.spaces.clearances import clearance
>>> from ictdesigntools.spaces.floor import Layout, Space, floor_plan, pack
>>> from ictdesigntools.spaces.racks import Rack, rack_type
>>> eda = Space("eda", "Equipment distribution area", rect(4800, 0, 13500, 13200))
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> cold = clearance("generic-cold-aisle")
>>> rows = pack(Layout(floor, [eda]), cabinet, cold, space=eda)
>>> len(rows), sum(r.count for r in rows)
(6, 108)
>>> study = floor_plan(Layout(floor, [eda]), candidates=rows)
```

`floor_plan` returns a `Drawing`, so the study is ready for a web page, a PDF or CAD. The
example script adds cooling units and a PDU with its working space:

![A capacity study: rows of possible cabinet positions in the EDA](../../howto/images/capacity.svg)

## Place rows, and check them

`Layout.row` places cabinets side by side as one rack group. `check` then reports anything
wrong: a rack on a keepout or overlapping another, a blocked clearance, a front off the tile
lines, a floor or tile overloaded, a space cabled from the wrong kind of space under the
TIA-942 hierarchy, and more. An empty list means the layout passes:

```pycon
>>> from ictdesigntools.spaces.floor import RackGroup, RackRole
>>> layout = Layout(floor, [eda])
>>> row_a = layout.row(
...     [Rack(rack_type("generic-cabinet-42u-600x1070")) for _ in range(20)],
...     (5400, 2530),
...     "south",
...     RackGroup("row-a", "Row A"),
...     role=RackRole("server", "Server", "#6250d6"),
...     clearance=cold,
... )
>>> layout.location(row_a[0]), layout.check()
('AJ06', [])
```

The full hall in the example has an entrance room, an MDA, four rows in two cold aisles,
overhead ladder racks and an underfloor power run. The check flags the cabinets whose rear
clearance runs into a column or into the PDU's working space, and the plan outlines them in
red:

![A data hall floor plan with spaces, rows, aisles, pathways and clearances](../../howto/images/data-hall.svg)

## Cable routes through the pathways

[`spaces.routes`](../../reference/spaces/routes.md) treats the telecom pathways as a network,
and finds the route between two racks with its horizontal and vertical lengths, for a first
estimate of cable lengths:

```pycon
>>> from ictdesigntools.spaces.floor import Pathway
>>> from ictdesigntools.spaces.routes import route
>>> room = Layout(Floor("Room", rect(0, 0, 12000, 9600), grids=(Grid(),)))
>>> a = room.place(cabinet, 1200, 1330)
>>> b = room.place(cabinet, 6000, 1330)
>>> room.pathways.append(Pathway("Tray", ((600, 1865), (9000, 1865)), 300, 2700))
>>> r = route(room, a, b, slack_m=3)
>>> r.horizontal_m, r.vertical_m, r.length_m
(4.8, 1.4, 12.2)
```

`floor_plan(routes=..., drops=True)` draws them, each with its length:

![Cable routes from the end of each row to MDA-01 through the ladders and the spine tray](../../howto/images/routes.svg)

## One cabinet, every view

`rack_views` draws a cabinet in plan, left side, front, right side and rear on one sheet, in
third-angle projection, with its clearance zones tinted and dimensioned and its doors swinging
into them:

```pycon
>>> from ictdesigntools.spaces.rack_views import rack_views
>>> sheet = rack_views(cabinet, clearance("tia-569-rack-access"))
>>> [g.title for g in sheet.items if hasattr(g, "transform")]
['PLAN', 'LEFT SIDE', 'FRONT', 'RIGHT SIDE', 'REAR']
```

![Plan, side, front and rear views of a network cabinet with its clearances](../../howto/images/cabinet-views.svg)

## In height: elevations and sections

[`spaces.hall`](../../reference/spaces/hall.md) adds the third dimension: cable trays in tiers,
lights and sprinklers, aisle containment, and coordination zones that keep a volume of the
room for one trade. The checks then cover heights too: a tray too close to a sprinkler head,
a busway inside the ICT zone, containment lower than the racks.

The plan marks section lines and elevations with bubbles, as construction documents do:

![The hall in plan with its ICT pathway zones, containment and section lines A and B](../../howto/images/hall-plan.svg)

`section(layout, line)` draws what a line cuts: racks in side view or face on, the aisles with
their widths, the perforated tiles, and the pathways in section with their tiers:

![Section A–A across four rows, two cold aisles and a hot aisle](../../howto/images/section-a.svg)

`row_elevation` draws a row from the front or rear, with each rack's devices and identifier,
the cable drops from the trays over it, and level markers:

![The front elevation of row B with its tiers, drops, zone, containment and levels](../../howto/images/row-b-front.svg)

## Into NetBox

The layout goes to NetBox as it is. `to_netbox` shapes it as NetBox objects, and each rack
keeps its place on the plan in custom fields, so `from_netbox` can build the layout again:

```pycon
>>> from ictdesigntools.spaces.netbox import to_netbox
>>> nb = to_netbox(layout, "dc1")
>>> sorted(nb)
['devices', 'locations', 'rack_groups', 'rack_roles', 'rack_types', 'racks']
>>> nb["racks"][0]["custom_fields"]["grid_location"], len(nb["racks"])
('AJ06', 20)
```

## How the drawing engine helps

Every image in this post is a `Drawing` from the [drawing engine](2026-12-07-drawing-engine.md):

- **Real units.** Plans and sections are drawn in millimeters, so a DXF opens in CAD at full
  scale: `draw.dxf.to_dxf(floor_plan(layout))`.
- **Styles in one place.** Roles, statuses and problems each have a named style, so
  `floor_plan(color_by="status")` recolors the racks without redrawing them.
- **Dimensions.** `floor_plan(dimensions=True)` sets out each row from the walls with the
  engine's dimensions, which become native dimensions in DXF.
- **Text that fits.** Rack names and identifiers shrink or shorten to fit a 600 mm cabinet in
  plan, measured by `draw.text` without a browser.

## What's next

On the [roadmap](../../roadmap.md): rack and interconnect drawings to a construction-document
standard (#49, #52), TRACE detail sheets and row bedsheets (#53, #54), and sheets with scales,
title blocks and numbering (#55). Cross-connects between racks are already drawn: the
[drawing engine post](2026-12-07-drawing-engine.md) shows one.

## Learn more

- [Lay out a data hall](../../howto/floor-plan.md): the floor, capacity, rows, checks,
  routes, NetBox and cabinet views, step by step.
- [Coordinate a data hall in height](../../howto/hall-views.md): tiers, obstructions,
  containment, zones, elevations and sections.
- [`spaces` reference](../../reference/spaces/index.md): every module, class and check.
- [`clearances.toml`](../../reference/data/clearances.md): the clearances and their sources.
- [The drawing engine](2026-12-07-drawing-engine.md): what draws all of this.
