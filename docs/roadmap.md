# Roadmap

Where `ictdesigntools` is going, and in what order. The plan is tracked in
[issue #149](https://github.com/eronlloyd/ictdesigntools/issues/149), where the order is open
for discussion. Each finished milestone gets a post on the [blog](blog/index.md), and every
change is in the [release notes](releases/index.md).

## Vision

A Python library that turns the rules of ICT design into code you can test. Describe a design
once, in metric units, and the library calculates it, checks it against the published
standards with a citation for every value, draws it for the web, a submittal or CAD, and
hands it to NetBox. The core has no runtime dependencies, so it runs anywhere: in a notebook,
in a CI pipeline, or behind the [ICT Design Tools](https://ictdesign.tools) website.

Minor versions mark milestones; patch versions carry the work in between. Before 1.0, any
minor version may change the API.

## Released

| Version | Date | Milestone |
| --- | --- | --- |
| 0.0.1 | 2026-12-05 | The website's pathway calculators, released to reserve the name on PyPI |
| 0.1 | 2026-12-05 | [Metric-native pathway calculations](blog/posts/2026-12-05-0-1-metric-native-pathways.md): conduit, tray, pulling, duct banks, microtrenches and subnets, typed and in metric units |
| 0.2 | 2026-12-05 | [Cited reference data](blog/posts/2026-12-05-0-2-cited-reference-data.md) in TOML; sidewall pressure and bend radius in pulls; tray load at span; burial depth and cover requirements |
| 0.3 | 2026-12-05 | [The drawing engine](blog/posts/2026-12-05-0-3-drawing-engine.md): SVG, PDF and DXF from one description; themeable, interactive SVG in 0.3.1 |

## In progress: 0.4 Connections

Modeling a design end to end: assemblies, channels from port to port, the racks and data halls
they run through, and copper beside them. Most of it is already merged; see the
[progress update](blog/posts/2026-12-07-0-4-progress-connections.md), and the posts on
[cable assemblies](blog/posts/2026-12-07-cable-assemblies.md),
[splice diagrams](blog/posts/2026-12-07-splice-diagrams.md) and
[`ictutils`](blog/posts/2026-12-07-ictutils.md). Still open in the
[milestone](https://github.com/eronlloyd/ictdesigntools/milestone/1):

- Serialization: `to_dict`/`from_dict`, JSON schemas and NetBox payloads (#41)
- [TRACE](standards/trace.md), the rack and interconnect drawing standard (formerly REIR):
  rack sheets to a construction-document standard (#49, #52)
- TIA-606 identifiers for spaces, racks, ports, cables and cords (#50)
- A polarity descriptor, adapters and mating checks (#51)
- Channel drawings with joins, scaled lengths and coils (#62)
- Fiber category and passive component data (#65, #66)

**OTDR traces** ([`optical.otdr`](reference/optical/otdr.md), #153), written clean-room
from a cited field table. Five milestones are done:

- Reading `.sor` files, versions 1 and 2, into plain values (#157)
- Writing them back byte for byte, and synthetic traces with planted faults (#154, PR 246)
- Drawing traces with their events and the design (#158)
- Accepting a link against its design, with bends told from splices and both directions
  averaged, from Python or `ictutils otdr` (#155, PR 248)
- Finding the events in the samples by least squares, whoever made the file (PR 249)

What's left waits on real traces: the VeEX baselines with Fiberizer readings, to confirm
the table's fields and check the analysis against a second instrument's.

## Proposed next steps

These are the areas after 0.4. Their order isn't set yet: comment on
[the roadmap issue](https://github.com/eronlloyd/ictdesigntools/issues/149) to weigh in.

**Validation against the published standards.** Check every provisional value against the
standard it cites: ANSI/TIA-568.3, multimode fiber categories, IEC connector grades, TIA-606,
TIA-598, IEEE 802.3, the NEC, TIA-569 and its peers, OIF 400ZR, the floor and hall checks and
the copper limits (#77 to #85, #126, #136).

**Consistency across the library.** One way to do each thing before 1.0: one set of loss
constants (#127), one `Problem` type and `check()` shape (#128), units in every name (#129),
locality of concern in `spaces` (#130), NumPy docstrings throughout (#117), and docs in step
with the code (#131).

**Building capacity plans.** One file of building numbers that every discipline works from,
each with its owner, status and source: loads, flows, modules and checks by phase, views per
discipline, a register of open assumptions and revision diffs (#193, started in
[`spaces.capacity`](reference/spaces/capacity.md)). Next: drift checks against the floor
layouts, racks and fiber rollup built from it, a capacity stack drawing and a plan-driven
power single line.

**Data hall planning tool.** State a compute requirement and the design rules once, as
building blocks in code, and let the library size the hall, test fit it, draw it and check it,
in place of a sizing spreadsheet and a CAD test fit (#197). Started in
[`planning`](reference/planning/index.md): BICSI 002 availability classes and compute rack data
(#198), and ICT, electrical, mechanical and architectural modules that compose a capacity plan
(#199), parameter sweeps (#200), a test fit generated from the plan (#201), review drawings
(#202), graphs for failure analysis (#203) and case files run by `ictutils plan` (#204); see
the [post](blog/posts/2026-12-09-planning.md). Next: the classes checked against BICSI 002
itself, and stress tests on synthetic layouts from one hall to many.

**NetBox and integrations.** NetBox exports that load into NetBox 4.7 as they are (#122, #123,
#132), `ictutils` for data pipelines (#105, #125), and an MCP server for agent-driven design
(#58).

**Copper and Power over Ethernet.** Coaxial and twisted-pair channels, and PoE bundle heating
and NEC limits on top of the port and switch budgets (#74, #135).

**Optical links.** OSNR and amplifier cascades (#68), an optical interface catalog with
application codes and FEC thresholds (#69), and installed-link test limits and acceptance
reports (#70).

**Drawings and construction documents.** TRACE detail sheets and row bedsheets (#53, #54).
Sheets with scales, title blocks and numbering (#55) are in: [`draw.sheets`](reference/draw/sheets.md)
puts any drawing on ISO, ANSI or ARCH sheets at standard scales, with a UDS title block,
revisions, sheet numbers, a cover sheet and index, and print checks, shown in a
[Division 27 set for a DGX H100 SU](blog/posts/2026-12-10-h100-su-drawing-set.md). Single line diagrams and schematics in
code (#161): the `schematic` package, its generic elements, telecom and power symbols, and
diagrams drawn from the models are in, with a how-to guide, a topic guide with a gallery of
every element, and a page for readers coming from schemdraw. Standards conformance (M6) is in
too: a legend and notes, ratings and IEEE C37.2 device numbers, TIA-606 identifiers and
TIA-607 bonding, ISO 128 line weights, NCS layer names and an IEC 60617 look (from public
sources, to be validated); title and revision blocks come from `draw.sheets` (#55). A TIA-607 bonding riser drawn from a model that sizes and
checks it (#178), a backbone riser (#179), a logical network diagram (#185), a cross-connect map (#186) and
the fiber of GPU cluster fabrics (#189) are in too; every NVIDIA DGX SuperPOD compute fabric
from DGX H100 to Vera Rubin NVL72 is modeled and checked against its published counts, with
storage, management and a NetBox build to come (#190, #194).

**Outside plant data.** More MicroDuct and bundle makers (#24).

**Documentation.** Tutorials on MPO trunks, testing and acceptance, outside plant splicing, WDM
channels, and pathways and conduit (#98 to #102); topic guides for each area (#118); and
versioned documentation (#119).

**0.6: 3D topologies and graphs.** TopologicPy as an optional extra, once the foundational
models are settled (#115, [milestone](https://github.com/eronlloyd/ictdesigntools/milestone/2)).

**Later.** A project planner (#5).

## Blog posts

Every package of the library should have at least one post on the [blog](blog/index.md),
showing what it's for in code and drawings. Posts are tagged by package, and
[posts by package](blog/tags.md) lists them, with the packages still to cover. The next post
proposed for each package:

| Package | Next post, proposed |
| --- | --- |
| `optical` | OTDR traces: read, synthesize, draw, analyze and accept a link, clean-room |
| `network` | PON split plans, leaf-spine fabrics and a ROADM path |
| `parts` | Connectors and plugs, drawn in detail |
| `geometry` | Cable cross-sections with `geometry.packing` |
| `copper` | Power over Ethernet over the real cable: bundles, heating and NEC limits |
| `cabling` | Polarity through a channel of MPO trunks and cassettes |
| `pathways` | Sizing a duct bank and a microtrench, drawn |
| `draw` | TRACE rack and interconnect sheets to a construction-document standard (#49) |
| `spaces` | Rack elevations and cross-connects, from a NetBox site |
| `data` | How a reference table is sourced, checked and extended |
| `schematic` | Schematics drawn to the standards: symbols, a legend and identifiers (#161) |
| `cli` | Kept up to date in the [`ictutils` post](blog/posts/2026-12-07-ictutils.md) |

## Toward 1.0

Version 1.0 means a stable API, with no breaking changes within 1.x; data validated against
the standards it cites; and versioned documentation.
