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
  - spaces
  - copper
  - cabling
---

# New feature: single line diagrams in code

A single line diagram is the drawing every ICT project ends up needing and nobody wants to
redraw: power from the utility and the generator through the UPS to each cabinet's PDUs, the
backbone from the carriers to every telecom room, one circuit's path from the demarc to a
switch port. It changes whenever the design does, and in CAD each change is redrawn by hand.
[`ictdesigntools.schematic`](../../reference/schematic/index.md) draws them in code instead,
so the diagram lives next to the design and is redrawn when the design changes. It is
complete now: generic elements, telecom and power symbols, diagrams drawn straight from the
models, and a guide for each.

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

One thing differs from schemdraw: a block stays upright. A box placed going down is entered
at its `north` anchor and left from its `south`, rather than turned on its side, so its text
always reads across the page. [Coming from schemdraw](../../topics/schemdraw.md) lists the
other differences.

## From UPS to PDU

[`schematic.power`](../../reference/schematic/power.md) has the power symbols, after the
single line conventions of IEEE 315: `Breaker`, `Fuse`, `Disconnect`, `Transformer` and
`Battery` sit on a line and turn with it; `Utility` and `Generator` are circles; a
`TransferSwitch`, a `UPS` (a rectifier and an inverter), a `Panelboard` and a `RackPDU` are
blocks; and `Ground` hangs below a point. Here is the start of a power single line: a UPS
feeding a panelboard through its output breaker, and a branch breaker to the PDU in each of
three cabinets. A panelboard has a `tap` anchor for each branch along its bus:

```pycon
>>> from ictdesigntools.schematic import UPS, Breaker, Panelboard, RackPDU
>>> d = Schematic("UPS to PDU")
>>> d += (ups := UPS("UPS-A", id="ups-a", kva=80)).down()
>>> d += Breaker().length(14).label("225 A")
>>> d += (pp := Panelboard("PP-2A", taps=3))
>>> for i in (1, 2, 3):
...     d += Breaker().down().at(pp.anchors[f"tap{i}"]).length(12).label("30 A")
...     d += RackPDU(f"PDU-A0{i}-A")
>>> len(d.elements), pp.tap1, pp.tap3
(9, (-20.0, 32.0), (20.0, 32.0))
```

The full diagram, with the utility, its transformer, the generator and the transfer switch
above the UPS, a transformer down to 208Y/120 V, and a cabinet under each PDU, is in
[the example script](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/single_line.py):

![A power single line from the utility and generator through a transfer switch, a UPS and a transformer to a panelboard, with a branch breaker, a rack PDU and a cabinet for each of four cabinets](../images/power-single-line.svg)

## Built on the drawing engine, layers and all

A schematic is a [`Drawing`](../../reference/draw/drawing.md) underneath, so it writes SVG,
PDF and DXF through the engine with no new dependency. Its elements go on the engine's
standard layers: power symbols on *Power*, equipment on *Equipment*, rooms on *Spaces*, and
lines, links and junctions on *Cabling*. Each element's labels go on its layer's *Labels* sublayer, as in every other
drawing since [layers](2026-12-08-drawing-layers.md) came in, so hiding *Power* hides the
breaker ratings with the breakers:

```pycon
>>> [(n.name, [s.name for s in n.sublayers]) for n in d.drawing().layer_tree()]
[('power', ['power/labels'])]
```

`save()` picks the format from the file name: an SVG, a PDF at full size with its layers
switchable in the viewer, or a DXF for CAD. Elements carry their data, too. An `id` and any
values given are kept in the element's `Meta`, so an interactive page (`to_svg(interactive=True)`)
can show them when you hover over the UPS:

```pycon
>>> ups.placed.group.meta
Meta(id='ups-a', kind='ups', data=(('kva', '80'),))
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

## A data hall to BICSI Class 3

Put together, the symbols draw a whole data hall. BICSI 002 rates a data center's
availability in classes; Class 3 is concurrently maintainable: N+1 components and two
distribution paths, so any one component or path can be taken out for maintenance without
dropping the load. On the power side, three generators of which any two carry the load sit on
a paralleling bus beside the utility service. Two transfer switches each feed a path of their
own: an N+1 UPS, a PDU transformer and a remote power panel. Every cabinet is dual-corded,
with a rack PDU on each path:

![A Class F3 power single line: a utility service and three generators on a paralleling bus feed transfer switches A and B, each through its own N+1 UPS, PDU transformer and remote power panel, to a rack PDU on each path in four cabinets](../images/class3-power.svg)

On the telecom side, two access providers come in on outside plant pathways at least 20 m
apart, each to a demarc of its own in the entrance room and on by its own trunk to a core
switch in the main distribution area. Each horizontal distribution area has a leaf switch on
each core, the A and B backbones run on separate pathways, and every equipment cabinet is
dual-homed to both leaves:

![A Class C3 telecom single line: two access providers on diverse pathways through the entrance room to two core switches in the MDA, backbones A and B on separate pathways to a pair of leaf switches in each HDA, and four dual-homed equipment cabinets](../images/class3-telecom.svg)

Both are drawn by
[`examples/schematic/class3.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/class3.py),
in under 200 lines.

### Download them and switch the layers

!!! tip "Try the layers yourself"

    - [class3-single-lines.pdf](../files/class3-single-lines.pdf): both diagrams, a page
      each at full size. Open the viewer's layer panel (*Layers* in Acrobat, Firefox and
      most PDF readers) and switch *Power*, *Bonding*, *Notes* or any *Labels* off and on.
      The two pages share one switch per layer.
    - [class3-power.svg](../images/class3-power.svg) and
      [class3-telecom.svg](../images/class3-telecom.svg): the same diagrams as SVG. Open
      them in Inkscape and its *Layers and Objects* panel lists the same layers, labeled,
      with sublayers nested.

Every element sits on a layer for what it is: rooms on *Spaces*, switches, panels and
cabinets on *Equipment*, power symbols on *Power*, links and routes on *Cabling*, the
TIA-607 busbars and bonding conductors on *Power › Bonding*, and the legend and general notes
on *Notes*. Each layer's labels are on its own *Labels* sublayer, so the ratings and
identifiers come and go with what they name. Here is the telecom diagram as a cabling crew
would want it, with *Bonding* and *Notes* switched off. Nothing has been taken out of the
file; the layers are only hidden:

![The Class C3 telecom single line with its bonding and notes layers hidden: the rooms, equipment and links remain](../images/class3-telecom-cabling.svg)

The layers carry through to CAD as well. `save("class3-telecom.dxf", ncs=True)` names them by
the US National CAD Standard (*T-DIAG-EQPM*, *T-DIAG-GRND*, *G-ANNO-NOTE* …); see
[line weights and CAD layers](../../topics/schematics.md#line-weights-and-cad-layers). The
same engine feature is behind every drawing in the library, and the
[layers post](2026-12-08-drawing-layers.md) covers it in full.

## Drawn from the models

A single line drawn by hand goes out of date the day the design changes. NFPA 70E expects
them kept current, and the library already holds the designs they come from, so
[`schematic.models`](../../reference/schematic/models.md) draws them straight from the
models. Each builder lays its diagram out and draws what the model worked out, and nothing it
worked out for itself: problems the model found go on the *checks* layer, in red, beside what
they concern.

`from_rack_power` takes a rack from [`spaces.racks`](../../reference/spaces/racks.md): a
branch breaker and rack PDU for each feed, a bus down each side, every device with its planned
draw fed from both, and the rack's total against its budget. This rack is planned 50 W over:

```pycon
>>> from ictdesigntools.schematic.models import from_channel, from_poe, from_rack_power
>>> from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A03", power_budget_w=1000)
>>> rack.devices += [
...     Device(device_type("server-2u"), 30, name="ESX-01"),
...     Device(device_type("server-1u"), 10, name="NAS-01"),
... ]
>>> d = from_rack_power(rack, panels=("PP-2A", "PP-2B"))
>>> [e.text for e in d.elements if getattr(e, "style", "") == "check"]
['Planned draw 1050 W is over the power budget of 1000 W.']
```

![The power single line of rack A03: a breaker and PDU for each of feeds A and B, a bus down each side, and six devices fed from both, with the rack planned over its budget in red](../images/rack-power.svg)

`from_poe` takes a switch's budget from [`copper.poe`](../../reference/copper/poe.md): the
switch with its budget and supply, and each powered device with its class, the power the PSE
sends it over its cable and the cable's length, on a home run of its own. Below, a camera's
cable is too long for its gauge, and the switch would deny two devices for want of budget:

![A PoE single line: a switch over ten powered devices in two rows, each on its own home run, with the ports that fail or would be denied flagged in red](../images/poe-budget.svg)

`from_channel` takes a channel from [`cabling.channels`](../../reference/cabling/channels.md),
the same one as [the tutorial](../../intro/tutorial01.md): its equipment, panels and cables
left to right, each cable drawn by its media, and the channel's loss:

![A channel single line: two switches joined by cords through two patch panels and a 1.2 km permanent link, with its loss at 1310 nm](../images/channel-single-line.svg)

Builders that lay out a diagram need connections that find their own way, so `route()`
joins two anchors with runs across and up or down that keep clear of the blocks already
placed: the backbone above routes its trunks from the splice closures to the MDA's panel that
way.

## The guides

Three pages document the package. [Draw a single line diagram](../../howto/schematics.md)
works through a feeder from the utility to rack PDUs: chaining, branching from a
panelboard's taps, a symbol of your own and a routed link.
[Schematics](../../topics/schematics.md) explains the ideas (the pen, the two kinds of
element, anchors, labels, routes and layers) and ends with a gallery of every element with its
anchors marked. [Coming from schemdraw](../../topics/schemdraw.md) maps one API onto the
other.

## What's next

The five milestones of [#161](https://github.com/eronlloyd/ictdesigntools/issues/161) are
in. A sixth brings the diagrams up to the drawing standards, and most of it is in:

- `legend()` lists every symbol a schematic uses, drawn small beside what it means, and
  `notes()` adds numbered general notes.
- Power symbols take their ratings as keywords and draw them in the usual form
  (`Breaker(trip_a=600, frame_a=800, poles=3, aic_ka=65)` reads *600AT/800AF 3P, 65 kAIC*),
  with their IEEE C37.2 device numbers opposite, listed in the legend.
- Telecom elements take their TIA-606 identifiers, checked by `check_identifiers()`, and
  `Demarc`, `Busbar` and `Bond` draw the demarcation point and TIA-607 bonding.
- `main()` draws the main path heavy, in ISO 128 widths, and a DXF can name its layers by
  the US National CAD Standard.

- `Schematic(symbols="iec")` draws IEC 60617's breaker and disconnector where IEEE 315's
  differ. They're drawn from public descriptions of the standard, so they're flagged for
  checking against it; see [IEEE or IEC symbols](../../topics/schematics.md#ieee-or-iec-symbols).

The Class 3 diagrams above show most of it. Still to come: title and revision blocks, with
the sheets of #55.

## Learn more

- [Draw a single line diagram](../../howto/schematics.md), [Schematics](../../topics/schematics.md)
  and [Coming from schemdraw](../../topics/schemdraw.md): the guides.
- [`examples/schematic/class3.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/class3.py):
  the Class 3 data hall.
- [`schematic` reference](../../reference/schematic/index.md), with
  [`schematic.elements`](../../reference/schematic/elements.md),
  [`schematic.telecom`](../../reference/schematic/telecom.md),
  [`schematic.power`](../../reference/schematic/power.md),
  [`schematic.models`](../../reference/schematic/models.md),
  [`schematic.legend`](../../reference/schematic/legend.md) and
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
- [Telecommunications bonding, modeled, sized and checked](2026-12-09-bonding.md): TIA-607
  bonding and backbone risers drawn from building models with these symbols.
