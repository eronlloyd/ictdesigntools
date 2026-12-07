---
date: 2026-12-05T12:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-2-cited-reference-data
tags:
  - data
  - pathways
---

# 0.2: cited reference data and safer pulls

A design tool is only as good as the numbers inside it. Version 0.2 moved every product and
reference value out of the Python code and into data files where each row names the standard
or data sheet it came from. It also taught the pulling calculations to check the two limits
that most often damage a cable in practice: sidewall pressure and bend radius.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. A few names may differ from the 0.2
    release itself.

## Objectives

- **Cite every value.** Keep reference data as TOML files in the package, one per product
  family or published table, written as published with the unit in each key, and with a
  `source` on every row. A change to the data is reviewed like a change to the code. The
  [reference data and citations](../../topics/data.md) guide explains how.
- **Check the whole pull.** Pulling tension alone isn't enough. A cable pulled tight around a
  small bend can be crushed by sidewall bearing pressure, or bent tighter than its least
  radius, well before the tension reaches its limit.
- **Cover more of the outside plant.** Add the burial depths, tray load classes and
  microtrench cover requirements that a designer looks up for every project.

## What's in it

| Area | Added in 0.2 |
| --- | --- |
| Data | [`ictdesigntools.data`](../../reference/data/index.md): TOML files for cables, NEMA VE 1 tray load classes, burial depths and Dura-Line products, read with `data.rows()`, which refuses a row without a source |
| Pulling | Bends with a radius, checked for sidewall bearing pressure and the cables' least bend radius; tray rollers and sheaves |
| Tray | Load at the support span from a NEMA VE 1 load class or a manufacturer's rating |
| Duct banks | Burial depth requirements from NEC Table 300.5, and a list of spare conduits |
| Microtrenches | Cover requirements from published city standards, and MicroDuct jetting fill checks |

## Sample code

### Data with its source

A data file, here [`cables.toml`](../../reference/data/cables.md), keeps the values as the
source publishes them, in inches and pounds here, and
cites where they came from:

```pycon
>>> from ictdesigntools import data
>>> row = next(r for r in data.rows("cables", "cable") if r["slug"] == "cat6a")
>>> row["od_in"], row["weight_lb_per_ft"], row["max_tension_lbf"]
(0.3, 0.04, 25)
>>> row["source"]
"Typical of manufacturers' data sheets; pulling limit ANSI/TIA-568"
```

The module that reads the file converts the values to metric once, when it loads:

```pycon
>>> from ictdesigntools.cabling.cables import CABLE_TYPES
>>> cat6a = CABLE_TYPES["cat6a"]
>>> round(cat6a.od_mm, 2), round(cat6a.weight_kg_per_m, 4), round(cat6a.max_tension_n)
(7.62, 0.0595, 111)
```

### Pull a fiber cable through a duct run

[`pathways.pull`](../../reference/pathways/pull.md) works a pull section by section. A 240 m
duct run has two 90° sweeps of 0.3 m radius. The cable is an outside plant loose tube
fiber cable in a 27 mm duct:

```pycon
>>> from ictdesigntools.cabling.cables import CableLine
>>> from ictdesigntools.pathways import pull
>>> run = pull.Run(
...     (
...         pull.Section.straight(120),
...         pull.Section.bend(90, radius_m=0.3),
...         pull.Section.straight(80),
...         pull.Section.bend(90, radius_m=0.3),
...         pull.Section.straight(40),
...     )
... )
>>> fiber = [CableLine.of("fiber-osp", 1)]
>>> p = pull.pull("Fiber", fiber, 27.0, run)
>>> round(p.forward_tension_n), round(p.backward_tension_n), p.direction
(135, 95, 'feed at B, pull out at A')
```

Tension grows with every meter and multiplies at every bend, so where the bends are decides
which end to feed from. Feeding at B, the end nearer the bends, finishes at 95 N instead of
135 N. Either is far below the cable's 2700 N rating, so tension isn't what governs this pull:

```pycon
>>> round(p.pct, 1), p.governing, p.passes_all
(3.5, 'bend radius', True)
```

The bend radius does. The cable may be pulled around nothing tighter than 158 mm, and the
0.3 m sweeps use 53% of that allowance. Tighten the sweeps to 0.15 m and the pull fails, even
though the tension falls:

```pycon
>>> sweep = pull.Section.bend(90, radius_m=0.15)
>>> tight = pull.Run(tuple(sweep if s.kind == pull.BEND else s for s in run.sections))
>>> t = pull.pull("Fiber", fiber, 27.0, tight)
>>> [round(b.radius_pct) for b in t.bend_checks()], t.passes_all
([105, 105], False)
```

### Tray load at a longer span

In [`pathways.tray`](../../reference/pathways/tray.md), a NEMA VE 1 load class
([`nema_ve1.toml`](../../reference/data/nema_ve1.md)) rates a tray at its own span. Supported
farther apart, the tray carries less, in proportion to the square of the spans:

```pycon
>>> from ictdesigntools.pathways import tray
>>> c = tray.LOAD_CLASSES["12A"]
>>> round(c.span_m, 2), round(c.load_kg_per_m, 1)
(3.66, 74.4)
>>> round(tray.rating_at_span(c.load_kg_per_m, c.span_m, 4.5), 1)
49.2
```

### Burial depths with their basis

[`pathways.ductbank`](../../reference/pathways/ductbank.md) reads them from
[`depth.toml`](../../reference/data/depth.md):

```pycon
>>> from ictdesigntools.pathways import ductbank
>>> for key, req in ductbank.DEPTH_REQUIREMENTS.items():
...     print(f"{key}: {req.min_depth_mm:.0f} mm")
nec-rmc: 152 mm
nec-nonmetallic: 457 mm
nec-roadway: 610 mm
owner: 610 mm
```

Each requirement carries a `source`, such as "NEC Table 300.5, column 3", so a report can say
why a depth was chosen.

## Graphical results

The tension along the run, pulled from each end, shows why the direction matters: each sweep
multiplies the tension it receives, so the long straight should come before the bends, not
after them.

![Tension along the 240 m run: fed in at A, it rises to 135 N, jumping at each sweep; fed in at B, it finishes at 95 N](../images/pull-tension.svg)

The chart is drawn by `pull_tension()` in
[`examples/blog/milestones.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/blog/milestones.py)
with the drawing engine from [0.3](2026-12-05-0-3-drawing-engine.md).

## What's next

Every tool on the website draws something: a conduit cross-section, a tray, a duct bank. Each
one had its own SVG code. [Version 0.3](2026-12-05-0-3-drawing-engine.md) replaced them with
one drawing engine in the library. See the [roadmap](../../roadmap.md) for the rest of the
plan.
