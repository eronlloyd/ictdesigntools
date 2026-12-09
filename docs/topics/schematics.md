# Schematics

[`schematic`](../reference/schematic/index.md) draws single line diagrams and schematics in
code. This guide explains how it places elements, what an element's anchors are, and how a
schematic becomes a drawing. It ends with a gallery of every element. For a worked example,
see [Draw a single line diagram](../howto/schematics.md); for the story of how it came about,
the [single line diagrams](../blog/posts/2026-12-08-schematics.md) post.

## A chain with a pen

A `Schematic` keeps a current point, `here`, and a current direction, `theta`, like a pen.
Adding an element places it at the pen in the pen's direction, and the pen moves to where the
element ends. So a run of equipment is written in the order it is drawn, and each element
needs only what differs from the last: a new direction, a length, a label.

An element can break the chain in a few ways:

- `at(point)` starts it somewhere else, usually at an anchor of an element already placed.
- `anchor(name)` puts one of its anchors at the start point, instead of its entry anchor.
- `drop(name)` moves the pen to one of its anchors afterward, instead of its exit anchor.
- `hold()` leaves the pen where it was.

The schematic has `push()` and `pop()` to remember a point and direction and come back to it,
and `move()` and `move_to()` to lift the pen.

Coordinates are millimeters on the sheet, with y down as on the page and in the rest of the
[drawing engine](../reference/draw/drawing.md). A two-terminal element is `unit_mm` long
(10 mm) unless it is given a length or a point to reach, and text is `font_mm` high (2.5 mm),
a common minimum on construction documents.

## Two kinds of element

Elements that sit on a line, such as a `Line`, a `Link`, a `Breaker` or a `Transformer`, are
two-terminal elements. They run from `start` to `end` and turn to face their direction.

Blocks, such as a `Box`, a `Switch`, a `UPS` or a `Utility`, stay upright whichever way the
chain is going, so their text always reads across the page. Their direction picks which side
the chain enters and leaves by: going right, a block is entered at `west` and left from
`east`; going down, entered at `north` and left from `south`.

A few elements don't move the pen at all: a `Dot` marks a junction or a terminal, a `Label`
is text on its own, a `Room` frames what is in it, and `Ground` hangs below a point.

## Anchors

An anchor is a named point on an element. Once the element is placed, its anchors are points
on the drawing, read as attributes (`ups.south`) or from `anchors`. Every block has `north`,
`south`, `east`, `west`, the four corners (`nw`, `ne`, `sw`, `se`) and `center`. Two-terminal
elements have `start`, `end` and `center`. Many symbols add anchors of their own: a
panelboard's `tap1`, `tap2` … along its bus, a transformer's `primary` and `secondary`, a
transfer switch's `normal`, `alternate` and `load`, and a UPS's `input` and `output`.

## Labels

`label(text, loc)` puts a label beside an element: `"top"`, `"bottom"`, `"left"`, `"right"`
or `"center"`, on the page whatever the element's direction. Without a `loc`, a label goes
above a horizontal element and to the right of a vertical one, clear of the element's whole
outline. Labels are always upright.

## Routes

When two anchors aren't in line, `route()` joins them with runs across and up or down that
keep clear of the blocks already placed, and stubs that leave each block square to its side.
It is drawn by media, as a `Link` is, and the pen goes on from its end. The
[models](../reference/schematic/models.md) lay out their diagrams with it.

## From schematic to drawing

`drawing()` turns a schematic into a [`Drawing`](../reference/draw/drawing.md), framed with
`margin_mm` around its content. From there it is an SVG, a PDF or a DXF like any other
drawing, and `save()` picks by the file's extension.

Each element goes on a standard layer, by its `default_layer` unless `layer()` says
otherwise:

| Layer | Elements |
| --- | --- |
| *spaces* | rooms |
| *equipment* | boxes, cabinets, panels, switches, carriers, splice closures, outlets |
| *power* | power symbols |
| *cabling* | lines, arrows, links, routes and junctions |
| *checks* | problems the models found |

An element's labels go on its layer's *labels* sublayer, so hiding a layer hides its labels
with it. An element's look comes from named styles (`wire`, `box`, `label`, `jacket` …) that
`Schematic(styles=...)` can override for the whole schematic. An element's `id` and any
values given to it are kept in its `Meta`, for an interactive page to show.

## Legend and notes

Drawing standards ask for a legend on every diagram, and general notes for what the symbols
can't say. `legend()` lists every symbol the schematic uses, once each, in the order they
first appear, drawn small beside what it means. It is built from the schematic as it
stands, so call it once the diagram is drawn. `notes(texts)` adds numbered general notes,
wrapped to a width. Both are framed on the *notes* layer, by default to the right of the
drawing, with the notes under the legend:

```pycon
>>> from ictdesigntools.schematic import Breaker, Panelboard, Schematic, Utility
>>> d = Schematic()
>>> d += Utility("Utility").down()
>>> d += Breaker().length(12)
>>> d += Panelboard("PP-1")
>>> frame = d.legend()
>>> [e.text for e in d.elements if e.kind == "label"]
['Legend', 'Utility source', 'Circuit breaker', 'Panelboard or switchboard']
>>> notes = d.notes(["Ratings are for illustration."])
>>> notes.nw == (frame.sw[0], frame.sw[1] + 6)
True
```

An element says how it appears in a legend through `legend()`, which returns what it means
and a fresh sample of it. Most set only a `legend_text`; those whose look depends on an
option say so, so a draw-out breaker, each media of link and each kind of room has a row of
its own. Plain lines, boxes and labels give none.

## Ratings and device numbers

A single line shows each device's ratings. Power symbols take them as keywords, keep them in
their `Meta`, and draw them as a label in the form the drawings use:

| Element | Keywords | Drawn as |
| --- | --- | --- |
| `Breaker` | `trip_a`, `frame_a`, `poles`, `aic_ka` | 600AT/800AF 3P, 65 kAIC |
| `Fuse` | `amps_a`, `aic_ka` | 200 A, 200 kAIC |
| `Disconnect`, `TransferSwitch` | `amps_a`, `poles` | 1200 A 4P |
| `Transformer` | `kva`, `primary`, `secondary`, `z_pct` | 300 kVA, 480–208Y/120 V, Z 5.75% |
| `Utility` | `volts`, `fault_ka` | 13.2 kV, 25 kA available |
| `Generator` | `kw`, `volts` | 1500 kW, 480Y/277 V |
| `UPS` | `kva`, `kw`, `redundancy` | 750 kW, N+1 |
| `Battery` | `minutes` | 10 min |
| `Panelboard`, `RackPDU` | `volts`, `bus_a`, `sccr_ka`, `amps_a` | inside the box, under its name |
| `Feeder` | `conductors`, `conduit`, `length_m` | 4#4/0, 1#4 G, 2" C, 45 m |

`device` gives an element's IEEE C37.2 device function number, drawn on the side opposite its
label, and the legend lists each number used with its name:

```pycon
>>> from ictdesigntools.schematic import Breaker
>>> from ictdesigntools.schematic.power import device_functions
>>> d = Schematic()
>>> d += (mb := Breaker("MB", trip_a=600, frame_a=800, poles=3, aic_ka=65, device="52")).down()
>>> [t.text for t in mb.placed.labels]
['MB', '600AT/800AF 3P', '65 kAIC', '52']
>>> device_functions("50/51G")
[('50', 'Instantaneous overcurrent relay'), ('51G', 'AC time overcurrent relay')]
```

The names come from
[`device_numbers.toml`](https://github.com/eronlloyd/ictdesigntools/blob/main/src/ictdesigntools/data/device_numbers.toml),
which holds the numbers a data center's single line commonly shows.

## Identifiers and bonding

Every room of a TIA kind, cabinet, patch panel and link takes its ANSI/TIA-606 identifier as
`ident`: a `Space`, `Rack`, `Panel` or `Cable` from
[`identifiers`](../reference/identifiers.md), or its text, which is parsed and so checked. It
goes into the element's `Meta`, and a block with no text of its own shows it.
`check_identifiers()` reports what is missing or repeated, and with an administration class,
the building or campus a space's identifier lacks; `flag=True` draws each problem in red
beside its element:

```pycon
>>> from ictdesigntools.schematic import Cabinet, Link
>>> d = Schematic()
>>> d += Cabinet("A01", ident="1DC.AD01").right()
>>> d += Link("cat6a").length(20)
>>> d += Cabinet(ident="1DC.AD02")
>>> d.check_identifiers(admin_class=3)
["The link 'cat6a' has no TIA-606 identifier.", 'Class 3 names the building: 1DC has none.']
```

`Demarc` marks the demarcation point. ANSI/TIA-607 bonding is drawn with `Busbar`, the
primary (`PBB`), secondary (`SBB`) and rack (`RBB`) bonding busbars, and `Bond`, the
conductors between them, dashed in green: the backbone (`TBB`), the conductor from the PBB
to the service ground (`TBC`), the backbone bonding conductor (`BBC`) and a rack's
(`RBC`). `BuildingSteel` and `BondingGrid` (a mesh bonding network or supplementary bonding
grid) are what a busbar bonds besides. To lay a whole building's bonding out, sized and
checked, model it with [`spaces.bonding`](../reference/spaces/bonding.md) and draw it with
`models.from_bonding`, as [design a building's telecom bonding](../howto/bonding.md) shows. Its
backbone cabling is drawn the same way, from [`spaces.backbone`](../reference/spaces/backbone.md)
with `models.from_backbone`: see [plan a building's backbone riser](../howto/backbone.md).
The network that runs over the cabling is drawn from
[`network.topology`](../reference/network/topology.md) with `models.from_topology`, its
switches tier by tier with their oversubscription and VLANs: see
[draw a logical network diagram](../howto/network.md). The cables under it are mapped room to
room from [`cabling.connections`](../reference/cabling/connections.md) with
`models.from_plant`: see [map a building's cross-connects](../howto/cross-connect-map.md).

## Line weights and CAD layers

ISO 128 draws a drawing's lines in a few widths from one series (`LINE_WIDTHS_MM`: 0.13, 0.18,
0.25, 0.35, 0.5, 0.7 mm …), wide twice narrow. A schematic draws its lines at `stroke_mm`
(0.35 mm) and those of an element marked `main()` at `main_mm` (0.7 mm), so the main path of
a single line (the service, the bus, the feeders to each UPS) stands out from its branches.
A symbol on a heavy line keeps its own weight. Both widths must be in the series:

```pycon
>>> d = Schematic(stroke_mm=0.25, main_mm=0.5)
>>> d += Breaker().down().main()
>>> d.styles["main"].width
0.5
```

In CAD, layer names follow a project's standard. `save("x.dxf", ncs=True)` names the layers
as the US National CAD Standard does, by `NCS_LAYERS`: equipment on *T-DIAG-EQPM*, power on
*E-DIAG*, bonding on *T-DIAG-GRND*, notes on *G-ANNO-NOTE*, and a layer's labels on its
*IDEN* minor group (*T-DIAG-EQPM-IDEN*). `draw.dxf.to_dxf` takes any mapping as
`layer_names`.

## IEEE or IEC symbols

US single lines draw IEEE 315's symbols, and a schematic does by default. A project drawn to
IEC conventions can ask for IEC 60617's look, which changes the symbols where the two
standards differ: a circuit breaker becomes a switch with a cross on its fixed contact, and a
disconnect a disconnector, a switch with a bar there. Everything else (fuse, transformer,
battery, sources, ground) is drawn alike in both, and the legend draws its samples in the
schematic's look:

```pycon
>>> d = Schematic(symbols="iec")
>>> d.ctx.symbols
'iec'
```

The IEC forms are drawn from public descriptions of IEC 60617, whose symbol database is
sold by subscription, not from the standard itself. They need checking against it before a
drawing relies on them; see [#161](https://github.com/eronlloyd/ictdesigntools/issues/161).
The [gallery](#iec-look) shows them.

## The gallery

Every element, drawn on its own. Red dots are its anchors; each is named unless it is a
corner or the center, which every block has.

### Generic elements

![The generic elements: Line, Arrow, Gap, Box, Dot, open Dot and Label, with their anchors marked](images/gallery-generic.svg)

### Telecom symbols

From [`schematic.telecom`](../reference/schematic/telecom.md). A `Link` is drawn by its
NetBox cable type: fiber in its TIA-598 jacket color, copper as a plain line, coax dashed.

![The telecom symbols: Room, Cabinet, fiber, copper and MPO patch panels, Switch, Carrier, SpliceClosure, Outlet, three kinds of Link, Demarc, Busbar, Bond, BuildingSteel and BondingGrid, with their anchors marked](images/gallery-telecom.svg)

### Power symbols

From [`schematic.power`](../reference/schematic/power.md), after the single line conventions
of IEEE 315.

![The power symbols: Breaker, drawout Breaker, Fuse, Disconnect, Transformer, Battery, Utility, Generator, TransferSwitch, UPS, Panelboard, RackPDU and Ground, with their anchors marked](images/gallery-power.svg)

### IEC look

The symbols `Schematic(symbols="iec")` draws differently, after IEC 60617 (from public
sources; needs validation).

![The power symbols IEC 60617 draws differently: a circuit breaker and a draw-out breaker as switches with a cross, and an open and a closed disconnector as switches with a bar, with their anchors marked](images/gallery-iec.svg)

The gallery is drawn by
[`examples/schematic/gallery.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/gallery.py).

## Coming from schemdraw

The API follows [schemdraw](https://schemdraw.readthedocs.io/)'s.
[Coming from schemdraw](schemdraw.md) maps one onto the other.
