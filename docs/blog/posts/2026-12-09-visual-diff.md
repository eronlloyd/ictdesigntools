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
2 changes: 1 added, 0 removed, 0 changed, 1 moved; 2 shapes unchanged.
1. Moved: AK14 (layer 0), 300 mm right
2. Added: AL14 (layer 0)
```

A label with no id of its own goes with the part it sits on, and so does a detail drawn on
the part's layer inside it (a cabinet's front edge), so AK14's name moved with AK14 and
AL14's came with AL14. AK14 kept its shapes, so it *moved*: one move takes every shape of it
onto the new revision's, and the comparison says how far (more on moves below). A part that went and another that came in its place are one
change, *replaced*. Shapes that belong to nothing and aren't text, such as a check's problem
markers, are one change for each kind on each layer, clouded wherever they are.

## The comparison is a drawing

`diff.drawing()` draws it: what is unchanged in light gray, the old revision's shapes in
blue, the new one's in red, a revision cloud and a numbered delta around each change, and a
key listing them. A part that moved gets an amber cloud and an arrow from where it was to
where it is, with how far it went and how it turned. It is an ordinary `Drawing`, so it goes
to SVG, PDF, DXF or PNG like any other, and each change is a layer, with its old and new
sides as sublayers:

```pycon
>>> d = diff.drawing()
>>> [(n.name, n.label) for top in d.layer_tree() for n in top.walk() if "changes" in n.name]
[('changes', 'Changes'), ('changes/01', '1 · moved · AK14'), ('changes/01/old', 'Old (blue)'), ('changes/01/new', 'New (red)'), ('changes/01/labels', 'Markup'), ('changes/02', '2 · added · AL14'), ('changes/02/new', 'New (red)'), ('changes/02/labels', 'Markup')]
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
with *Old (blue)*, *New (red)* and *Markup* (its cloud, delta and any arrow) under it. Hide a change to read the
drawing without it, or hide every *Old* to see revision B marked up. The unchanged content
keeps its original layers under *Unchanged*, so the grid or the labels can go too. The
[SVG](../images/compare-hall.svg){download} opens in Inkscape with the same layers ([drawing layers](2026-12-08-drawing-layers.md) has
the details):

```pycon
>>> from ictdesigntools.draw import to_svg
>>> from ictdesigntools.draw.pdf import pdf_file
>>> 'inkscape:label="2 · added · AL14"' in to_svg(d)
True
>>> b"/OCProperties" in pdf_file(d)
True
```

## Moves, turns and relocations

A part that keeps its shapes but sits somewhere else is still the same part, and a reviewer
wants to know where it went. For each part that changed, every pair of its old and new
shapes that look alike proposes the moves, turns and scalings that would take one onto the
other (a rectangle from each of its corners, text along its baseline); the one that lands
the most shapes wins, with the fewest turns on a tie. If it lands them all, the part
*moved*, *rotated* or *scaled*, and the change carries a `Motion`:

```pycon
>>> m = diff.changes[0].motion
>>> m.dx_mm, m.rotate_deg, m.describe()
(300.0, 0.0, '300 mm right')
>>> from ictdesigntools.draw.diff import Motion
>>> Motion(9000, 2270, 180).describe()
'9 m right, 2.27 m down; rotated 180°'
```

Cabinets on a floor plan are named for their grid position, so a cabinet moved to another
row comes back under a new name. A part that went and one that came, named by their titles,
whose shapes (all but the text that names them) one motion lands on each other, are one
part *relocated*. Here cabinet C02 moves across the aisle to row D, where it is turned to
face row D's way and renamed D02:

```pycon
>>> from ictdesigntools.draw import Group, Line, rotate, translate
>>> def cabinet(name, x, y, turn=0):
...     """A 600 x 1200 mm cabinet, its front edge heavy, its name on it."""
...     shapes = (
...         Rect(0, 0, 600, 1200, stroke="#000"),
...         Line(0, 1200, 600, 1200, width=20),
...         Text(300, 600, name, 150),
...     )
...     return Group(shapes, translate(x, y) @ rotate(turn, 300, 600), title=name)
>>> rev_a = Drawing(units="mm").add(
...     cabinet("C01", 0, 0), cabinet("C02", 600, 0), cabinet("D01", 0, 3000, 180)
... )
>>> rev_b = Drawing(units="mm").add(
...     cabinet("C01", 0, 0), cabinet("D01", 0, 3000, 180), cabinet("D02", 600, 3000, 180)
... )
>>> print(compare(rev_a, rev_b).summary())
1 change: 0 added, 0 removed, 0 changed, 1 moved; 6 shapes unchanged.
1. Moved and rotated: C02 to D02 (layer 0), 3 m down; rotated 180°
```

The same on the whole data hall, where cabinet AO14 of row C moves to the end of row D and
its clearances come along (`relocation()` in `examples/blog/visual_diff.py`), reads
*Moved and rotated: AO14 to BD17 (equipment), 9 m right, 2.27 m down; rotated 180°*:

![A cabinet moved from row C to the end of row D, its old place in blue, its new place in red, and a dashed arrow between them labeled 9 m right, 2.27 m down, rotated 180°](../images/compare-relocation.svg)

A part that moved *and* changed (a cabinet that moved and gained a problem marker) says so:
*Moved, with changes*. Parts with a `Meta` id are never relocated to another id: an id says
who a part is, so a new id is a new part.

## When the layout moves: diagrams

A schematic or network diagram lays itself out from its content, so one new switch moves
every switch after it, and a literal overlay of the two revisions lights up nearly everything.
This is the campus from [draw a logical network diagram](../../howto/network.md), with its
three problems fixed (ACC-B3 dual-homed at 10G, ACC-A2's trunk carrying the voice VLAN) and a
switch, ACC-A3, added:

![The campus network compared as drawn: most switches and links in both blue and red, because the layout moved them](../images/compare-campus-overlay.svg)

With `moves=True`, the comparison uses what the model knows. A part whose `Meta` kind and data
are the same in both revisions, and whose shapes look the same wherever they are, only
*moved*: a switch the layout shifted, a link it rerouted (*reshaped*). Shapes that belong to nothing and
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
3. Moved: switch ACC-A1 (layer 0), 30 mm right
>>> [(p.shape.text, c.offset) for c in diff.changes[1:2] for p in c.old]
[('2.4:1', (30.0, 0.0))]
```

The campus again, with the moves told apart: the new switch and its links, the uplink ratios
that changed because ACC-B3 now has two, the fixed VLANs, and the notes that went with the
problems. The [campus comparison PDF](../files/compare-campus.pdf) has *Moved only* to switch
on, and so does its [SVG](../images/compare-campus.svg){download} in Inkscape:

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
- **Shape matching under turns and scales.** CAD compare tools and image methods (moment
  invariants) can tell a shape from its turned or scaled copy. Here every part that kept its
  shapes is fitted with one least-squares move, turn and uniform scale, which is exact for
  drawings the library makes; a mirror isn't fitted yet.
- **Boolean geometry.** CAD compare tools can also compute the area that changed (the
  symmetric difference of two outlines). It isn't here yet; the clouds and the old and new
  outlines carry most of the meaning, and it would need a geometry library.

## Learn more

- [`draw.diff` reference](../../reference/draw/diff.md): `compare`, `DrawingDiff`, `Change`,
  `overlay` and `raster_overlay`.
- [Drawing layers](2026-12-08-drawing-layers.md): the layer model each change is written on.
- [Store each issue of a drawing](2026-12-09-storing-drawings.md): save revisions with a
  content hash and compare them from their files.
- [Lay out a data hall](../../howto/floor-plan.md) and
  [draw a logical network diagram](../../howto/network.md): the drawings compared here.
- `examples/blog/visual_diff.py` draws every image and PDF in this post.
