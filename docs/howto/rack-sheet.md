# Draw a TRACE rack sheet

A rack sheet answers one question about a set of racks: what is cabled in them, and where does
it leave? [`cabling.racksheet`](../reference/cabling/racksheet.md) draws it from a
[TRACE record](../standards/trace-format.md), to the rules of
[TRACE 1.0](../standards/trace.md) (sections 7 to 11): plain equipment with port banks, a
gutter beside each rack and a bus over the row, every connection on a track of its own, colored
by plane, dashed by media and weighted by strand class, and a net flag wherever a connection
leaves the sheet.

This guide uses the sample record from the
[TRACE introduction](../blog/posts/2026-12-10-trace.md):
[row-a.trace.json](../blog/files/row-a.trace.json), two racks of a storage row with a leaf
switch, a storage server, a patch panel in each rack and an MPO trunk between them.

## Draw the sheet

```pycon
>>> from ictdesigntools.cabling import trace
>>> from ictdesigntools.cabling.racksheet import rack_sheet, turns
>>> doc = trace.load("row-a.trace.json")
>>> sheet = rack_sheet(doc, ["AD02", "AD03"], scale="1:10")
>>> sheet.drawing.desc
'3 routed connections and 0 net flags on 2 racks, front and rear, at 1:10.'
>>> sheet.problems
[]
>>> {i: turns(route) for i, route in sheet.routes.items()}
{0: 4, 1: 2, 2: 2}
```

Racks are named by their identifiers, with or without their space (`AD02` for `1DC.AD02`); with
none, the sheet shows every rack in the record. Each face's racks stand side by side, the front
on the left and the rear on the right. The two cords stay within their racks (stub, gutter,
stub: 2 turns) and the trunk runs between the racks over the bus (4 turns), as rule G-1
allows.

![The rack sheet of racks AD02 and AD03, front and rear](../blog/images/trace-rack-sheet.svg)

The sheet is drawn in millimeters at full size, with its text, tracks and line weights sized to
print at the scale you name: text 2.5 mm high and tracks 1.5 mm apart on paper (`text_mm` and
`pitch_mm`). Its notes say what departs from the TRACE defaults.

## Read what it checks

`sheet.problems` lists what the drawing breaks, each by its TRACE rule: a line over equipment
it doesn't end on (C-1), a route over its turn budget (G-1), and a stub with no free lane in
its device (G-2). Stubs leave a device on lanes of their own, so a 1U device has room for
three at 1:10; a connection that finds none isn't drawn and is reported, and a larger scale
gives it room. `sheet.details` names the devices whose ports are closer together than the
track pitch, which need a port-patch detail sheet (V-2):

```pycon
>>> sheet.details
['PP-A', 'PP-B']
```

## Flags where a connection leaves the sheet

Draw one rack, and the trunk to the other rack ends in a net flag at each end on the sheet,
naming the far port and the connection (rules F-1 and F-2), both from the record's TIA-606
identifiers:

```pycon
>>> one = rack_sheet(doc, "AD02")
>>> one.flags[0].to, one.flags[0].label
('1DC.AD03-42:MPO1', 'AD02-42:MPO1 / AD03-42:MPO1')
```

A connection from one face to the other gets a flag at each end too.

## Options

- `faces=("front",)` draws one face.
- `bus="bottom"` puts the bus under the racks, for underfloor pathway.
- A record whose `gutters` is `"plane"` takes each connection's gutter from its plane
  instead of its far end (rule C-5), and the sheet notes it.
- `crossings="break"` breaks the lower line where two cross, instead of casing the upper in
  white; use it for DXF, which has no casing (rule G-4).

## Put it on a sheet with its schedule

The sheet's `table()` is its patching schedule (rule S-4), and `schedule_csv()` the same as CSV.
Place both on a construction sheet with [`draw.sheets`](../reference/draw/sheets.md), at the
sheet's scale:

```python
from pathlib import Path

from ictdesigntools.cabling import trace
from ictdesigntools.cabling.racksheet import rack_sheet
from ictdesigntools.draw.sheets import Project, Sheet, SheetSet, View

doc = trace.load("row-a.trace.json")
sheet = rack_sheet(doc, ["AD02", "AD03"], scale="1:10")
view = View(
    sheet.drawing, (60, 20, 640, 330), scale=sheet.scale, title="Racks AD02 and AD03", number="1"
)
rack_set = SheetSet(
    Project("Row A storage"),
    [
        Sheet("T-201", "Rack sheet, row A", views=[view], tables=[(sheet.table(), 60, 380)]),
    ],
    paper="ARCH D",
    cover=False,
)
assert rack_set.check() == []
Path("row-a-rack-sheet.pdf").write_bytes(rack_set.pdf())
Path("row-a-schedule.csv").write_text(sheet.schedule_csv())
```

The PDF needs `ictdesigntools[pdf]`. For DXF, draw the sheet with `crossings="break"` and write
it with [`draw.dxf`](../reference/draw/dxf.md).
