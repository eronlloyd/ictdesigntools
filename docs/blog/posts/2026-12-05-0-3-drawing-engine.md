---
date: 2026-12-05T18:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-3-drawing-engine
tags:
  - draw
---

# 0.3: one drawing engine for every tool

Engineers check a design by looking at it. Version 0.3 gave the library a drawing engine of
its own: describe a drawing once, in real units, and write it out as SVG for the web, PDF for
a submittal or DXF for CAD. The 0.3.1 release that followed made those drawings themeable and
interactive in the browser.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today.

## Objectives

- **Describe once, write many ways.** A drawing is a list of shapes in millimeters. SVG
  output needs only the standard library; PDF (ReportLab) and DXF (ezdxf) are optional extras.
- **Draw like CAD.** Parts drawn once and placed many times, linear dimensions, hatches and
  layers, so a DXF opens in CAD as blocks and native dimensions, not loose lines.
- **Style in one place.** Shapes take their look from named styles, so a theme can restyle a
  whole drawing for a dark page or for print.
- **Interactive without a framework.** A page can make a drawing's parts hoverable and
  selectable with a small script shipped in the package, under a strict
  Content-Security-Policy.

## What's in it

| Part | What it does |
| --- | --- |
| Shapes | `Rect`, `Circle`, `Ring`, `Polygon`, `Polyline`, `Arc`, `Line` with arrowheads, `Text`, `Dim` and `Earth` |
| Structure | `Group` with affine `Transform`s; `Component` drawn once and placed with `Use` |
| Style | Named `Style`s with `theme` overrides, CAD `Hatch`es and layers |
| Output | `to_svg` and `svg_file`; [`draw.pdf`](../../reference/draw/pdf.md) and [`draw.dxf`](../../reference/draw/dxf.md) as the `[pdf]` and `[dxf]` extras |
| Text | [`draw.text`](../../reference/draw/text.md) estimates Helvetica widths to fit, truncate and wrap labels |
| Layout | Grids, stacks, EIA/ECA-310 rack units and outlines around circles |
| Interaction (0.3.1) | `Meta` ids on parts, `to_svg(classes=True)` for CSS themes, and `to_svg(interactive=True)` with `interactive_script()` |

The same release added typical micro cables from published data sheets to the microtrench
module, with a jetting fill check for each MicroDuct.

## Sample code

### A part drawn once, placed many times

A `Component` is drawn in its own coordinates and placed with `Use`. SVG writes it once in
`<defs>`:

```pycon
>>> from ictdesigntools.draw import Component, Drawing, Rect, Use, to_svg, translate
>>> jack = Component("jack", (Rect(0, 0, 11.7, 9.5, rx=0.8, fill="#1f2933"),))
>>> row = Drawing(title="Six jacks")
>>> row = row.add(*(Use(jack, translate(15.5 * i, 0)) for i in range(6)))
>>> svg = to_svg(row.fit(2))
>>> svg.count("<use"), svg.count('id="c-jack"')
(6, 1)
>>> [round(v, 1) for v in row.bounds()]
[0.0, 0.0, 89.2, 9.5]
```

DXF output, with the `dxf` extra, makes the same component a CAD block and places it six
times:

```pycon
>>> from ictdesigntools.draw.dxf import to_dxf
>>> dxf = to_dxf(row)
>>> dxf.count(b"\nINSERT\n"), b"\njack\n" in dxf
(6, True)
```

### Labels that fit

`draw.text` estimates how wide a label will be, so a drawing can shrink or shorten it to fit
its box without a browser to measure it:

```pycon
>>> from ictdesigntools.draw import fit_size, truncate
>>> round(fit_size("Main distribution area", 4.0, 30.0), 2)
3.14
>>> truncate("Main distribution area", 4.0, 30.0)
'Main distributi…'
```

### Parts a page can select

`Meta` marks what a shape is. With `interactive=True`, the SVG carries it as `data-`
attributes that the shipped script turns into hover, focus and a `draw:select` event:

```pycon
>>> from ictdesigntools.draw import Meta
>>> rack = Rect(0, 0, 600, 1000, meta=Meta(id="A01", kind="rack", data=(("u_height", "42"),)))
>>> live = to_svg(Drawing(title="Rack A01").add(rack).fit(5), interactive=True)
>>> 'data-id="A01"' in live, 'data-kind="rack"' in live, 'data-u-height="42"' in live
(True, True, True)
```

## Graphical results

A 1U, 24-port patch panel, with the jack drawn once as a component and placed 24 times. It's
the same idea as the six jacks above, with styles, labels and a dimension:

![A 24-port 1U patch panel, 482.6 mm wide, with two groups of twelve jacks numbered 1 to 24](../images/patch-panel.svg)

<!-- fmt:off -->
```python
from pathlib import Path

from ictdesigntools.draw import (Component, Dim, Drawing, Rect, Style, Text, Use, svg_file,
                                translate)

--8<-- "examples/blog/milestones.py:panel"

Path("patch-panel.svg").write_bytes(svg_file(patch_panel()))
```
<!-- fmt:on -->

Every drawing in the library now goes through this engine; the [drawing engine
reference](../../reference/draw/index.md) lists every shape and output, and the [drawing
engine](2026-12-07-drawing-engine.md) post tours what it can do since, from network topologies
to routed cables. The [splice
diagrams](2026-12-07-splice-diagrams.md) and [cable assemblies](2026-12-07-cable-assemblies.md)
posts show what it draws today. Here is a cable assembly drawn with detailed plugs, from the
[0.4 work in progress](2026-12-07-0-4-progress-connections.md):

![An MPO-8 to eight LC breakout assembly, 5 m long, with its end faces enlarged](../images/breakout.svg)

## What's next

With pathways, data and drawings in place, the next milestone connects things: cable
assemblies, channels, cross-connects and the spaces they run through. Follow it in the
[0.4 progress update](2026-12-07-0-4-progress-connections.md) and on the
[roadmap](../../roadmap.md).
