# How-to guides

How-to guides are short recipes for a particular task. They assume you know the basics from
the [tutorial](../intro/tutorial01.md).

- [Check designs in a pipeline with `ictutils`](command-line.md): channel budgets, SKU
  checks and catalog builds from the command line, and in CI.
- [Generate a cable assembly catalog](catalog.md): part numbers, spec sheets, channel
  kits and a PDF catalog from a list of SKUs.
- [Lay out a data hall](floor-plan.md): the floor and its grids, spaces, a capacity study,
  rows of cabinets with their clearances checked, and a cabinet's plan, side and front views.
- [Coordinate a data hall in height](hall-views.md): pathway tiers, lights and sprinklers,
  aisle containment, coordination zones that follow their spaces, height checks, row
  elevations and sections.
- [Check a wavelength across a ROADM network](roadm-path.md): DWDM slots, filter narrowing,
  OSNR and latency (advanced).
- [Accept a fiber link from its OTDR traces](otdr-acceptance.md): installed traces checked
  against the design, event by event, with bends told from splices and both directions
  averaged, in Python or with `ictutils otdr`.
- [Draw a single line diagram](schematics.md): a feeder from the utility to rack PDUs,
  with branches, a symbol of your own and a routed link.
- [Design a building's telecom bonding](bonding.md): TIA-607 busbars, backbones and bonds
  floor by floor, sized and checked, and drawn as a riser.
- [Plan a building's backbone riser](backbone.md): backbone cables from the main
  cross-connect to each telecommunications room, their lengths, riser fill and diverse paths
  checked, and drawn as a riser.
- [Draw a logical network diagram](network.md): core, distribution and access switches or a
  leaf-spine fabric, with oversubscription, redundancy and VLANs checked.
- [Map a building's cross-connects](cross-connect-map.md): which port goes to which, room to
  room, with a cable schedule and duplex circuits traced for polarity.
- [Plan the fiber for a GPU cluster fabric](ai-fabric.md): a rail-optimized fabric after
  NVIDIA's DGX SuperPOD, checked against its published counts, with the fiber it lights
  between tiers and racks.
- [Keep a building's capacity plan in one file](capacity-plan.md): IT load, power, cooling,
  floor loading and telecom rooms from one set of parameters, each with its owner and source,
  checked, viewed per discipline and compared between revisions.
- [Size a data hall from a compute requirement](planning.md): a GPU count, an availability
  class and the site's limits composed by ICT, electrical, mechanical and architectural
  modules into a capacity plan, with every number traced to its source.
- [Chart a design's numbers](charts.md): bar charts (grouped, stacked or across the page)
  and line charts, layered like every other drawing and placed on a sheet beside it.
- [Put drawings on sheets as a construction set](drawing-sets.md): paper sizes, standard
  scales, views, a title block with revisions, UDS sheet numbers, a cover sheet and index, and
  checks for what would print wrong.

More recipes are on the way:

- Size a conduit for a mix of cables
- Draw a rack elevation and export it to DXF
- Plan a GPON split and list each ONT's loss
