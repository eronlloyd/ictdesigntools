# Put drawings on sheets as a construction set

A plan, an elevation and a single line drawn by the library are drawings at full size. A
contractor builds from sheets: each drawing at a standard scale on a sheet of a standard size,
with a border, a title block, the revision it was issued at, a sheet number and an index that
lists every sheet. This recipe makes such a set with
[`draw.sheets`](../reference/draw/sheets.md). The worked example is a Division 27 set for one
NVIDIA DGX H100 scalable unit,
[`examples/sheets/h100_su.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/sheets/h100_su.py),
which the [blog post](../blog/posts/2026-12-10-h100-su-drawing-set.md) walks through.

## Paper, scales and sheet numbers

`PAPER` has the ISO A sizes, ANSI A to E and the ARCH sizes, landscape, each with its border.
A view is drawn at a standard scale only: `scale` reads one, and refuses anything else.
`fit_scale` finds the largest one at which a drawing fits a box on the sheet:

```pycon
>>> from ictdesigntools.draw.sheets import PAPER, fit_scale, scale
>>> PAPER["ARCH D"].width_mm, PAPER["ARCH D"].height_mm
(914.4, 609.6)
>>> scale("1:50").paper(19200)
384.0
>>> scale('1/8" = 1\'-0"').ratio
96.0
>>> fit_scale(19200, 13200, 600, 500).label
'1:50'
>>> scale("1:33")
Traceback (most recent call last):
...
ictdesigntools.draw.sheets.SheetError: '1:33' isn't a standard scale; use one of 1:1, 1:2, 1:5, 1:10, 1:20, 1:25, 1:50, 1:75, 1:100, 1:200, 1:250, 1:500, 1:1000, FULL SIZE, 6" = 1'-0", 3" = 1'-0", 1-1/2" = 1'-0", 1" = 1'-0", 3/4" = 1'-0", 1/2" = 1'-0", 3/8" = 1'-0", 1/4" = 1'-0", 3/16" = 1'-0", 1/8" = 1'-0", 3/32" = 1'-0", 1/16" = 1'-0", 1" = 20'-0", 1" = 30'-0", 1" = 40'-0", 1" = 50'-0", 1" = 100'-0" or NTS.
```

Sheets are numbered as the National CAD Standard's Uniform Drawing System numbers them: a
discipline designator, a sheet type digit and a sequence. `parse_number` takes one apart, and
the set is ordered by discipline, then by number:

```pycon
>>> from ictdesigntools.draw.sheets import parse_number, sheet_number
>>> sheet_number("T", 4, 1)
'T-401'
>>> parse_number("T-601").type_name
'Schedules and diagrams'
```

## A sheet set

A `Project` says what every title block says. A `Sheet` holds `View`s, each a drawing placed in
a box on the sheet at a scale, with its notes and legend. The `SheetSet` puts the sheets on one
paper size with the set's revisions, adds a cover sheet with the sheet index, and draws every
page:

```python
from ictdesigntools.draw import Drawing, Rect, Text
from ictdesigntools.draw.sheets import Project, Sheet, SheetSet, View
from ictdesigntools.draw.store import Revision

plan = Drawing().add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
    Text(9600, 6600, "Data hall 1", 400),
)
project = Project(
    "Example data center",
    "P-001",
    firm="Example Design Group",
    date="2026-12-10",
    drawn="CDG",
    checked="EL",
)
ss = SheetSet(
    project,
    [],
    "ARCH D",
    [
        Revision("A", "2026-12-01", note="Issued for review"),
        Revision("0", "2026-12-10", note="Issued for construction"),
    ],
)
box = ss.split(notes=True)[0]  # the drawing area, less the sheet notes column
ss.sheets.append(
    Sheet(
        "T-101",
        "Floor plan",
        [View(plan, box, "1:50", "Floor plan", "1")],
        notes=["Dimensions are in millimeters."],
    )
)
pages = ss.pages()  # cover, sheet index and T-101, each a Drawing of the whole sheet
print([p.title for p in pages])
```

Each page is a drawing in millimeters the size of the paper, so `svg_file`, `png_file` and
`pdf_file` write it as any other drawing, and `ss.pdf()` writes the whole set as one PDF, a
page a sheet at its paper size, with the layers of every page switchable in the viewer.

A view folds its drawing onto the sheet: every shape is moved and scaled into sheet
millimeters and keeps the look its own drawing gave it (line widths, dimension text, named
styles), with lines no thinner than the set's `min_line_mm`. `crop` shows part of a drawing,
for an enlarged plan, clipped at the crop's edges: SVG, PDF and PNG clip the page's shapes
as they are, so a shape cut by the edge keeps its title and `Meta`, and a label is cut where it
crosses; DXF has no clip, so it cuts lines and outlines there and keeps other shapes whole when
their anchor is inside. `min_text_mm` makes the view's text annotative, set at that size when it
would print smaller.

## Text on the sheets

Every output sets text in DejaVu Sans, an open font that comes with the library: the SVG names
it first, the PDF embeds it and the PNG draws with it, so a label fitted with
[`draw.text`](../reference/draw/text.md) fits in each of them. A newline starts a new line,
`line_spacing` times the size below, and `valign` places the lines from the point given: by the
top of the capitals (`top`), the middle (`middle`, the default), the last baseline (`bottom`)
or the first (`baseline`):

```pycon
>>> from ictdesigntools.draw import Text
>>> from ictdesigntools.draw.text import has_glyph, text_height, text_width
>>> note = Text(150, 20, "Fill trays to 50 %\nat most", 2.5, anchor="start", valign="top")
>>> round(text_width(note.text, note.size), 2), round(text_height(note.text, note.size), 2)
(21.09, 4.82)
>>> has_glyph("⌀")
True
```

## Checking the set

`check` finds what would be wrong on paper: a sheet number that isn't a UDS number, repeated
or out of order, a view that doesn't fit its box at its scale, and text or lines too small to
print:

```pycon
>>> from ictdesigntools.draw import Drawing, Rect, Text
>>> from ictdesigntools.draw.sheets import Project, Sheet, SheetSet, View
>>> plan = Drawing().add(
...     Rect(0, 0, 19200, 13200, stroke="#000", width=50.0), Text(9600, 6600, "Data hall 1", 400)
... )
>>> ss = SheetSet(
...     Project("Example"),
...     [Sheet("T-101", "Plan", [View(plan, (50, 50, 200, 200), "1:50", "Plan", "1")])],
... )
>>> for p in ss.check():
...     print(p.sheet, p.kind, p.message)
T-101 scale Plan at 1:50 is 384 × 264 mm, more than its 200 × 188 mm box.
```

## Learn more

- [`draw.sheets`](../reference/draw/sheets.md): every class and function.
- [Lay out a data hall](floor-plan.md) and [coordinate it in height](hall-views.md): the
  plans, elevations and sections the example set places.
- [Draw a single line diagram](schematics.md): the diagrams on its T-600 sheets.
