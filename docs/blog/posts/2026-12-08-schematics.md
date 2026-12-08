---
date: 2026-12-08T18:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: schematics
tags:
  - schematic
  - draw
---

# New feature: single line diagrams in code

A single line diagram is the drawing every ICT project ends up needing and nobody wants to
redraw: power from the utility and the generator through the UPS to each cabinet's PDUs, the
backbone from the carriers to every telecom room, one circuit's path from the demarc to a
switch port. It changes whenever the design does, and in CAD each change is redrawn by hand.
[`ictdesigntools.schematic`](../../reference/schematic/index.md) draws them in code instead,
so the diagram lives next to the design and is redrawn when the design changes.

<!-- more -->

## The idea: add elements one after another

The API follows [schemdraw](https://schemdraw.readthedocs.io/), Collin Delker's library for
drawing electronic circuits in Python, which has shown how pleasant this way of drawing is.
You open a `Schematic` and add elements. Each one starts where the last one ended and goes in
the direction it is given, so a chain of equipment reads like the path it draws:

```pycon
>>> from ictdesigntools.schematic import Arrow, Box, Line, Schematic
>>> with Schematic(title="Uplink") as d:
...     d += (sw := Box("SW-2-01"))
...     d += Arrow().right().length(30).label("2 × 100G")
...     d += (core := Box("Core-1"))
>>> sw.east, core.west, d.here
((14.0, 0.0), (44.0, 0.0), (56.0, 0.0))
```

Lengths are millimeters, with y down, as everywhere in the [drawing
engine](2026-12-07-drawing-engine.md). A box sizes itself to its text and has an anchor on
each side and corner; once placed, they are points on the drawing that the next element can
start from with `at()`:

```pycon
>>> sorted(core.anchors)
['center', 'east', 'ne', 'north', 'nw', 'se', 'south', 'sw', 'west']
```

The chaining methods are schemdraw's, so they will be familiar to anyone who has used it:

| Method | What it does |
| --- | --- |
| `right()`, `left()`, `up()`, `down()`, `theta(degrees)` | The element's direction; the next element keeps it |
| `at(point)` | Start at a point (an anchor) instead of where the last element ended |
| `length(mm)`, `to(point)`, `tox(x)`, `toy(y)` | How far a line reaches |
| `anchor(name)` | Which of the element's anchors goes at the start point |
| `drop(name)`, `hold()` | Where the chain goes on from, or stay where it was |
| `label(text, loc)` | A label above, below, left, right or in the center |
| `push()`, `pop()` | Remember a point and direction and come back to it |

Two things differ from schemdraw. Text always stays upright: a box placed going down is
entered at its `north` anchor and left from its `south`, rather than turned on its side. And a
label's place (`"top"`, `"right"` …) is on the page, whatever the direction of the line it
labels.

## From UPS to PDU

Here is the start of a power single line: a UPS feeding a panelboard, and a branch circuit to
the PDU in each of three cabinets. `move_to()` starts each branch from a point along the
panelboard, and `layer="power"` puts the power equipment on the *Power* layer:

```pycon
>>> d = Schematic("UPS to PDU")
>>> d += (ups := Box("UPS-A\n80 kVA", layer="power", id="ups-a", kva=80)).down()
>>> d += Line(layer="power").label("225 A")
>>> d += (pp := Box("PP-2A", w_mm=60, layer="power"))
>>> for x in (-20, 0, 20):
...     d.move_to((pp.center[0] + x, pp.south[1]))
...     d += Line(layer="power").down().length(12).label("30 A")
...     d += Box("PDU")
>>> len(d.elements), d.here
(9, (20.0, 44.5))
```

The full diagram, with the utility, the generator and the transfer switch above the UPS and a
cabinet under each PDU, is in [the example script](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/single_line.py):

![A power single line from the utility and generator through a transfer switch and a UPS to a panelboard, with a branch circuit, a rack PDU and a cabinet for each of four cabinets](../images/power-single-line.svg)

## Built on the drawing engine, layers and all

A schematic is a [`Drawing`](../../reference/draw/drawing.md) underneath, so it writes SVG,
PDF and DXF through the engine with no new dependency. Its elements go on the engine's
standard layers: boxes on *Equipment* unless they say otherwise, lines and junctions on
*Cabling*. Each element's labels go on its layer's *Labels* sublayer, as in every other
drawing since [layers](2026-12-08-drawing-layers.md) came in, so hiding *Power* hides the
breaker ratings with the breakers:

```pycon
>>> [(n.name, [s.name for s in n.sublayers]) for n in d.drawing().layer_tree()]
[('equipment', ['equipment/labels']), ('power', ['power/labels'])]
```

`save()` picks the format from the file name: an SVG, a PDF at full size with its layers
switchable in the viewer, or a DXF for CAD. Elements carry their data, too. An `id` and any
values given are kept in the element's `Meta`, so an interactive page (`to_svg(interactive=True)`)
can show them when you hover over the UPS:

```pycon
>>> ups.placed.group.meta
Meta(id='ups-a', kind='box', data=(('kva', '80'),))
```

Elements carry data but check nothing. A breaker against its load, or a PoE budget, is
checked by the models the library already has; a schematic drawn from them shows their
results, so there's one source of truth.

## Telecom symbols: the backbone, and one circuit's path

[`schematic.telecom`](../../reference/schematic/telecom.md) adds the symbols a telecom
single line needs. There's no common standard for these, so they are the library's own,
kept plain enough to print in black and white: a `Room` drawn as a dashed frame and tinted by
its TIA-942 or TIA-569 kind, a `Cabinet`, a `PatchPanel` with its ports, a `Switch`, a
`Carrier` cloud, a `SpliceClosure` and an `Outlet`. A `Link` is a cable drawn by its NetBox
cable type: fiber in its TIA-598 jacket color around a dark core, copper as a plain line, and
coax dashed. `count` adds the slash and number for several cables in one run:

```pycon
>>> from ictdesigntools.schematic import Link, PatchPanel, Room, Switch
>>> d = Schematic("MDA")
>>> d += (pp := PatchPanel("FP-MDA-01", ports=48, media="fiber")).right()
>>> d += Link("smf-os2", count=2).length(20).label("OS2 24f")
>>> d += Switch("Core-1", ports=48, uplinks=8)
>>> d += Room("MDA", 90, 30, kind="mda").anchor("nw").at((pp.west[0] - 6, pp.north[1] - 12))
>>> pp.placed.labels[0].text
'FP-MDA-01 (48)'
>>> [n.name for n in d.drawing().layer_tree()]
['spaces', 'equipment', 'cabling']
```

A room goes on the *spaces* layer, under everything else, so it can be placed after what it
holds, once their size is known. In the backbone below, two carriers are spliced in the
entrance room, a trunk runs on to the main distribution area, and a backbone fans out from a
junction up to a panel and a switch in each telecom room, with a copper link to a work area
outlet:

![A backbone single line: two carriers spliced in the entrance room, a trunk to the main distribution area, and a backbone up to a panel and switch in each of three telecom rooms](../images/backbone-single-line.svg)

And one circuit traced end to end, from the carrier through its demarc and the main and
horizontal cross-connects to a switch port, with each cable's type and length:

![One circuit's path from the carrier through the demarc in the entrance room, the main and horizontal cross-connects and a patch panel to a switch port](../images/entrance-to-rack.svg)

## What's next

The first two milestones of [#161](https://github.com/eronlloyd/ictdesigntools/issues/161)
are in: the `Schematic`, chaining and the generic elements (`Box`, `Line`, `Arrow`, `Gap`,
`Dot` and `Label`), and the telecom symbols. Power symbols come next, after IEEE 315:
utility, transformer, generator, transfer switch, UPS, panelboard, breaker, rack PDU and
ground. After that come builders that draw a schematic straight from the models
(`from_rack_power`, `from_poe`, `from_channel`), with routed connections and automatic
layout. `Element2Term` and `Element` are there now for symbols of your own: draw the symbol,
name its anchors, and the schematic does the rest.

## Learn more

- [`schematic` reference](../../reference/schematic/index.md), with
  [`schematic.elements`](../../reference/schematic/elements.md),
  [`schematic.telecom`](../../reference/schematic/telecom.md) and
  [`schematic.schematic`](../../reference/schematic/schematic.md).
- [`cabling.splices`](../../reference/cabling/splices.md): the TIA-598 jacket colors links
  are drawn in, and [`spaces.floor`](../../reference/spaces/floor.md): the space kinds rooms
  are tinted by.
- [`draw.drawing`](../../reference/draw/drawing.md): the drawing a schematic becomes, and its
  layers.
- [The drawing engine](2026-12-07-drawing-engine.md) and
  [layers in every drawing](2026-12-08-drawing-layers.md): what schematics are built on.
- [schemdraw's documentation](https://schemdraw.readthedocs.io/en/stable/): the API this one
  follows.
