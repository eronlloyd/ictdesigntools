---
date: 2026-12-09T20:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: storing-drawings
tags:
  - draw
---

# New feature: store each issue of a drawing and compare it later

A [visual diff](2026-12-09-visual-diff.md) needs two drawings. While a project is open, both
can be drawn again from the design, but a drawing issued for construction last spring must
be compared as it was issued, not as today's library would draw it. `draw.store` saves a
drawing's model, every shape, group, component, style, layer and `Meta`, as canonical JSON
with a revision and a content hash, and loads it back exactly, so `compare` can read two
issued revisions straight from their files.

<!-- more -->

## Save a revision, load it back

`save` writes a drawing and its `Revision` (a name, the date it was issued, by whom, a note
and the hash of the revision before it) to a `.json` file, or to an `.svg` that carries the
model inside it. `load` reads either back:

```pycon
>>> import tempfile
>>> from pathlib import Path
>>> from ictdesigntools.draw import Drawing, Rect
>>> from ictdesigntools.draw.store import Revision, content_hash, load, save
>>> def hall(ak14_x_mm):
...     return Drawing(title="Hall", units="mm").add(
...         Rect(0, 0, 600, 1200, stroke="#000", title="AJ14"),
...         Rect(ak14_x_mm, 0, 600, 1200, stroke="#000", title="AK14"),
...     )
>>> folder = Path(tempfile.mkdtemp())
>>> a = save(hall(600), folder / "hall-A.json", Revision("A", issued="2026-12-01", by="EL"))
>>> rev_a = load(a)
>>> rev_a.revision.name, rev_a.revision.issued, rev_a.hash == content_hash(hall(600))
('A', '2026-12-01', True)
>>> rev_a.drawing.items == hall(600).items
True
```

The file is plain JSON with a header and the drawing. Fields left at their defaults are left
out, and a component placed many times is written once and placed by name:

```json
{
  "drawing": {
    "items": [
      {"h": 1200, "stroke": "#000", "title": "AJ14", "type": "Rect", "w": 600, "x": 0, "y": 0},
      {"h": 1200, "stroke": "#000", "title": "AK14", "type": "Rect", "w": 600, "x": 600, "y": 0}
    ],
    "title": "Hall", "view": [0, 0, 100, 100]
  },
  "format": "ictdesigntools.drawing",
  "hash": "sha256:…",
  "library": "0.3.2",
  "revision": {"by": "EL", "issued": "2026-12-01", "name": "A"},
  "schema": 1
}
```

## The same drawing, the same hash

The JSON is canonical: keys sorted, numbers rounded to a millionth of a drawing unit. The
same drawing always gives the same bytes, so its SHA-256 identifies it. A document system can
tell an unchanged drawing without opening it, and a revision names the one before it in its
`parent`, which makes the issues of a drawing a chain that can be checked:

```pycon
>>> content_hash(hall(600)) == content_hash(hall(600.0000001))
True
>>> content_hash(hall(600)) == content_hash(hall(3000))
False
>>> b = save(
...     hall(3000),
...     folder / "hall-B.svg",
...     Revision("B", issued="2026-12-09", note="AK14 to the end of the row", parent=rev_a.hash),
... )
>>> load(b).revision.parent == rev_a.hash
True
```

The hash covers the drawing only, not the revision or the library version, so reissuing an
unchanged drawing under a new revision name gives the same hash. A file whose drawing no
longer matches its hash is refused when it is read.

## Compare two stored revisions

`compare` takes paths as well as drawings, and `DrawingDiff.log()` gives the comparison as
plain data, ready to file with a transmittal or to write as JSON next to the drawings:

```pycon
>>> from ictdesigntools.draw.diff import compare
>>> diff = compare(a, b)
>>> print(diff.summary())
1 change: 0 added, 0 removed, 0 changed, 1 moved; 1 shape unchanged.
1. Moved: AK14 (layer 0), 2.4 m right
>>> log = diff.log()
>>> log["old"] == rev_a.hash, log["totals"]["moved"]
(True, 1)
>>> change = log["changes"][0]
>>> change["parts"], change["motion"]["description"]
(['title:AK14'], '2.4 m right')
```

## Try it with the data hall

Download two stored issues of the [data hall](../../howto/floor-plan.md):
[revision A](../files/hall-rev-A.json){download} as JSON, and
[revision C](../files/hall-rev-C.svg){download} as an SVG that opens in any browser or in
Inkscape and carries its model inside. In revision C a cabinet of row C moved to the end of
row D, the [relocation](2026-12-09-visual-diff.md#moves-turns-and-relocations) of the visual
diff post. [The change log between them](../files/hall-A-to-C.json){download} is what
`log()` gives. `compare` reads the two files as they are:

```pycon
>>> rev_c = load("docs/blog/files/hall-rev-C.svg")
>>> rev_c.revision.note, rev_c.revision.parent == load("docs/blog/files/hall-rev-A.json").hash
('Cabinet moved to the end of row D', True)
>>> print(compare("docs/blog/files/hall-rev-A.json", "docs/blog/files/hall-rev-C.svg").summary())
1 change: 0 added, 0 removed, 0 changed, 1 moved; 1452 shapes unchanged.
1. Moved and rotated: AO14 to BD17 (equipment), 9 m right, 2.27 m down; rotated 180°
```

## Models inside SVGs

An `.svg` written by `save` is the drawing as anyone sees it, with the model in a
`<metadata id="ictdesigntools-model">` element that browsers and Inkscape ignore. An issued
SVG can then be compared shape by shape years later, not only as a picture, and a reviewer
who only has the SVG still has everything `compare` needs.

## Schemas

`schema` is the version of the layout of `drawing`. When the model changes, the schema goes
up and a migration in `draw.store.MIGRATIONS` brings older files forward as they are read; a
file of a newer schema than the library knows is refused, with the version of the library
that wrote it, rather than read wrong.

## Learn more

- [`draw.store` reference](../../reference/draw/store.md): `save`, `load`, `dumps`, `loads`,
  `Revision`, `Stored`, `content_hash` and `svg_with_model`.
- [Compare two revisions of a drawing](2026-12-09-visual-diff.md): what `compare` and
  `DrawingDiff` do with two stored revisions.
- [Drawing layers](2026-12-08-drawing-layers.md): the layers a stored drawing keeps, in order.
- `examples/blog/storing_drawings.py` writes the stored revisions and the change log.
