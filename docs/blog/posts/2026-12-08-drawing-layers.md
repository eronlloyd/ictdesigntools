---
date: 2026-12-08T12:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: drawing-layers
tags:
  - draw
  - spaces
---

# New feature: layers in every drawing, for PDF, Inkscape and CAD

A data hall plan carries a lot: the floor grid, spaces and keepouts, racks, pathways, power,
cable routes, labels, dimensions and the problems a check found. Each reader wants a
different slice of it. The cabling crew wants racks, pathways and routes without the grid;
the reviewer wants the checks on top; the architect wants the spaces. CAD has answered this
for decades with layers, and so does the [drawing engine](2026-12-07-drawing-engine.md) now:
one layer model that every output writes in its own terms.

<!-- more -->

## One model, three outputs

A shape says what layer it is on, a named style can say it for every shape drawn in that style,
and a group can say it for the shapes inside it that don't. A slash makes a sublayer:
`"cabling/fiber"` is hidden whenever `"cabling"` is. Annotations go on a sublayer of what they
annotate: `annotation("cabling")` is `"cabling/labels"`, so a cable's tags show and hide with
the cables. A `Layer` holds the settings: a label for viewers, whether it is shown and printed,
whether it is locked, and its CAD color and linetype. Every output reads the same model:

| Output | Layers become |
| --- | --- |
| PDF | Optional content groups, switched in the viewer's layer panel, nested and shared across pages |
| SVG | Inkscape layers: `inkscape:groupmode="layer"` groups with labels, nested, hidden or locked |
| DXF | CAD layers, with the label as description; sublayers flatten to `cabling-fiber` |

```pycon
>>> from ictdesigntools.draw import (
...     Drawing,
...     Layer,
...     Line,
...     Rect,
...     Style,
...     Text,
...     annotation,
...     standard_layers,
... )
>>> d = Drawing(
...     view=(0, 0, 100, 60),
...     layers=standard_layers("equipment", "cabling") | {"cabling/fiber": Layer(4, label="Fiber")},
...     styles={"tag": Style(color="#333", layer=annotation("cabling"))},
... )
>>> d = d.add(
...     Rect(5, 5, 40, 20, stroke="#000", layer="equipment"),
...     Line(5, 30, 90, 30, layer="cabling/fiber"),
...     Text(50, 35, "F1", 3, style="tag"),
... )
>>> [(node.name, node.label) for node in d.layer_tree()]
[('equipment', 'Equipment'), ('cabling', 'Cabling')]
>>> [sub.label for sub in d.layer_tree()[1].sublayers]
['Fiber', 'Labels']
```

`layer_tree()` is what the outputs write: the layers bottom to top, each with its content in
drawing order, with annotation sublayers over the rest of their parent. A group whose parts
sit on several layers is written once in each, keeping its
transform and its meta, so an interactive page still finds every part of it.

## PDF: switch layers in the viewer

`pdf_file` and `pdf_pages` write each layer as an optional content group, the PDF feature
behind the layer panel in Acrobat, Foxit, PDF-XChange and Bluebeam. A layer of the same name on
several pages is one group, so hiding *Labels* hides it on every sheet:

```pycon
>>> from ictdesigntools.draw.pdf import pdf_pages
>>> pdf = pdf_pages([d, d])
>>> b"/OCProperties" in pdf, pdf.count(b"/Type /OCG")
(True, 4)
```

The [hall layers PDF](../files/hall-layers.pdf) is the data hall from
[coordinate a data hall in height](../../howto/hall-views.md): its plan, row B's front and
section A–A at 1:100, sharing one set of switches. A hidden layer starts off; an unprintable
one is left out of print whether it's shown or not; a locked one can't be switched. Because
reportlab, which writes the PDF, has no optional content of its own, the engine adds it to
whichever canvas draws the drawing, so a `to_reportlab` drawing placed in a report of your own
keeps its layers too.

## SVG: layers in Inkscape

A standalone SVG opens in Inkscape with the same layers in its *Layers and Objects* panel, in
the same order, labeled, with sublayers nested. Browsers draw the groups as usual, and each
carries its name as `data-layer`, so a page can show and hide layers with a line of CSS:

```pycon
>>> from ictdesigntools.draw import to_svg
>>> svg = to_svg(d)
>>> 'inkscape:groupmode="layer" inkscape:label="Fiber"' in svg
True
>>> 'data-layer="cabling/fiber"' in svg
True
```

Here is the hall plan with every layer on, then with *Spaces*, *Grid*, *Power*, *Dimensions*
and *Notes* hidden, as a cabling crew might print it. The space names and aisle widths go
with *Spaces*, because they're its sublayers; the rack names stay with *Equipment*. Both are the same drawing; only the
layer settings differ.

![The data hall plan with every layer shown](../images/layers-plan.svg)

![The same plan with the spaces, grid, power, dimensions and notes layers hidden](../images/layers-cabling.svg)

## DXF: CAD layers

DXF already had layers; now they carry their settings. A hidden layer is off, an unprintable
one doesn't plot, a locked one is locked, and the label becomes the layer's description:

```pycon
>>> import io
>>> import ezdxf
>>> from ictdesigntools.draw.dxf import to_dxf
>>> doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
>>> sorted(layer.dxf.name for layer in doc.layers if layer.dxf.name[0] != "D")
['0', 'cabling', 'cabling-fiber', 'cabling-labels', 'equipment']
```

## Standard layers across the library

So that every drawing reads the same way, `standard_layers()` names the layers the library's
drawings share, bottom to top: frame, spaces, grid, underfloor, equipment, pathways, power,
cabling, labels, dimensions, checks and notes. The floor plans, hall elevations and sections,
rack elevations and views, cross-connects, splice diagrams and bedsheets in
[`spaces`](../../reference/spaces/index.md) and [`cabling`](../../reference/cabling/index.md)
now put everything they draw on them, mostly through their named styles, so hiding a layer in
one drawing hides the same kind of thing in the next. Their labels and dimensions sit with what
they describe: rack names on *Equipment › Labels*, aisle widths on *Spaces › Dimensions*, tray
tags on *Pathways › Labels*, splice fiber labels on *Cabling › Labels*. The top-level *Labels*,
*Dimensions* and *Notes* layers keep only what describes the sheet as a whole: its title,
legend, north arrow, scale and level marks. Channel drawings are the one
deliberate exception: their cables run under the parts they plug into, so *Cabling* sits
below *Equipment* there.

## Viewer support

- **PDF**: Acrobat, Foxit, PDF-XChange, Bluebeam, Firefox and Chrome's viewer show the layer
  panel and honor the default states. Apple Preview and some mobile viewers ignore optional
  content: they show every layer that starts on, and don't offer the switches.
- **SVG**: only Inkscape reads `inkscape:` layers. Illustrator and browsers see plain groups,
  still in layer order; a hidden layer is `display="none"` everywhere.
- **DXF**: layer nesting is a PDF and Inkscape idea; CAD layers are flat, so sublayers become
  hyphenated names.

## Learn more

- [`draw.drawing` reference](../../reference/draw/drawing.md): `Layer`, `standard_layers()`,
  `annotation()`,
  `Drawing.layer_of()` and `Drawing.layer_tree()`.
- [`draw.pdf`](../../reference/draw/pdf.md), [`draw.svg`](../../reference/draw/svg.md) and
  [`draw.dxf`](../../reference/draw/dxf.md): what each output makes of layers.
- [The drawing engine](2026-12-07-drawing-engine.md): what the engine is for and what it draws.
- [Single line diagrams in code](2026-12-08-schematics.md): schematics, on the same layers.
- [Compare two revisions of a drawing](2026-12-09-visual-diff.md): each change on a layer of
  its own, to switch on and off.
- [Lay out a data hall](../../howto/floor-plan.md) and
  [coordinate a data hall in height](../../howto/hall-views.md): the drawings shown here.
