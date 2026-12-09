---
date: 2026-12-09T18:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: visual-diff
tags:
  - draw
  - spaces
  - schematic
---

# New feature: compare two revisions of a drawing, old in blue and new in red

Every design changes between issues, and every reviewer asks the same question: *what's
different?* Tools such as Bluebeam Revu answer it with *Overlay Pages* and *Compare
Documents*, AutoCAD with *DWG Compare*: lay one revision over the other, color what only one
has, and cloud it. The [drawing engine](2026-12-07-drawing-engine.md) can do better than a
picture of the difference, because every drawing the library makes is a model before it is
a file. `draw.diff` compares two drawings shape by shape, groups what changed by the part it
belongs to, and draws the result, every change on a layer of its own that a PDF viewer or
Inkscape can switch on and off.

<!-- more -->

## Shapes, not pixels

A pixel overlay sees ink. It can't tell a moved cabinet from a new one, it flags antialiasing
noise, and it can't say what changed. `compare` walks both drawings to every shape as drawn
(components placed, groups applied) and pairs the shapes that look the same: the same kind,
place, size, text and resolved style, within a tolerance of 0.01 mm. Whatever is left is a
change, and the shape's `Meta` id or title, or that of the group around it, says what it is:

```pycon
>>> from ictdesigntools.draw import Drawing, Rect, Text
>>> from ictdesigntools.draw.diff import compare
>>> rev_a = Drawing().add(
...     Rect(0, 0, 600, 1200, stroke="#000", title="AJ14"),
...     Rect(600, 0, 600, 1200, stroke="#000", title="AK14"),
...     Text(300, 600, "AJ14", 120),
...     Text(900, 600, "AK14", 120),
... )
>>> rev_b = Drawing().add(
...     Rect(0, 0, 600, 1200, stroke="#000", title="AJ14"),
...     Rect(900, 0, 600, 1200, stroke="#000", title="AK14"),
...     Text(300, 600, "AJ14", 120),
...     Text(1200, 600, "AK14", 120),
...     Rect(1500, 0, 600, 1200, stroke="#000", fill="#eee", title="AL14"),
...     Text(1800, 600, "AL14", 120),
... )
>>> diff = compare(rev_a, rev_b)
>>> print(diff.summary())
2 changes: 1 added, 0 removed, 1 changed, 0 moved; 2 shapes unchanged.
1. Changed: AK14 (layer 0)
2. Added: AL14 (layer 0)
```

A label with no id of its own goes with the part it sits on, so AK14's name moved with AK14
and AL14's came with AL14. A part that went and another that came in its place are one
change, *replaced*. Shapes that belong to nothing and aren't text, such as a check's problem
markers, are one change for each kind on each layer, clouded wherever they are.

## The comparison is a drawing

`diff.drawing()` draws it: what is unchanged in light gray, the old revision's shapes in
blue, the new one's in red, a revision cloud and a numbered delta around each change, and a
key listing them. It is an ordinary `Drawing`, so it goes to SVG, PDF, DXF or PNG like any
other, and each change is a layer, with its old and new sides as sublayers:

```pycon
>>> d = diff.drawing()
>>> [(n.name, n.label) for top in d.layer_tree() for n in top.walk() if "changes" in n.name]
[('changes', 'Changes'), ('changes/01', '1 · changed · AK14'), ('changes/01/old', 'Old (blue)'), ('changes/01/new', 'New (red)'), ('changes/01/labels', 'Cloud and delta'), ('changes/02', '2 · added · AL14'), ('changes/02/new', 'New (red)'), ('changes/02/labels', 'Cloud and delta')]
```

Here is the data hall from [lay out a data hall](../../howto/floor-plan.md), revision A
against revision B, the hall with one mistake for each check: a busway beside a cable ladder,
a perforated tile in a hot aisle, a battery cabinet swapped into the MDA row, a zone
distribution area and a cabinet moved 300 mm off the tile lines. The 22 problem markers the
checks add are one change:

![Revision A of the data hall plan against revision B: the busway, perforated tile, battery cabinet, zone distribution area and check markers in red, the moved cabinet's old place in blue](../images/compare-hall.svg)

## Switch each change on and off

In the [hall comparison PDF](../files/compare-hall.pdf), the layer panel of Acrobat,
Bluebeam, Foxit or PDF-XChange lists *Changes*, then each change by number, status and name,
with *Old (blue)*, *New (red)* and *Cloud and delta* under it. Hide a change to read the
drawing without it, or hide every *Old* to see revision B marked up. The unchanged content
keeps its original layers under *Unchanged*, so the grid or the labels can go too. The SVG
opens in Inkscape with the same layers ([drawing layers](2026-12-08-drawing-layers.md) has
the details):

```pycon
>>> from ictdesigntools.draw import to_svg
>>> from ictdesigntools.draw.pdf import pdf_file
>>> 'inkscape:label="2 · added · AL14"' in to_svg(d)
True
>>> b"/OCProperties" in pdf_file(d)
True
```

## When the layout moves: diagrams

A schematic or network diagram lays itself out from its content, so one new switch moves
every switch after it, and a literal overlay of the two revisions lights up nearly everything.
This is the campus from [draw a logical network diagram](../../howto/network.md), with its
three problems fixed (ACC-B3 dual-homed at 10G, ACC-A2's trunk carrying the voice VLAN) and a
switch, ACC-A3, added:

![The campus network compared as drawn: most switches and links in both blue and red, because the layout moved them](../images/compare-campus-overlay.svg)

With `moves=True`, the comparison uses what the model knows. A part whose `Meta` kind and data
are the same in both revisions, and whose shapes look the same wherever they are, only
*moved*: a switch the layout shifted, a link it rerouted. Shapes that belong to nothing and
moved together by one distance, such as the notes, moved too. Moves are numbered last, drawn
in gray where they are now, and their old and new places wait on a hidden *Moved only* layer.
A part that moved *and* changed has its old shapes moved to where it is now, so only the
difference shows:

```pycon
>>> from ictdesigntools.draw import Group, Meta, translate
>>> def switch(name, x, ratio):
...     body = (Rect(0, 0, 20, 8, stroke="#000"), Text(10, 4, name, 2), Text(10, 11, ratio, 1.5))
...     return Group(body, translate(x, 0), meta=Meta.of(name, "switch", tier="access"))
>>> rev_a = Drawing().add(switch("ACC-A1", 0, "2.4:1"), switch("ACC-A2", 30, "2.4:1"))
>>> rev_b = Drawing().add(
...     switch("ACC-A3", 0, "2.4:1"), switch("ACC-A1", 30, "2.4:1"), switch("ACC-A2", 60, "1.2:1")
... )
>>> diff = compare(rev_a, rev_b, moves=True)
>>> print(diff.summary())
3 changes: 1 added, 0 removed, 1 changed, 1 moved; 0 shapes unchanged.
1. Added: switch ACC-A3 (layer 0)
2. Changed: switch ACC-A2 (layer 0)
3. Moved: switch ACC-A1 (layer 0)
>>> [(p.shape.text, c.offset) for c in diff.changes[1:2] for p in c.old]
[('2.4:1', (30.0, 0.0))]
```

The campus again, with the moves told apart: the new switch and its links, the uplink ratios
that changed because ACC-B3 now has two, the fixed VLANs, and the notes that went with the
problems. The [campus comparison PDF](../files/compare-campus.pdf) has *Moved only* to switch
on:

![The campus network compared with moves told apart: only the new switch, its links, the changed ratios and labels and the removed problem notes are colored](../images/compare-campus.svg)

Plans, elevations and sections are compared as drawn, without `moves`: there a part's place
is the design, and a cabinet that moved 300 mm is exactly what a reviewer wants to see.

## Other approaches, and when to use them

- **Pixel overlay.** What Bluebeam's *Overlay Pages* does, and the only choice for a PDF the
  library didn't make. `raster_overlay(old, new)` takes two images of the same size (Pillow
  images or files) and colors ink only in the old one blue, only in the new one red, and ink
  in both gray. It can't name a change, group one, or tell a move from an edit.
- **SVG tree diffs.** Tools that match SVG elements by id and tag work on markup, and see
  formatting and attribute order as changes unless they normalize first. Comparing the model
  skips that: nothing is written before it's compared.
- **Boolean geometry.** CAD compare tools can also compute the area that changed (the
  symmetric difference of two outlines). It isn't here yet; the clouds and the old and new
  outlines carry most of the meaning, and it would need a geometry library.

## Learn more

- [`draw.diff` reference](../../reference/draw/diff.md): `compare`, `DrawingDiff`, `Change`,
  `overlay` and `raster_overlay`.
- [Drawing layers](2026-12-08-drawing-layers.md): the layer model each change is written on.
- [Lay out a data hall](../../howto/floor-plan.md) and
  [draw a logical network diagram](../../howto/network.md): the drawings compared here.
- `examples/blog/visual_diff.py` draws every image and PDF in this post.
