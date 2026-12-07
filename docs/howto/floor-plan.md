# Lay out a data hall

This recipe lays out a computer room with [`spaces.floor`](../reference/spaces/floor.md). It
starts with the floor, before any cabinet is placed. You set the floor's outline, keepouts, load
rating and grids, mark the functional spaces, and find how many cabinets fit. Then it places
rows of cabinets in hot and cold aisles, checks the layout and draws the plan. Last, it draws
one cabinet in plan, side, front and rear views with its clearances. The whole script is
[`examples/floor/data_hall.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/floor/data_hall.py).
For an overview first, read the [data hall design](../blog/posts/2026-12-07-data-hall-design.md)
post.

## The floor first

A `Floor` has an outline in millimetres, with x to the east and y to the south (north is up
the page). It also has keepouts, where nothing may stand, a `Structure` with its load rating,
and grids. The first `Grid` is the 600 mm tile grid. It is lettered and numbered so that a
rack's location reads as TIA-606 gives it: the tile under the rack's front right corner.

```pycon
>>> from ictdesigntools.spaces.floor import Floor, Grid, Keepout, Structure, rect
>>> floor = Floor(
...     "Data hall 1",
...     rect(0, 0, 19200, 13200),
...     keepouts=[Keepout("Column B-2", rect(6900, 6300, 600, 600), "column")],
...     structure=Structure(12.0, raised_floor_mm=600, tile_mm=600),
...     grids=(Grid(), Grid("Columns", pitch=7200, pitch_y=6600, kind="columns")),
... )
>>> floor.area_m2, floor.net_area_m2
(253.44, 253.08)
>>> floor.grids[0].location(650, 1250), floor.grids[1].location(8000, 7000)
('AB03', 'B-2')
```

Electrical gear needs its NEC 110.26 working space kept clear. `working_space` gives it for a
voltage to ground and a condition, so you can add it to the floor as a keepout:

```pycon
>>> from ictdesigntools.spaces.clearances import clearance, working_space
>>> ws = working_space(277, condition=2)
>>> ws.front_mm, ws.width_mm
(1000.0, 762.0)
```

## Spaces, and how many cabinets fit

A `Space` marks a functional area with the names TIA-942 and TIA-569 use, such as an MDA,
HDA, ZDA, EDA, entrance room, telecommunications room or work area. `pack` fills a space with
rows of a cabinet in hot and cold aisle pairs. Each row's front sits on a tile edge, and the
rows avoid keepouts:

```pycon
>>> from ictdesigntools.spaces.floor import Layout, Space, pack
>>> from ictdesigntools.spaces.racks import Rack, rack_type
>>> eda = Space("eda", "Equipment distribution area", rect(4800, 0, 13500, 13200))
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> rows = pack(Layout(floor, [eda]), cabinet, clearance("generic-cold-aisle"), space=eda)
>>> [r.facing for r in rows[:2]], sum(r.count for r in rows)
(['south', 'north'], 108)
```

`floor_plan(layout, candidates=rows)` draws the study. This one is from the example script,
which adds the CRAH units and a PDU with its working space:

![A capacity study: rows of possible cabinet positions in the EDA](images/capacity.svg)

## Place rows and check them

`Layout.row` places cabinets side by side as one `RackGroup`, facing one way. Each rack carries
the fields NetBox organises racks with: role, status, tenant, tags and facility ID. It can also
carry a clearance. `check` reports:

- a rack off the floor, on a keepout, or overlapping another rack;
- a clearance blocked by a rack or keepout, or running off the floor;
- a front not on a tile edge, or a row whose fronts are out of line;
- a rack outside its space, or one that straddles a tile seam;
- a rack heavier than the floor's rating over its footprint, or than a tile's concentrated or
  rolling load on each caster;
- a rack with no pathway over or under it;
- spaces that overlap without one nested in the other, or are smaller than `min_area_m2`;
- a space cabled from the wrong kind of space, or from none (the TIA-942 hierarchy);
- a perforated tile outside a cold aisle;
- a telecom pathway closer to a power pathway than `power_separation_mm`;
- rows across an aisle that do not start and end together.

`Problem.warning` marks advice, such as a tile seam, rather than a mistake.

```pycon
>>> from ictdesigntools.spaces.floor import RackGroup, RackRole
>>> layout = Layout(floor, [eda])
>>> cold = clearance("generic-cold-aisle")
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

The example's full layout has an entrance room, an MDA row facing east, four rows in two cold
aisles, overhead ladder racks and an underfloor power run. The check flags the cabinets whose
rear clearance runs into a column or into the PDU's working space, and they are outlined in
red:

![A data hall floor plan with spaces, rows, aisles, pathways and clearances](images/data-hall.svg)

`floor_plan(layout, color_by="status")` colours racks by status instead of role, and
`show=layout.select(group="row-a")` draws only some of them. `labels="identifier"` names each
rack by its TIA-606 identifier, the floor's `code` and the grid location, such as `1DC.AJ06`.

The example also lays the same hall out with one mistake for each check: a ZDA cabled from the
entrance room, a perforated tile in a hot aisle, a busway 90 mm from a cable ladder, a battery
cabinet over the floor's ratings and a cabinet moved off the tile lines.

![The data hall with a mistake for each check, the racks concerned outlined in red](images/checks.svg)

## Spaces and the cabling hierarchy

A space's `served_by` names the space its cabling comes from, as TIA-942 arranges them: an EDA
from an HDA, a ZDA or the MDA; an HDA from the MDA or an IDA; the MDA from the entrance room.
`SERVED_BY` lists them. A space inside another, such as a ZDA in the EDA, gives it as `parent`.
`floor_plan(hierarchy=True)` draws an arrow from each space to the ones it serves:

```pycon
>>> er = Space("entrance-room", "Entrance room", rect(0, 0, 4800, 3000))
>>> mda = Space("mda", "Main distribution area", rect(0, 3000, 4800, 7200), served_by=er)
>>> zda = Space("zda", "Zone 1", rect(9000, 600, 1200, 1200), parent=eda, served_by=er)
>>> [p.message for p in Layout(floor, [er, mda, eda, zda]).check()]  # doctest: +NORMALIZE_WHITESPACE
['Equipment distribution area (EDA) has no space it is cabled from.',
 'Zone 1 (ZDA) is cabled from Entrance room (ER), but ZDAs are cabled from HDA or MDA or IDA.']
```

![The spaces of the data hall, with arrows from the entrance room to the MDA and the MDA to the EDA](images/spaces.svg)

## Floor tiles, loads and airflow

`Structure` takes the slab's distributed rating and the access floor tiles' concentrated and
rolling loads, from their data sheets. `check` spreads each rack's weight (its rack type's and
its devices') over its casters and compares it with both tile ratings. `Layout.perforate()`
places perforated tiles in every cold aisle, in front of each rack, and `check` warns about any
that end up elsewhere.

## Pathways and cable routes

A `Pathway` is `overhead` or `underfloor`, and its `service` is `telecom` or `power`. Set
`layout.power_separation_mm` to the separation your design keeps between them, and `check`
measures the gap in plan and in height. TIA-569 asks for separation but leaves the distance to
the design and the electrical code, so the library has no default.

[`spaces.routes`](../reference/spaces/routes.md) treats the telecom pathways as a network.
`drops(layout)` finds where each rack meets a pathway. `route(layout, a, b)` finds the shortest
route between two racks with its horizontal and vertical lengths, and `lengths(layout, to)`
gives the route from every rack to one, such as the MDA's, for a first estimate of cable
lengths:

```pycon
>>> from ictdesigntools.spaces.floor import Pathway
>>> from ictdesigntools.spaces.routes import route
>>> lay = Layout(Floor("Room", rect(0, 0, 12000, 9600), grids=(Grid(),)))
>>> a = lay.place(cabinet, 1200, 1330)
>>> b = lay.place(cabinet, 6000, 1330)
>>> lay.pathways.append(Pathway("Tray", ((600, 1865), (9000, 1865)), 300, 2700))
>>> r = route(lay, a, b, slack_m=3)
>>> r.horizontal_m, r.vertical_m, r.length_m
(4.8, 1.4, 12.2)
```

`floor_plan(routes=..., drops=True)` draws them, each with its length:

![Cable routes from the end of each row to MDA-01 through the ladders and the spine tray](images/routes.svg)

## Setting out

`floor_plan(dimensions=True)` dimensions each row from the west and north walls, for setting it
out on site:

![The data hall with each row dimensioned from the walls](images/dimensions.svg)

## Rows facing east and west

`capacity(facing="east")` finds rows that run north to south, and `pack(axis="y")` packs them
in hot and cold aisle pairs. Compare the two to choose the orientation of a hall:

![A capacity study with the rows running north to south](images/capacity-east-west.svg)

## To NetBox, and to CAD

`spaces.netbox.to_netbox(layout, site)` gives the layout as NetBox objects, ready for JSON:
locations for the floor and its spaces, rack roles, rack groups, rack types, racks and their
devices. Each rack keeps its place on the plan in custom fields (`plan_x_mm`, `plan_y_mm`,
`facing` and `grid_location`), and each location its outline and the space it is cabled from.
`from_netbox(data, floor)` builds the layout again. The module only shapes data, so send it
with pynetbox or the REST API.

`draw.dxf.to_dxf(floor_plan(layout))` writes the plan as DXF, with the `dxf` extra.

## One cabinet, every view

`rack_views` draws a cabinet's plan, left side, front, right side and rear on one sheet in
third-angle projection. The clearance zones are tinted and dimensioned, and the doors are drawn
swinging into them. `rack_plan`, `rack_side` and `rack_face` draw each view on its own.

```pycon
>>> from ictdesigntools.spaces.rack_views import rack_views
>>> sheet = rack_views(cabinet, clearance("tia-569-rack-access"))
>>> [g.title for g in sheet.items if hasattr(g, "transform")]
['PLAN', 'LEFT SIDE', 'FRONT', 'RIGHT SIDE', 'REAR']
```

![Plan, side, front and rear views of a network cabinet with its clearances](images/cabinet-views.svg)

The clearances come from `data/clearances.toml`. That file has the TIA-569 front and rear
clearances, a generic cold-aisle layout, and NEC 110.26 working space by voltage and condition,
each with its source. Use `Clearance(...)` for your own values, and `union` to meet two at once.
