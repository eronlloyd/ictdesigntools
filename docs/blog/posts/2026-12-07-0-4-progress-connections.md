---
date: 2026-12-07T12:00:00
authors:
  - eronlloyd
categories:
  - Milestones
  - Progress
slug: 0-4-progress-connections
tags:
  - cabling
  - copper
---

# 0.4 in progress: connections, spaces and copper

The [0.4 Connections](https://github.com/eronlloyd/ictdesigntools/milestone/1) milestone is
where the library stops calculating parts one at a time and starts modeling a design end to
end: the cable assemblies, the channel they make from one equipment port to another, the
racks and data halls they run through, and the copper and Power over Ethernet beside them.
It isn't released yet, but most of it is already on `main`, so here is where it stands.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built. Until
    0.4 is released, install from the repository to follow along:
    `pip install git+https://github.com/eronlloyd/ictdesigntools`.

## Objectives

- **Model connections the way NetBox does.** Cable assemblies carry NetBox cable profiles,
  cables join ports, and racks, devices and their port templates use NetBox's field names, so
  a design can move into NetBox without translation.
- **Check a whole channel.** From one equipment port to the other: that every plug fits the
  next part, that polarity comes out right, and that the loss and power budgets close.
- **Lay out the spaces.** Data halls in plan and in height, with their clearances, pathways
  and coordination zones checked against TIA-942, TIA-569 and the NEC.
- **Start on copper.** Twisted-pair categories and their limits across frequency, and PoE
  power over the real cable.

## What's in it so far

| Area | Modules |
| --- | --- |
| Connections | [`cabling.assemblies`](../../reference/cabling/assemblies.md), [`cabling.channels`](../../reference/cabling/channels.md), [`cabling.connections`](../../reference/cabling/connections.md), [`cabling.polarity`](../../reference/cabling/polarity.md), [`cabling.splices`](../../reference/cabling/splices.md), [`cabling.crossconnect`](../../reference/cabling/crossconnect.md), [`parts.joins`](../../reference/parts/joins.md), [`parts.plugs`](../../reference/parts/plugs.md), `identifiers` |
| Optical links | [`optical.media`](../../reference/optical/media.md), [`optical.components`](../../reference/optical/components.md), [`optical.interfaces`](../../reference/optical/interfaces.md), [`optical.dispersion`](../../reference/optical/dispersion.md), [`optical.osnr`](../../reference/optical/osnr.md), [`optical.grid`](../../reference/optical/grid.md), [`optical.filters`](../../reference/optical/filters.md), [`optical.testing`](../../reference/optical/testing.md) |
| Spaces | [`spaces.racks`](../../reference/spaces/racks.md), [`spaces.rack_views`](../../reference/spaces/rack_views.md), [`spaces.clearances`](../../reference/spaces/clearances.md), [`spaces.floor`](../../reference/spaces/floor.md), [`spaces.hall`](../../reference/spaces/hall.md), [`spaces.routes`](../../reference/spaces/routes.md), [`spaces.netbox`](../../reference/spaces/netbox.md) |
| Copper | [`copper.media`](../../reference/copper/media.md), [`copper.transmission`](../../reference/copper/transmission.md), [`copper.poe`](../../reference/copper/poe.md) |
| Networks | [`network.pon`](../../reference/network/pon.md), [`network.clos`](../../reference/network/clos.md), [`network.roadm`](../../reference/network/roadm.md), and topology drawings in [`draw.graph`](../../reference/draw/graph.md) |
| Tooling | `ictutils` on the command line, cable assembly catalogs, this documentation site, and a coding standard enforced by Ruff |

Some of this has a post of its own: [cable assemblies](2026-12-07-cable-assemblies.md),
[splice diagrams](2026-12-07-splice-diagrams.md) and [`ictutils`](2026-12-07-ictutils.md).

Still open for 0.4: serialization and NetBox payloads (#41), TRACE rack and interconnect
sheets (#49, #52), the polarity descriptor (#51), TIA-606 identifiers for every object (#50),
fiber category and passive component data (#65, #66), and channel drawings with joins and
scaled lengths (#62).

## Sample code

### A channel, port to port

A channel lists everything between two switch ports in order. `problems()` checks that it
goes together, and `total_loss()` budgets it to ANSI/TIA-568.3:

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

Swap the permanent link for a multimode MPO trunk by mistake, and the channel lists every
place where the parts don't fit:

```pycon
>>> wrong = Channel(channel.items[:3] + (assembly("mpo12-trunk-om4-15m"),) + channel.items[4:])
>>> for problem in wrong.problems():
...     print(problem.message)
A lc meets a mpo at items 3 and 4.
A mpo meets a lc at items 4 and 5.
2 plugs meet 1 port(s) at items 5 and 6.
```

The [tutorial](../../intro/tutorial01.md) takes this channel through its power budget and
acceptance test limit.

### Power over Ethernet over the real cable

A Class 6 access point 90 m away on a Type 3 port: the switch has to send 56 W for the
device to get its 51 W, and 5 W is lost in the cable:

```pycon
>>> from ictdesigntools.copper.poe import Port, Switch, budget, port
>>> ap = port(Port("AP-1", pd_class=6, length_m=90, cord_m=5), "Type 3")
>>> ap.passes, ap.pse_w, ap.cable_loss_w
(True, 56.02, 5.02)
```

A 400 W switch with five access points and four cameras is 20 W short by class allocation,
and the lowest-priority camera is the port it would deny:

```pycon
>>> sw = Switch("IDF-2 SW1", budget_w=400, pse="Type 4", base_w=60)
>>> ports = [Port(f"AP-{i}", pd_class=6, priority=1) for i in range(1, 6)]
>>> ports += [Port(f"Cam-{i}", pd_class=4) for i in range(1, 5)]
>>> b = budget(sw, ports)
>>> b.demand_w, b.headroom_w, b.denied
(420.0, -20.0, ('Cam-4',))
```

## Graphical results

The tutorial's channel, drawn with its loss budget at 1310 nm:

![Two switches joined by LC duplex cords and a 1.2 km OS2 permanent link through two patch panels, with the loss of each part](../../intro/images/channel.svg)

A breakout assembly from the catalog, with detailed plugs and its end faces enlarged (more in
the [cable assemblies](2026-12-07-cable-assemblies.md) post):

![An MPO-8 to eight LC breakout assembly, 5 m long](../images/breakout.svg)

A data hall laid out from code: the floor and its grids, spaces in the TIA-942 cabling
hierarchy, rows of cabinets in hot and cold aisles, and the pathways over them, from the
[data hall how-to](../../howto/floor-plan.md):

![A data hall floor plan with rows of cabinets, hot and cold aisles, spaces and pathways](../../howto/images/data-hall.svg)

The same hall in height, with pathway tiers, lights, sprinklers and aisle containment, from
[coordinating a data hall in height](../../howto/hall-views.md):

![A section through the data hall showing pathway tiers above the cabinets](../../howto/images/section-a.svg)

## What's next

Once the open 0.4 issues are done, 0.4.0 will be tagged with a post of its own summarizing the
release. After it come validation of the data against the published standards, a 3D topology
extra in [0.6](https://github.com/eronlloyd/ictdesigntools/milestone/2), and more. See the
[roadmap](../../roadmap.md).
