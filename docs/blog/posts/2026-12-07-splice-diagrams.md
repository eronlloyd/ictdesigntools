---
date: 2026-12-07T13:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: splice-diagrams
tags:
  - cabling
  - draw
---

# New feature: splice diagrams from code

Every fiber network ends up documented as splice diagrams: which fiber meets which, in which
tray of which closure. They're the drawings a splicer works from in the field and the record an
operator maintains for decades, yet nobody has standardized how they look.
[`cabling.splices`](../../reference/cabling/splices.md) now builds them from code, following a
proposed standard for splice diagrams, and checks the plan before anything is drawn.

<!-- more -->

## Why a standard for splice diagrams

Standards cover nearly everything about a fiber cable except the drawing of its splices. TIA-598
sets the color code, TIA-606 the labels, TIA-568.3 the performance and testing. How a splice
diagram is laid out is left to each engineer, operator and software tool. In [*You were making
fiber splice diagrams
wrong*](https://splice.me/blog/you-were-making-fiber-splice-diagrams-wrong/), Vasiliy Grodetskiy
of Splice.me proposes filling that gap with ANSI/TIA-599, an *Optical Fiber Splice Diagram
Representation Standard*. It's a proposal, not an adopted standard, but its rules are sound
enough to follow either way.

The proposal names the problems it fixes:

- **No common layout.** Practices differ between operators, engineering firms and software,
  which hurts readability, interoperability and maintenance over a network's life.
- **Cables on every side.** Cables drawn along the top and bottom as well as the sides force
  splices through right-angle bends into a grid of crossings no one can trace.
- **Clutter between the cables.** Trays, splitters and notes drawn in the middle get in the
  way of the splices themselves.
- **Congested bedsheets.** A network's sheets crammed onto one drawing, in no particular
  order, hide its size and shape.

Its rules are simple. A sheet has a centered title block (rule 4.1); cables and equipment
stand in two upright columns, A on the left and B on the right, never along the top or
bottom (4.2, 4.3); nothing but splices goes between the columns, so splitters stand in a
column like cables (4.4); each splice leaves and meets a face level and bends at most twice
(4.5); the title block, fiber rows and gaps all share one pitch (4.6); and color names are
printed in black and white, with splices colored by where they go, never in the fiber color
code (4.7). A bedsheet puts portrait A4 or Letter sheets on a grid that reads from the top
left, where the network's central unit goes, with room to breathe (5.1 to 5.4).

## Plan the splices

A `SplicePlan` holds the cables and equipment on each side of a closure, and the splices
between them. Here, closure SC-12 sits on a 24-fiber feeder, F1. Its first twelve fibers
carry on to the next closure in F2. Fiber 13 feeds a 1×8 splitter, and the splitter's
outputs serve the distribution cable D1:

```pycon
>>> from ictdesigntools.cabling.splices import FiberCable, SplicePlan, Splitter
>>> f1, d1 = FiberCable("F1", 24), FiberCable("D1", 12)
>>> f2, sp1 = FiberCable("F2", 24), Splitter("SP1", 8)
>>> sc12 = SplicePlan([f1, d1], [f2, sp1], name="SC-12 splice closure")
>>> sc12.join(f1, 1, f2, 1, count=12)
>>> sc12.join(f1, 13, sp1, sp1.input())
>>> sc12.join(d1, 1, sp1, sp1.output(1), count=8)
```

`join()` splices a run of fibers in order and fills the splice trays as it goes, twelve to a
tray unless the plan says otherwise. A fiber knows its buffer tube and colors from the
TIA-598 code:

```pycon
>>> from ictdesigntools.cabling.splices import strand
>>> s = strand(f1, 13)
>>> s.tube, s.tube_color, s.color
(2, 'Orange', 'Blue')
```

## Check it, and list the splices

`check()` finds what would go wrong in the field: a fiber spliced twice, a fiber a cable
doesn't have, a tray over capacity, a splice on the wrong side. This plan is clean, and
`schedule()` lists its 21 splices, one row each, ready for a table or a CSV file:

```pycon
>>> from ictdesigntools.cabling.splices import check, schedule
>>> check(sc12)
[]
>>> for row in schedule(sc12)[11:14]:
...     print(row)
(1, 12, 'F1', '1 Blue', 12, 'Aqua', 'F2', '1 Blue', 12, 'Aqua', 'fusion')
(2, 1, 'F1', '2 Orange', 13, 'Blue', 'SP1', '', 'IN', 'Blue', 'fusion')
(2, 2, 'D1', '1 Blue', 1, 'Blue', 'SP1', '', 'OUT 1', 'Blue', 'fusion')
```

Each row gives the tray and slot, then the A side's cable, tube, fiber and color, then the
B side's, and the kind of splice. Splice fiber 13 a second time by mistake and the check
says so:

```pycon
>>> from copy import deepcopy
>>> wrong = deepcopy(sc12)
>>> wrong.join(f1, 13, f2, 13)
>>> check(wrong)
['F1 fiber 13 is spliced twice (trays 2 and 2).']
```

## Draw the sheet

`splice_diagram()` draws the plan as a sheet. Nothing is placed by hand: the columns, rows
and splice paths all come from the plan.

```pycon
>>> from ictdesigntools.cabling.splices import splice_diagram
>>> sheet = splice_diagram(sc12)
>>> sheet.title, sheet.units
('SC-12 splice closure', 'mm')
```

![Splice diagram of closure SC-12: F1 and D1 on the left, F2 and the 1×8 splitter SP1 on the right, with 21 splices between them](../images/splice-sheet.svg)

Each rule of the proposal shows up in the drawing:

| Rule | In the drawing |
| --- | --- |
| 4.1 Title block | The plan's name and its count of splices and trays, centered on top |
| 4.2, 4.3 Two upright columns | F1 and D1 on the left, F2 and SP1 on the right; nothing along the top or bottom |
| 4.4 Only splices between | Tray and slot (`1·01`) are written on the A face, and the splitter stands in the B column with its input and outputs in place of tubes |
| 4.5 Two bends at most | Each splice runs level from its face, crosses once, and meets the other face level |
| 4.6 One pitch | The title block, every fiber row and the gap between cables are the same height, 4 mm |
| 4.7 Colors | Tube and fiber colors are written as names in black on white; splices are colored by the pair of items they join: F1 to F2 in blue, F1 to SP1 in red, D1 to SP1 in green |

With `to_svg(interactive=True)`, each splice carries its fibers as data, so hovering one on
a web page lights up its whole path from fiber to fiber.

## A bedsheet, and a PDF

A network has many closures. `bedsheet()` puts their sheets on portrait pages in a grid, read
from the top left, where the central unit goes first. Here SC-12, nearer the central office,
comes before SC-13 downstream on F2:

```pycon
>>> from ictdesigntools.cabling.splices import bedsheet
>>> d2, d3 = FiberCable("D2", 12), FiberCable("D3", 12)
>>> sc13 = SplicePlan([f2], [d2, d3], name="SC-13 splice closure")
>>> sc13.join(f2, 1, d2, 1, count=6)
>>> sc13.join(f2, 7, d3, 1, count=6)
>>> network = bedsheet([sc12, sc13], page="Letter", title="Feeder F1: splice diagrams")
>>> [round(v, 1) for v in network.view]
[-10.0, -10.0, 461.8, 311.4]
```

![A bedsheet with the sheets for closures SC-12 and SC-13 side by side on Letter pages, under one title](../images/splice-bedsheet.svg)

The same drawing goes to PDF with the `pdf` extra (`pip install ictdesigntools[pdf]`).
`pdf_pages()` prints each drawing at 1:1 on a page of its own size, so each sheet keeps its
Letter-size page, as vector graphics that stay sharp at any zoom:

```pycon
>>> from ictdesigntools.draw.pdf import pdf_pages
>>> pdf = pdf_pages([network], title="Feeder F1: splice diagrams")
>>> pdf[:8]
b'%PDF-1.4'
```

Download the result: [splice-diagrams.pdf](../files/splice-diagrams.pdf). The sheets and the PDF
in this post are drawn by
[`examples/blog/splice_diagrams.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/blog/splice_diagrams.py),
from the same plans as the sessions above.

## Learn more

- [`cabling.splices` reference](../../reference/cabling/splices.md): `FiberCable`,
  `Splitter`, `SplicePlan`, `check`, `schedule`, `schedule_csv`, `splice_diagram` and
  `bedsheet`.
- [`fiber_colors.toml`](../../reference/data/fiber_colors.md): the TIA-598 fiber and tube
  color code the plans use.
- [`draw.pdf` reference](../../reference/draw/pdf.md) and the
  [drawing engine](2026-12-05-0-3-drawing-engine.md) post: how the sheets become SVG, PDF
  and DXF.
- [Cable assemblies](2026-12-07-cable-assemblies.md): the patch cords, trunks and breakouts
  at the other end of the fibers, and the [0.4 progress update](2026-12-07-0-4-progress-connections.md)
  they're part of.
- [Introducing TRACE](2026-12-10-trace.md): the same discipline taken to racks and
  interconnects, with a record behind the drawings that programs can check.
- The proposal itself:
  [*You were making fiber splice diagrams wrong*](https://splice.me/blog/you-were-making-fiber-splice-diagrams-wrong/)
  on the Splice.me blog.
