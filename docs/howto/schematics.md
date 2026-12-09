# Draw a single line diagram

This recipe draws a small power single line with
[`schematic`](../reference/schematic/index.md):

- a utility feed through a meter, a main breaker and a transformer to a panelboard;
- a branch breaker and a rack PDU on each of the panelboard's taps;
- the link between the PDUs, routed around them.

On the way it shows how to chain elements, branch from an anchor, add a symbol of your own,
route a connection and save the result. The whole script is
[`examples/schematic/feeder.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/feeder.py).
The [single line diagrams](../blog/posts/2026-12-08-schematics.md) post gives an overview, and
[Schematics](../topics/schematics.md) explains the ideas and shows every element with its
anchors.

![A feeder single line: a utility, a meter, a 400 A breaker and a transformer down to panelboard PP-1, with a 20 A breaker and a rack PDU on each of its two taps, and the link between the PDUs routed below them](images/feeder.svg)

## Chain the feed

Open a `Schematic` and add elements with `+=`. Each starts where the last one ended and keeps
its direction, so the direction is given once, on the first:

```pycon
>>> from ictdesigntools.schematic import Breaker, Panelboard, Schematic, Transformer, Utility
>>> d = Schematic("Feeder to PP-1")
>>> d += (utility := Utility("Utility")).down()
>>> d += Breaker().length(14).label("400 A")
>>> d += Transformer().length(16).label("480–208Y/120 V")
>>> d += (pp := Panelboard("PP-1", taps=2))
>>> utility.south, pp.north, d.here
((0.0, 9.0), (0.0, 39.0), (0.0, 47.0))
```

Lengths are millimeters on the sheet, with y down. A breaker or a transformer sits on a line
and turns with it; the utility and the panelboard are blocks and stay upright. Going down, a
block is entered at its `north` anchor and left from its `south`. A label goes to the right
of a vertical element and above a horizontal one, unless `label(text, loc)` says otherwise.

## Branch from an anchor

The panelboard has an anchor for each tap along its bus. `at()` starts an element at an
anchor instead of where the chain is, so each branch starts at its tap:

```pycon
>>> from ictdesigntools.schematic import RackPDU
>>> pdus = []
>>> for i in (1, 2):
...     d += Breaker().down().at(pp.anchors[f"tap{i}"]).length(12).label("20 A")
...     d += (pdu := RackPDU(f"PDU-{i}"))
...     pdus.append(pdu)
>>> pp.tap1, pdus[0].south
((-10.0, 47.0), (-10.0, 67.5))
```

Anchor names that are Python names can be read as attributes (`pp.tap1`); `anchors` has them
all. To come back to a point without naming an anchor, `d.push()` remembers where the chain is
and `d.pop()` returns to it.

## Add a symbol of your own

When the library has no symbol for something, subclass `Element2Term` for one that sits on a
line, or `Box` for a block. A two-terminal element draws its symbol centered on (0, 0) along
the x axis in `symbol()`, gives its width in `symbol_mm`, and the leads fill the rest of its
length. Here is a meter:

```pycon
>>> from ictdesigntools.draw import Circle
>>> from ictdesigntools.schematic import Element2Term
>>> class Meter(Element2Term):
...     kind = "meter"
...     default_layer = "power"
...     symbol_mm = 6.0
...
...     def symbol(self, ctx):
...         return [Circle(0, 0, 3.0, style="wire"), Circle(0, 0, 0.6, style="dot")]
>>> m = Schematic().add(Meter(id="m-1").right().length(20))
>>> m.start, m.end, m.placed.group.meta
((0.0, 0.0), (20.0, 0.0), Meta(id='m-1', kind='meter', data=()))
```

The symbol turns with the line, so keep text out of it and use a label, which stays upright.
`symbol_anchors()` adds anchors of its own, such as a transformer's `primary` and
`secondary`. In the script, the meter goes between the utility and the main breaker.

## Route a connection

A connection between two anchors that aren't in line needs a path. `route()` finds one,
across and up or down, keeping clear of the blocks already placed, and draws it by its media
as a `Link` would be:

```pycon
>>> link = d.route(pdus[0].south, pdus[1].south, "cat6a")
>>> link.start, link.end
((-10.0, 67.5), (10.0, 67.5))
```

## Save it

`save()` writes by the file's extension: an SVG, a PDF at full size with its layers switchable
in the viewer, or a DXF for CAD. Every element is on a standard layer (power symbols on
*power*, cables on *cabling*) with its labels on that layer's *labels* sublayer:

```pycon
>>> [n.name for n in d.drawing().layer_tree()]
['power', 'cabling']
```

```pycon
>>> d.save("feeder.svg").name
'feeder.svg'
>>> d.save("feeder.pdf").name  # needs ictdesigntools[pdf]
'feeder.pdf'
>>> d.save("feeder.dxf").name  # needs ictdesigntools[dxf]
'feeder.dxf'
```

## Draw it from a model instead

When the design is already in the library, don't draw it by hand.
[`schematic.models`](../reference/schematic/models.md) draws a rack's power from
[`spaces.racks`](../reference/spaces/racks.md), a switch's PoE budget from
[`copper.poe`](../reference/copper/poe.md) and a channel from
[`cabling.channels`](../reference/cabling/channels.md), with any problem the model found in
red on the *checks* layer. The diagram is then redrawn whenever the design changes.
