---
date: 2026-12-11T18:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-4-connections
tags:
  - cabling
  - spaces
---

# 0.4: connections, from port to port

Version 0.4 is where the library stops calculating parts one at a time and starts modeling a
design end to end. That means the cable assemblies, the channel they make from one equipment
port to another, the racks and data halls they run through, and the copper beside them. Each
of these can be checked, labeled, drawn and handed to NetBox. The
[progress update](2026-12-07-0-4-progress-connections.md) showed it halfway. This post covers
the finished release.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Install the release with
    `pip install ictdesigntools==0.4.0`.

## Objectives

- **Model connections the way NetBox does.** Cable assemblies carry NetBox cable profiles,
  cables join ports, and racks, devices and port templates use NetBox's field names. A design
  moves into NetBox without translation.
- **Check a whole channel.** From one equipment port to the other, the library checks that
  every plug fits the next part, that polarity comes out right, and that the loss and return
  loss budgets close.
- **Name everything once.** TIA-606 identifiers for spaces, racks, panels, ports, cables and
  cords, so a badge, a net flag, a schedule row and a NetBox label always agree.
- **Draw it to a standard.** [TRACE](../../standards/trace.md), the library's standard for
  documenting rack connections, defines a record that the drawings and schedules are made
  from.

## What's in it

| Area | What it does |
| --- | --- |
| Assemblies and channels | [`cabling.assemblies`](../../reference/cabling/assemblies.md) from a catalog, [`cabling.channels`](../../reference/cabling/channels.md) port to port with joins from [`parts.joins`](../../reference/parts/joins.md), drawn to scale with coils |
| Polarity | [`cabling.polarity`](../../reference/cabling/polarity.md): TIA-568.3 methods A, B and universal, keyed adapters, pins and polish, checked end to end |
| Identifiers | [`identifiers`](../../reference/identifiers.md): ANSI/TIA-606 names that parse back to what they name |
| TRACE | [`cabling.trace`](../../reference/cabling/trace.md): the record as TOML or JSON with a JSON Schema, its checks, the patching schedule and path traces; [`cabling.racksheet`](../../reference/cabling/racksheet.md): rack sheets with gutters, a bus, net flags and their own checks |
| Records and NetBox | `to_dict()` and `from_dict()` on every model, saved by [`serialize`](../../reference/serialize.md) with a JSON Schema each ([model records](../../standards/records.md)), and `to_netbox()` payloads for device types, port templates and cables |
| Optical data | Fiber categories by ITU-T and IEC name in [`optical.media`](../../reference/optical/media.md), connector grades and splitter limits in [`optical.components`](../../reference/optical/components.md), and return loss for every fiber part |
| Spaces | [`spaces.racks`](../../reference/spaces/racks.md), [`spaces.floor`](../../reference/spaces/floor.md) and [`spaces.hall`](../../reference/spaces/hall.md), with clearances and NetBox exports |
| Copper | [`copper.media`](../../reference/copper/media.md), [`copper.transmission`](../../reference/copper/transmission.md) and [`copper.poe`](../../reference/copper/poe.md) |

Several parts have posts of their own: [cable assemblies](2026-12-07-cable-assemblies.md),
[splice diagrams](2026-12-07-splice-diagrams.md), [TRACE](2026-12-10-trace.md),
[schematics](2026-12-08-schematics.md) and the
[DGX H100 drawing set](2026-12-10-h100-su-drawing-set.md).

## Sample code

### Polarity, described and checked

A channel built to a TIA-568.3 method describes itself in one line, and a mismatch is a
problem rather than a surprise on site:

```pycon
>>> from ictdesigntools.cabling.polarity import method
>>> ch = method("U1", polish="apc")
>>> ch.descriptor()
'U1 / Type-B / KU-KD / M-M / APC'
>>> ch.problems(), ch.pairs()[:3]
([], [(1, 1), (2, 2), (3, 3)])
>>> [p.kind for p in method("U2", polish="apc").problems()]
['polish', 'polish']
```

### A channel, port to port

`problems()` checks that a channel goes together, and `total_loss()` budgets it to
ANSI/TIA-568.3:

```pycon
>>> from dataclasses import replace
>>> from ictdesigntools.cabling.assemblies import assembly
>>> from ictdesigntools.cabling.channels import Channel, Equipment, Part
>>> cord = assembly("lc-lc-duplex-os2-3m")
>>> link = replace(cord, name="Permanent link, OS2, 1.2 km", length=1200)
>>> channel = Channel(
...     (
...         Equipment("Switch A", "lc", ports=2),
...         cord,
...         Part("lc-adapter", panel="1MC.AA01-40"),
...         link,
...         Part("lc-adapter", panel="2TR.AB01-40"),
...         cord,
...         Equipment("Switch B", "lc", ports=2),
...     )
... )
>>> channel.problems(), round(channel.total_loss(1310), 2)
([], 2.71)
```

The same channel budgeted with the limits of its fiber category, here ITU-T G.652.D (named
by its IEC name, `B-652.D`), and its return loss from the two UPC mated pairs:

```pycon
>>> round(channel.total_loss(1310, fiber="B-652.D"), 2)
1.98
>>> [(r.what, r.return_loss_db) for r in channel.reflections()]
[('LC adapter, mated pair (UPC)', 40), ('LC adapter, mated pair (UPC)', 40)]
>>> round(channel.return_loss_db(), 2)
36.99
```

### Saved, shared and sent to NetBox

Racks, device types, assemblies, cables, splice plans and topologies save as JSON
[model records](../../standards/records.md) and read back unchanged, each with a JSON Schema
shipped in the package. A cable gives the payload NetBox's API takes:

```pycon
>>> from ictdesigntools.cabling.assemblies import assembly
>>> from ictdesigntools.cabling.connections import Cable, Termination
>>> from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type
>>> rack = Rack(
...     rack_type("generic-cabinet-42u-600x1070"),
...     [Device(device_type("patch-panel-24-1u"), 42, name="PP-A")],
...     name="AD02",
... )
>>> data = rack.to_dict()
>>> data["format"], data["schema"], Rack.from_dict(data) == rack
('ictdesigntools.rack', 1, True)
>>> trunk = Cable(
...     (Termination("PP-A", "rear", "MPO 1"),),
...     (Termination("PP-B", "rear", "MPO 1"),),
...     assembly("mpo12-trunk-om4-15m"),
...     status="planned",
... )
>>> payload = trunk.to_netbox()
>>> payload["type"], payload["profile"], payload["length"], payload["length_unit"]
('mmf-om4', 'single-1c12p', 15, 'm')
```

### Labels from the record

A TRACE record names every port by its TIA-606 identifier, and the patching schedule is made
from it (the record is [`row-a.trace.json`](../files/row-a.trace.json), from the
[TRACE post](2026-12-10-trace.md)):

```pycon
>>> from ictdesigntools.cabling import trace
>>> doc = trace.load("row-a.trace.json")
>>> doc.problems()
[]
>>> for row in doc.schedule():
...     print(row["id"], "|", row["polarity"], "|", row["length_m"], "m")
AD02-42:MPO1 / AD03-42:MPO1 | Method B | 15 m
LEAF-1 Eth1 \ AD02-42:01 | Type-B | 2 m
SRV-1 P1 \ AD03-42:11 | Type-B | 2 m

```

### A rack sheet from the record

The same record draws as a TRACE rack sheet, front and rear, to scale. Routes run through a
gutter beside each rack and a bus over the row, within their turn budget, and the sheet checks
itself (the [how-to guide](../../howto/rack-sheet.md) shows every option):

```pycon
>>> from ictdesigntools.cabling import trace
>>> from ictdesigntools.cabling.racksheet import rack_sheet
>>> doc = trace.load("row-a.trace.json")
>>> sheet = rack_sheet(doc, ["AD02", "AD03"], scale="1:10")
>>> sheet.drawing.desc
'3 routed connections and 0 net flags on 2 racks, front and rear, at 1:10.'
>>> sheet.problems
[]
>>> one = rack_sheet(doc, "AD02")
>>> one.flags[0].to, one.flags[0].label
('1DC.AD03-42:MPO1', 'AD02-42:MPO1 / AD03-42:MPO1')
```

## Graphical results

The rack sheet of racks AD02 and AD03, colored by plane, with the trunk between the racks
over the bus:

![The TRACE rack sheet of racks AD02 and AD03, front and rear, with the cords in each rack's gutter and the trunk over the bus](../images/trace-rack-sheet.svg)

A path trace drawn from the record, colored by plane and dashed for multimode:

![A path trace from LEAF-1 Eth1 down through patch panel PP-A, the MPO trunk and patch panel PP-B to SRV-1 P1, with each connection's badge and the count of mated pairs](../images/trace-path.svg)

A breakout assembly from the catalog, with its end faces enlarged:

![An MPO-8 to eight LC breakout assembly, 5 m long](../images/breakout.svg)

The tutorial's channel, drawn with its loss budget at 1310 nm:

![Two switches joined by LC duplex cords and a 1.2 km OS2 permanent link through two patch panels, with the loss of each part](../../intro/images/channel.svg)

## What's next

After 0.4, the next steps are validating every value against the standard it cites, making
the API consistent before 1.0, IFC export in [0.5](https://github.com/eronlloyd/ictdesigntools/milestone/3),
and 3D topologies in [0.6](https://github.com/eronlloyd/ictdesigntools/milestone/2). OTDR
trace files are coming in a later release. See the [roadmap](../../roadmap.md).
