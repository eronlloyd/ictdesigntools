# Lay out a data hall

This recipe lays out a computer room with `spaces.floor`. It starts with the floor, before any
cabinet is placed. You set the floor's outline, keepouts, load rating and grids, mark the
functional spaces, and find how many cabinets fit. Then it places rows of cabinets in hot and
cold aisles, checks the layout and draws the plan. Last, it draws one cabinet in plan, side,
front and rear views with its clearances. The whole script is
[`examples/floor/data_hall.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/floor/data_hall.py).

## The floor first

A `Floor` has an outline in millimetres, with x to the east and y to the south (north is up
the page). It also has keepouts, where nothing may stand, a `Structure` with its load rating,
and grids. The first `Grid` is the 600 mm tile grid. It is lettered and numbered so that a
rack's location reads as TIA-606 gives it: the tile under the rack's front right corner.

```pycon
>>> from ictdesigntools.spaces.floor import Floor, Grid, Keepout, Structure, rect
>>> floor = Floor("Data hall 1", rect(0, 0, 19200, 13200),
...               keepouts=[Keepout("Column B-2", rect(6900, 6300, 600, 600), "column")],
...               structure=Structure(12.0, raised_floor_mm=600, tile_mm=600),
...               grids=(Grid(), Grid("Columns", pitch=7200, pitch_y=6600, kind="columns")))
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
- a rack outside its space;
- a rack heavier than the floor's rating over its footprint;
- a rack with no pathway over or under it.

```pycon
>>> from ictdesigntools.spaces.floor import RackGroup, RackRole
>>> layout = Layout(floor, [eda])
>>> cold = clearance("generic-cold-aisle")
>>> row_a = layout.row([Rack(rack_type("generic-cabinet-42u-600x1070")) for _ in range(20)],
...                    (5400, 2530), "south", RackGroup("row-a", "Row A"),
...                    role=RackRole("server", "Server", "#6250d6"), clearance=cold)
>>> layout.location(row_a[0]), layout.check()
('AJ06', [])
```

The example's full layout has an entrance room, an MDA row facing east, four rows in two cold
aisles, overhead ladder racks and an underfloor power run. The check flags the cabinets whose
rear clearance runs into a column or into the PDU's working space, and they are outlined in
red:

![A data hall floor plan with spaces, rows, aisles, pathways and clearances](images/data-hall.svg)

`floor_plan(layout, color_by="status")` colours racks by status instead of role, and
`show=layout.select(group="row-a")` draws only some of them.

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
