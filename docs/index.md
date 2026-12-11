# Design ICT Infrastructure as Code

Everything you need to know about `ictdesigntools`: a Python library of calculations,
reference data and drawings for information and communications technology (ICT) design. It
covers pathways, cabling, optical links, spaces and networks, works in metric units, and cites
a public standard or data sheet for every value it uses.

## First steps

New to the library? Start here.

- **From scratch:** [Overview](intro/overview.md) · [Installation](intro/install.md)
- **Tutorial:** [Design a point-to-point fiber link](intro/tutorial01.md): transceivers, cords
  and a permanent link, then the loss and power budgets.

## How the documentation is organized

The documentation has four kinds of page, each with its own job:

<div class="grid cards" markdown>

- **[Tutorials](intro/index.md)** take you by the hand through a series of steps to build
  something. Start here if you're new to the library.
- **[Topic guides](topics/index.md)** discuss key topics and concepts at a fairly high level,
  and give useful background and explanation.
- **[Reference](reference/index.md)** describes every module, class and function, generated
  from the code itself. It assumes you know the key concepts.
- **[How-to guides](howto/index.md)** are recipes. They walk you through the steps of a
  particular task, such as checking a link or sizing a conduit.

</div>

## The library by area

- **Pathways:** [conduit fill](reference/pathways/conduit.md) ·
  [cable tray](reference/pathways/tray.md) · [pulling tension](reference/pathways/pull.md) ·
  [duct banks](reference/pathways/ductbank.md) ·
  [microtrenches](reference/pathways/microtrench.md)
- **Cabling:** [channels](reference/cabling/channels.md) ·
  [assemblies](reference/cabling/assemblies.md) · [polarity](reference/cabling/polarity.md) ·
  [splices](reference/cabling/splices.md) · [connectors](reference/cabling/connectors.md)
- **Optical links:** [fiber categories](reference/optical/media.md) ·
  [loss budgets](reference/optical/budget.md) · [dispersion](reference/optical/dispersion.md) ·
  [transceivers](reference/optical/interfaces.md) · [OSNR](reference/optical/osnr.md) ·
  [WDM grids](reference/optical/grid.md) · [filters](reference/optical/filters.md) ·
  [testing](reference/optical/testing.md)
- **Spaces:** [racks and cabinets](reference/spaces/racks.md) ·
  [identifiers](reference/identifiers.md)
- **Networks:** [subnets](reference/network/subnet.md) · [PON](reference/network/pon.md) ·
  [leaf-spine](reference/network/clos.md) · [ROADM](reference/network/roadm.md)
- **Standards:** [TRACE 1.0](standards/trace.md), for documenting rack connections
- **Drawings:** [the drawing engine](reference/draw/index.md) ·
  [network topologies](reference/draw/graph.md)

## Getting help

- Something unclear or missing? [Open an issue](https://github.com/eronlloyd/ictdesigntools/issues).
- See what changed in each version in the [release notes](releases/index.md), what each
  milestone brought on the [blog](blog/index.md), and what's planned on the
  [roadmap](roadmap.md).
