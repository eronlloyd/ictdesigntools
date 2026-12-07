# Coordinate a data hall in height

A floor plan shows where things stand. This recipe shows how high they are and whether they
fit. It takes the data hall from [Lay out a data hall](floor-plan.md) and adds:

- overhead pathways in tiers;
- lights and sprinkler heads;
- cold aisle containment;
- coordination zones kept for ICT pathways.

It then checks the heights and draws row elevations and sections across the hall, all with
[`spaces.hall`](../reference/spaces/hall.md). The whole script is
[`examples/floor/hall_views.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/floor/hall_views.py).
The [data hall design](../blog/posts/2026-12-07-data-hall-design.md) post gives an overview.

## Tiers, obstructions and containment

`tiers` stacks pathways over one route. Each level has a service, a height above the finished
floor (AFF), a width and a depth:

```pycon
>>> from ictdesigntools.spaces.hall import tiers
>>> [
...     w.name
...     for w in tiers(
...         "Row A",
...         ((4500, 3065), (17400, 3065)),
...         ("fibre", 2700, 300, 100),
...         ("copper", 2900, 450, 100),
...     )
... ]
['Row A · tier 1 fibre', 'Row A · tier 2 copper']
```

Lights, sprinkler heads, ducts and beams are a `Keepout` with a height range (`z_min_mm`,
`z_max_mm`). Overhead keepouts don't keep racks off the floor. They are checked against the
pathways and zones instead. `Containment("row-a", "row-b", "cold")` closes the aisle between
two rack groups, as `Layout.aisles()` names them. Its roof is at the top of the tallest rack
unless you give it a height.

## Coordination zones

A `CoordinationZone` is a volume of the room kept for one trade: a plan outline and a band of
heights. Its kind sets what may be inside it, as `ZONE_KINDS` lists. An `ict-pathway` zone
holds telecommunications pathways and keeps out lights, sprinklers, ducts, beams and power. A
`sprinkler`, `lighting`, `ductwork`, `power`, `structure` or `clearance` zone keeps out the
others.

A zone can take its outline from a space, such as the HDA, MDA or entrance room below it. It
stays linked, so when the space moves or changes shape, the zone follows:

```pycon
>>> from ictdesigntools.spaces.floor import Space, rect
>>> from ictdesigntools.spaces.hall import CoordinationZone
>>> hda = Space("hda", "HDA 1", rect(1200, 1200, 3600, 2400))
>>> zone = CoordinationZone.over(hda, 2600, 3000, offset_mm=300)
>>> zone.name, zone.box
('HDA ICT pathway zone', (900, 900, 5100, 3900))
>>> hda.outline = rect(2400, 1200, 3600, 2400)
>>> zone.box
(2100, 900, 6300, 3900)
```

## The height checks

`Layout.check` now also runs `check_heights`. It reports:

- a rack taller than the clear height or than its containment;
- a pathway that clashes with the racks below it, or sits closer to them than
  `Heights.above_rack_mm`;
- a telecommunications pathway with too little access headroom below the ceiling;
- a pathway too close to a sprinkler head or a light, or running through any overhead
  keepout;
- tiers stacked closer than `Heights.between_tiers_mm`. Crossings and tees are junctions, not
  tiers.
- in a coordination zone: anything its kind keeps out, racks reaching up into it, and a zone
  above the ceiling;
- zones of different kinds that overlap;
- a telecommunications pathway that is not wholly inside the ICT pathway zones (one, or
  several side by side), when there are any.

The distances default to `data/clearances.toml`, with their sources:

- 12 in. (305 mm) of access above a cable tray;
- 18 in. (457 mm) clear below sprinkler heads (NFPA 13);
- 5 in. (127 mm) from a light fixture.

No public source gives the gap between the top of a rack and the pathway over it, or between
tiers. Set those on `Heights` to your design's values.

## Row elevations and sections

`row_elevation(layout, "row-b", "front")` draws a rack group side by side, from the front or
the rear, with each rack's devices and TIA-606 identifier. It also shows:

- the raised floor and the slab;
- the pathways, lights, sprinklers, zones and containment over the row;
- level markers above the finished floor.

Each rack's cable drop from the tray over it is drawn with its waterfall, one for each tier,
side by side. Pass `drops=False` to leave them out. Containment doors stand at the row's ends.

![The front elevation of row B with its tiers, drops, zone, containment and levels](images/row-b-front.svg)

A `SectionLine` cuts across the plan, and `floor_plan(sections=[...])` marks it with bubbles
and arrows that show the way it looks. An `ElevationMark("1", "row-b", "front", "A-401")`
marks a row elevation in front of its row with `floor_plan(elevations=[...])`. Give either a
`sheet`, and its bubble shows the sheet under the name, as construction documents do. Aisle
containment is outlined in plan with its doors at each end:

![The hall in plan with its ICT pathway zones, containment and section lines A and B](images/hall-plan.svg)

`section(layout, line)` draws what the line cuts. Racks cut front to back are shown in side
view, and racks cut along their row are shown face on. The section also shows the aisles with
their widths, the perforated tiles, the pathways in section with their tiers, and the zones:

![Section A–A across four rows, two cold aisles and a hot aisle](images/section-a.svg)

![Section B–B along row C, from the MDA to the end of the row](images/section-b.svg)

The example also builds a copy of the hall with a mistake for each height check. In it:

- a light hangs in row B's tiers;
- a busway runs inside row C's ICT zone;
- row D's tiers are too close together;
- the containment is lower than the racks;
- the MDA has moved, and its zone has followed it away from the MDA tray.

Each problem is outlined in red:

![Section A–A of the hall with mistakes, the problems outlined in red](images/section-checks.svg)
