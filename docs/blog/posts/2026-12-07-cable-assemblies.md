---
date: 2026-12-07T15:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: cable-assemblies
tags:
  - cabling
---

# New feature: cable assemblies, modeled the way NetBox models cables

Patch cords, trunks and breakouts are the parts every structured cabling design is built from,
and the parts most often specified wrong: the wrong polish on one end, pins where there should
be none, a trunk whose polarity crosses the fibers twice.
[`cabling.assemblies`](../../reference/cabling/assemblies.md) describes an assembly completely,
from the connectors on each end to which fiber meets which, and draws it, so it can be checked,
ordered and documented from one description.

<!-- more -->

## What an assembly is

An `Assembly` is a cable type with something on each end. The library models it the way
[NetBox](https://netboxlabs.com/docs/netbox/models/dcim/cable/) models a cable, so a design
moves into NetBox without translation:

- **A cable type**, with NetBox's names: `smf-os2`, `mmf-om4`, `cat6a`.
- **A profile**, after NetBox's cable profiles: how many connectors are on each end, and how
  many positions (lanes, such as fibers or pairs) each has. `trunk-2c1p` is a duplex LC cord:
  two single-fiber connectors at each end. `breakout-1c8p-8c1p` is an MPO-8 fanned out to
  eight single-fiber connectors.
- **Two ends**, each a connector from the library's connector data, with its polish (PC, UPC
  or APC) and, for MPO and MMC, its pins.
- **A polarity**, by the TIA-568 connectivity types: `A` straight through, `B` reversed, `C`
  pairs flipped.
- **A length**, and legs for a breakout.

## The generic assemblies

The library comes with generic assemblies for the common cases, each with its source:

```pycon
>>> from ictdesigntools.cabling.assemblies import assemblies, assembly
>>> for slug, a in assemblies().items():
...     print(f"{slug:26} {a.profile.slug:20} {a.type}")
lc-lc-duplex-om4-2m        trunk-2c1p           mmf-om4
lc-lc-duplex-os2-3m        trunk-2c1p           smf-os2
sn-sn-os2-2m               single-1c2p          smf-os2
mpo12-trunk-om4-15m        single-1c12p         mmf-om4
mpo8-lc-breakout-os2-5m    breakout-1c8p-8c1p   smf-os2
cat6a-8p8c-3m              single-1c1p          cat6a
```

## Which fiber meets which

`lanes()` maps every lane on end A to its lane on end B, as `(connector, position)`, the same
way NetBox traces a path through a cable. An MPO-12 trunk of polarity type B reverses the
fibers, so position 1 meets position 12:

```pycon
>>> trunk = assembly("mpo12-trunk-om4-15m")
>>> trunk.end_label("A"), trunk.polarity, trunk.profile.lanes
('1 × MPO-12/PC/unpinned', 'B', 12)
>>> [(lane.a, lane.b) for lane in trunk.lanes()][:3]
[((1, 1), (1, 12)), ((1, 2), (1, 11)), ((1, 3), (1, 10))]
```

A breakout sends each position of the MPO to its own connector:

```pycon
>>> breakout = assembly("mpo8-lc-breakout-os2-5m")
>>> breakout.end_label("A"), breakout.end_label("B"), breakout.legs.leg_length_m
('1 × MPO-8/APC/pinned', '8 × LC/UPC', 0.5)
>>> [(lane.a, lane.b) for lane in breakout.lanes()][:3]
[((1, 1), (1, 1)), ((1, 2), (2, 1)), ((1, 3), (3, 1))]
```

The lane maps are what [`cabling.polarity`](../../reference/cabling/polarity.md) and
[`Channel.polarity()`](../../reference/cabling/channels.md) trace through a whole channel of
trunks, cassettes and cords, to show that transmit meets receive at the far end.

## Spec sheets and bills of materials

`spec()` gives the rows of a spec sheet, and `bom()` counts assemblies into the lines of a bill
of materials:

```pycon
>>> from ictdesigntools.cabling.assemblies import bom, spec
>>> for field, value in spec(breakout):
...     print(f"{field}: {value}")
Name: MPO-8 to 8 × LC breakout OS2, 5 m
Cable type: smf-os2
Profile: breakout-1c8p-8c1p (8 lanes)
End A: 1 × MPO-8/APC/pinned
End B: 8 × LC/UPC
Length: 5 m
Polarity: Type A (TIA-568)
Legs: 0.5 m
>>> for line in bom([breakout, breakout, assembly("lc-lc-duplex-os2-3m")]):
...     print(line[:3])
(2, 'MPO-8 to 8 × LC breakout OS2, 5 m', 'smf-os2')
(1, 'LC-LC duplex OS2, 3 m', 'smf-os2')
```

## Part numbers

An assembly's part number encodes every field, and parses back into the assembly. Read
`MPO8AM-8LCU-OS2-5M-A-L0.5` left to right: one MPO-8 with an APC polish, pinned (`MPO8AM`);
eight LCs with a UPC polish (`8LCU`); OS2 fiber, 5 m, polarity type A, and half-meter legs:

```pycon
>>> from ictdesigntools.cabling import catalogue
>>> catalogue.part_number(breakout)
'MPO8AM-8LCU-OS2-5M-A-L0.5'
>>> made = catalogue.from_part_number("MPO8AM-8LCU-OS2-5M-A-L0.5")
>>> made.name, made.profile.slug
('MPO-8/APC/pinned to 8 × LC/UPC breakout, OS2, 5 m', 'breakout-1c8p-8c1p')
```

That is what lets a list of part numbers become a whole catalog: the
[catalog how-to](../../howto/catalogue.md) builds one in Python, and
[`ictutils`](2026-12-07-ictutils.md#check-and-build-a-cable-assembly-catalog) checks and
builds one from the command line.

## Drawings

`assembly_drawing()` draws an assembly with the drawing engine, using the same connector
components that patch panels and rack elevations use. By default the plugs are drawn in
detail at 1:1, with each end's mating face enlarged below, and the lane map underneath. The
cable takes its jacket color from TIA-598: yellow for single-mode, aqua for OM4.

```pycon
>>> from ictdesigntools.cabling.assemblies import assembly_drawing
>>> drawing = assembly_drawing(breakout)
>>> drawing.title, drawing.units
('MPO-8 to 8 × LC breakout OS2, 5 m', 'mm')
```

![An MPO-8 to eight LC breakout assembly, 5 m long, with detailed plugs, the furcation and its legs, and its end faces enlarged](../images/breakout.svg)

An MPO-12 trunk, with the type B lane map under it:

![An MPO-12 OM4 trunk, 15 m, in aqua, with both MPO end faces and its twelve lanes reversed end to end](../images/mpo-trunk.svg)

A duplex LC cord, in detail and with `detail="simple"`, which draws plain bodies for a
schematic or a small sheet:

![An LC duplex OS2 patch cord, 3 m, with detailed LC plugs](../images/duplex-cord.svg)

![The same LC duplex cord drawn simply, with plain plug bodies and port footprints](../images/cord-simple.svg)

The drawings come from
[`examples/blog/assemblies.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/blog/assemblies.py)
and
[`examples/blog/milestones.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/blog/milestones.py).
Every drawing goes to SVG, PDF or DXF, as the [drawing engine](2026-12-05-0-3-drawing-engine.md)
post shows.

## Where assemblies go next

Assemblies are the first part of the [0.4 Connections](2026-12-07-0-4-progress-connections.md)
milestone. A [channel](../../reference/cabling/channels.md) strings them together with
adapters and cassettes from one equipment port to another, and checks that they mate and that
the loss budget closes, as the [tutorial](../../intro/tutorial01.md) shows. On the
[roadmap](../../roadmap.md) are NetBox payloads for them (#41), and drawings of channels with
their joins and scaled lengths (#62).

## Learn more

- [`cabling.assemblies` reference](../../reference/cabling/assemblies.md): `Assembly`,
  `Profile`, `End`, `Legs`, `lanes()`, `spec()`, `bom()` and `assembly_drawing()`.
- [`assemblies.toml`](../../reference/data/assemblies.md): the generic assemblies and their
  sources; [`connectors.toml`](../../reference/data/connectors.md) and
  [`plugs.toml`](../../reference/data/plugs.md): the connectors and plug drawings.
- [Generate a cable assembly catalog](../../howto/catalogue.md): part numbers, spec sheets,
  channel kits and a PDF.
- [`ictutils`](2026-12-07-ictutils.md): check and build a catalog from the command line.
- [`cabling.polarity`](../../reference/cabling/polarity.md) and
  [`cabling.channels`](../../reference/cabling/channels.md): what the lane maps feed.
- [Tutorial: a point-to-point fiber link](../../intro/tutorial01.md): assemblies in a channel,
  budgeted end to end.
