---
date: 2026-12-10T21:00:00
authors:
  - eronlloyd
categories:
  - Research
slug: h100-su-drawing-set
tags:
  - draw
  - spaces
  - network
  - schematic
---

# A Division 27 drawing set for one DGX H100 scalable unit, from one model

Can a library that models ICT designs produce the drawings a contractor builds from? Not a
plan here and a diagram there, but a set: a cover sheet with a sheet index, general notes,
plans, enlarged plans, elevations, sections, single lines and schedules, every sheet at a
standard scale inside a border with a title block, numbered and paginated, the way a
Division 27 package is issued. To find out, we drew one for the smallest useful AI cluster
there is: one NVIDIA DGX H100 scalable unit (SU) in a fictional colocation hall. The
[23-sheet PDF](../files/h100-su-division-27.pdf) is generated in about five seconds by one
script, and every number on it comes from the same model.

<!-- more -->

The project is invented: the building, the colocation provider, the tenant and the MEP sizing
are made up for the example and marked so on every sheet. The SU is not. It follows NVIDIA's
[DGX SuperPOD data center design guide for DGX H100](https://docs.nvidia.com/dgx-superpod/design-guides/dgx-superpod-data-center-design-h100/latest/planning.html)
and [reference architecture](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/components.html),
and its fiber cabling follows Corning's
[H100 Cabling Guide](https://www.corning.com/data-center/worldwide/en/home/knowledge-center/ai-architecture-cabling-guide.html)
(AEN185, February 2026) down to the part numbers: OM4 fiber with 800G-2xSR4 twin-port OSFP
optics, MTP APC connectors and Type-B polarity, point-to-point bundled jumpers from the DGX
systems to the leaves, and structured trunks between EDGE8 housings for the leaf-spine links
that cross between racks.

## What the set needed that the library didn't have

The library already drew the pieces: [floor plans](2026-12-07-data-hall-design.md), row
elevations and sections, rack elevations, [single line diagrams](2026-12-08-schematics.md)
and a [bonding riser](2026-12-09-bonding.md). What it lacked was the sheet they sit on, which
[issue #55](https://github.com/eronlloyd/ictdesigntools/issues/55) asked for. The new
[`draw.sheets`](../../reference/draw/sheets.md) module adds:

- **Paper**: ISO A, ANSI and ARCH sizes, with an ISO 5457-style border and zone references.
- **Standard scales only**: `1:50`, `1/8" = 1'-0"` or `NTS`. Anything else is refused, and
  `fit_scale` finds the largest standard scale that fits a box.
- **Views** that fold a drawing onto the sheet at its scale. Each shape keeps the look its own
  drawing gave it and is converted to sheet millimeters, so a plan drawn at full size prints
  at 1:25 with the right line weights. Views can be cropped for enlarged plans, and their text
  can be made annotative so labels stay legible at 1:100.
- **A title block** down the right edge in the order of the National CAD Standard's Uniform
  Drawing System: designer, RCDD and PE stamp zones, project, a revision block filled from
  [`draw.store`](2026-12-09-storing-drawings.md) revisions, the issue, management fields,
  sheet title and sheet number, and "sheet n of N".
- **UDS sheet numbers** (`T-101`, `T-601`), with the set ordered by discipline and number. A
  cover sheet carries the sheet index.
- **Tables** for schedules that split across columns or sheets, and notes and legend blocks.
- **Checks** for what would print wrong: sheet numbers that are malformed, repeated or out of
  order, views that don't fit at their scale, and text or lines too small to print.

```pycon
>>> from ictdesigntools.draw.sheets import fit_scale, parse_number, scale
>>> scale("1:25").paper(4800)  # one 6-rack row of 800 mm racks, on paper
192.0
>>> fit_scale(42000, 30000, 600, 560).label
'1:75'
>>> parse_number("T-604").type_name
'Schedules and diagrams'
```

## The SU, in numbers the drawings share

The design guide sizes an SU at 32 DGX H100, four to a rack. One position goes to the Unified
Fabric Manager (UFM), which leaves 31 systems in eight 800 × 1200 mm, 48U racks, beside two
network racks, a management rack and a storage rack. The compute fabric comes from
[`network.rail`](../../reference/network/rail.md), which is already checked against NVIDIA's
published counts:

```pycon
>>> from ictdesigntools.network.rail import fabric_counts, superpod
>>> c = fabric_counts(superpod("dgx-h100", nodes=31))
>>> c.leaves, c.spines, c.node_links, c.spine_links
(8, 4, 252, 256)
>>> c.modules, c.lit_fibers
(508, 4064)
```

Those 252 node links and 256 leaf-spine links are Table 18 of the design guide. They drive
the fabric single line (T-601), the fiber runs (T-602), the fiber cable schedule (T-612) and
the transceiver count on the materials schedule (T-613).

## Following the Corning guide

Corning's guide splits a SuperPOD's compute fabric into three levels, and for each it says
which of its six cabling scenarios fits and which parts to use. The set follows it level by
level, and sheet T-502 records how:

- **Level A, DGX to leaf.** The fabric is rail optimized: each DGX H100's eight NDR ports go
  one to each rail's leaf. The leaves sit in the same rows as the DGX systems, so the guide's
  advice is point-to-point (Scenario 1). Each compute rack sends one 32-leg OM4 bundled jumper
  (`G-BND32-E9E9Q-PN000-xxxF`) to each network rack. Legs 1 to 16 carry its four systems'
  rails, legs 17 to 24 their storage and in-band ports, and 25 to 32 are spares. Rail r of a
  rack's p-th system lands on leaf r, port 4(n − 1) + p, as in the guide's Figure 13, so a
  rail's 32 node links fill its leaf's ports 1 to 32.
- **Level B, leaf to spine.** The guide recommends structured cabling here (Scenario 2). The
  64 links within each network rack are short jumpers. The 128 that cross between the
  racks run on eight 144-fiber trunks (`GE2E2E4QPNDDUxxxF`), 16 links each with two spare
  legs, between `EDGE8-CP32-V3` panels in an `EDGE8-04U` housing at each end. That is the
  guide's arithmetic of two trunks per leaf, and it lets a second SU join the spines by adding
  trunks rather than recabling.
- **Level C, spine to core**, doesn't arise: one SU has no core.

The optics are the guide's Table 8, use case A: `MMA4Z00-NS-FLT` (flat top) in the DGX and
`MMA4Z00-NS` in the switches, 50 m reach on OM4. The lengths are not estimated. Each cable is
a route through the modeled pathways from
[`spaces.routes`](../../reference/spaces/routes.md), plus 3 m of slack. The longest
InfiniBand route is 17 m, well inside the 50 m reach. Bundles are then ordered as Corning sells
them, in 5 m steps from 10 m, and the length in feet goes into the part number:

![Sheet T-502: the fiber connectivity details after Corning's guide, with the cabling levels and their scenarios, the transceivers, the leg map of a typical Level A bundle and notes on port mapping and polarity](../images/h100-su-t-502.svg)

## The sheets

| Sheets | What they show |
| --- | --- |
| T-000, T-001 | Cover sheet with the sheet index, key plan and project summary; general notes, design basis with a source for every value, symbols, abbreviations and the Division 27 specification sections |
| T-101 to T-131 | Overall plan with the BICSI 002 support spaces; the SU cage enlarged at 1:25; pathways with cable routes; setting out; the meet-me room, building TR and colocation MDA enlarged |
| T-201, T-202, T-301 | Row elevations front and rear, with runway, ladder, busway and containment at their levels; a section across the contained hot aisle |
| T-401, T-402 | Compute, network and management rack elevations at 1:10; the compute rack in plan, side, front and rear with its clearances |
| T-501, T-502 | TIA-607 bonding riser; fiber connectivity details after Corning's guide |
| T-601 to T-604 | Compute fabric and fiber single lines; telecom backbone and power single lines |
| T-611 to T-613 | Rack and equipment schedules, the fiber cable schedule with Corning part numbers, and the cabling materials schedule by specification section |
| E-101, M-101 | Electrical and mechanical coordination plans with their basis of design |

The enlarged plan of the cage is the floor plan of the
[data hall guide](../../howto/floor-plan.md), cropped and placed at 1:25. Its section and
elevation marks point at the sheets that draw them:

![Sheet T-102: the SU-1 cage enlarged at 1:25, with two rows of six racks across a contained hot aisle, section and elevation marks, sheet notes, legend and the title block down the right edge](../images/h100-su-t-102.svg)

The rack elevations follow the design guide's placement. The DGX H100s start at RU 3 (the
lowest position a server lift reaches), two low, a 3U gap, then two above. The compute-fabric
switches mount at the rear, and there are two 0U rack PDUs at the back with the third near the
top:

![Sheet T-401: compute, network and management rack elevations at 1:10, front and rear](../images/h100-su-t-401.svg)

The power single line is drawn for coordination, since the colocation provider's engineer
owns it. It shows the design guide's enhanced N+1 scheme: three discrete UPS, one for each
path, and one 415 V three-phase 32 A circuit from each path to every compute rack. Each circuit
carries 21.8 kW, so any two of the three carry the rack's 40.8 kW:

![Sheet T-604: power single line from the utility and generator through three UPS and remote power panels to the rack PDUs](../images/h100-su-t-604.svg)

The materials schedule lists every part by its specification section, with Corning's and
NVIDIA's part numbers as the basis of design:

![Sheet T-613: the cabling materials schedule, bundled jumpers, trunks, jumpers, EDGE8 housings, panels and modules, copper, pathways, bonding, labels, testing and the owner's transceivers, each with its part number and quantity](../images/h100-su-t-613.svg)

## What the checks caught

Building the set was mostly a matter of answering the checks. The first draft placed the
rack elevations at 1:50, and 657 labels on that sheet would have printed smaller than
1.8 mm. The row elevations at 1:25 overflowed their boxes. The layout checks found a building
TR with no space cabling it, and racks in the meet-me room that were off the tile grid and
under no pathway. Each problem became a change to the model, and the script now ends with
both lists empty. The drawings did not need touching, because they are generated from the
model.

## What it isn't

It's an example, not a design. The colocation building, its MEP sizing (fan walls by
`spaces.capacity.modules` at N+1, UPS ratings) and the support space sizes are invented. The
switch weights and draws marked "verify" in the data come from data sheets as commonly
published. The Corning part numbers follow the patterns in the guide's tables, with the
length filled in, and the OS2 backbone trunk is not in the guide, so it's left to Corning to
configure: confirm them all with Corning before ordering. The title block and border follow the NCS and ISO layouts as #55 describes them
and still need checking against the published texts. Some labels still crowd each other at
the end of a row, and the PNG renderer's font is not the PDF's. The PDF is the sheet of record.

## Learn more

- [Put drawings on sheets as a construction set](../../howto/drawing-sets.md): the how-to
  guide.
- [`draw.sheets`](../../reference/draw/sheets.md): the reference.
- [`examples/sheets/h100_su.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/sheets/h100_su.py):
  the whole set, ready to copy.
- [Plan the fiber for a GPU cluster fabric](../../howto/ai-fabric.md): every DGX SuperPOD
  generation's fabric, checked against NVIDIA's tables.
- [The 23-sheet PDF](../files/h100-su-division-27.pdf), with every layer switchable in the
  viewer.
