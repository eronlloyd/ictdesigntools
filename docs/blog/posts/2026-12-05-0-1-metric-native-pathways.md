---
date: 2026-12-05T09:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-1-metric-native-pathways
tags:
  - pathways
---

# 0.1: metric-native pathway calculations

`ictdesigntools` started life as the calculation engine behind the
[ICT Design Tools](https://ictdesign.tools) website: conduit fill, cable tray, pulling tension,
duct banks and microtrenches. Version 0.1 is the milestone where that engine became a library
in its own right, one you can import, test and build on, with metric units throughout and
typed inputs instead of web form strings.

<!-- more -->

!!! note "About the examples"

    Every code block in this post is a Python session that runs as a test each time the
    documentation is built, so the output you see is what the library returns today. The API
    has grown since 0.1, so a few names may differ from the 0.1 release itself.

## Objectives

The website's calculators had grown up around the web form: they parsed URL strings, rounded
values for display in inches, and mixed presentation with engineering. Version 0.1 set out to
separate the two:

- **Metric first.** Work in millimeters, square millimeters, meters, kilograms per meter and
  newtons, and treat imperial units as a translation layer for input and display.
- **Units in every name.** `od_mm`, `weight_kg_per_m` and `length_m` say what they hold, so
  values in different units can't be mixed up silently. The
  [units and naming](../../topics/units.md) guide explains the convention.
- **Typed, validated inputs.** Dataclasses check their own values when they're created, so an
  invalid input fails at the point where it's made, wherever it comes from.
- **No runtime dependencies.** The core uses only the Python standard library.

## What's in it

The 0.0.1 release reserved the name on PyPI with the pathway modules lifted from the website.
Version 0.1 rebuilt their API:

| Module | What it does |
| --- | --- |
| `units` | Exact conversion factors between metric and imperial units |
| [`pathways.sizes`](../../reference/pathways/sizes.md) | Conduit trade sizes keyed by metric designator |
| [`pathways.conduit`](../../reference/pathways/conduit.md) | Conduit fill to NEC Chapter 9, with loose cables or subducts |
| [`pathways.tray`](../../reference/pathways/tray.md) | Cable tray fill and load |
| [`pathways.pull`](../../reference/pathways/pull.md) | Pulling tension through straights and bends |
| [`pathways.ductbank`](../../reference/pathways/ductbank.md) | Duct bank layouts with rebar and concrete quantities |
| [`pathways.microtrench`](../../reference/pathways/microtrench.md) | Microtrench sections and quantities |
| [`network.subnet`](../../reference/network/subnet.md) | IPv4 and IPv6 subnet calculations |

## Sample code

### Units

Conversions use the exact factors from their definitions, such as 1 in = 25.4 mm and
1 lbf = 4.448 221 615 260 5 N:

```pycon
>>> from ictdesigntools import units
>>> units.in_to_mm(1)
25.4
>>> round(units.ft_to_m(328), 2), round(units.lbf_to_n(600))
(99.97, 2669)
```

Conduit sizes are metric designators, the way the NEC's own tables give them. Metric
designator 27 is trade size 1:

```pycon
>>> from ictdesigntools.pathways.sizes import TRADE_SIZES
>>> TRADE_SIZES[27].trade, TRADE_SIZES[53].trade
('1', '2')
```

### Size a conduit

Twelve Category 6A cables and two outside plant fiber cables need to share an EMT conduit.
Start with metric designator 41 (trade size 1-1/2):

```pycon
>>> from ictdesigntools.cabling.cables import CableLine
>>> from ictdesigntools.pathways import conduit
>>> cables = [CableLine.of("cat6a", 12), CableLine.of("fiber-osp", 2)]
>>> fill = conduit.calculate("emt", 41, cables)
>>> fill.conduit_label, fill.trade_size, round(fill.conduit_area_mm2)
('EMT', '1-1/2', 1314)
>>> round(fill.occupied_area_mm2), round(fill.fill_pct, 1), fill.limit_pct, fill.passes
(720, 54.8, 40.0, False)
```

The cables take up 54.8% of the conduit's area, and NEC Chapter 9, Table 1 allows 40% for
three or more cables. The result already knows the smallest EMT size that passes:

```pycon
>>> fill.min_size, TRADE_SIZES[fill.min_size].trade
(53, '2')
>>> bigger = conduit.calculate("emt", fill.min_size, cables)
>>> round(bigger.fill_pct, 1), bigger.passes, round(bigger.remaining_area_mm2)
(33.3, True, 146)
```

Trade size 2 passes at 33.3%, with 146 mm² to spare before it reaches the limit.

### Errors that say what's wrong

Invalid values fail when they're created, with a message that says what to fix:

```pycon
>>> CableLine.of("cat6a", 0)
Traceback (most recent call last):
    ...
ictdesigntools.cabling.cables.FillError: Cable count must be between 1 and 1000.
>>> conduit.calculate("emt", 30, cables)
Traceback (most recent call last):
    ...
ictdesigntools.cabling.cables.FillError: “30” is not a supported metric designator.
```

## Graphical results

Version 0.1 had no drawing output of its own yet: the website drew its diagrams. The
[`geometry.packing`](../../reference/geometry/packing.md) module it shipped is what places the
cables, though, and with the drawing engine that arrived in
[0.3](2026-12-05-0-3-drawing-engine.md) the library now draws the same conduit sizing in a few
lines:

![Twelve Cat 6A and two fiber cables packed in 1-1/2 EMT, over the 40% limit at 54.8%, and in 2 EMT, which passes at 33.3%](../images/conduit-fill.svg)

The image is drawn by `conduit_fill()` in
[`examples/blog/milestones.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/blog/milestones.py),
from the same cables as the session above.

## What's next

With the calculations metric and typed, the next step was the data behind them. The cable
sizes, tray load classes and burial depths were still typed into Python files.
[Version 0.2](2026-12-05-0-2-cited-reference-data.md) moved them into cited data files. See the
[roadmap](../../roadmap.md) for where the library is going.
