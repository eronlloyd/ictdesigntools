---
date: 2026-12-10T23:00:00
authors:
  - eronlloyd
categories:
  - Research
slug: ict-design-users
tags:
  - pathways
  - copper
  - network
  - cli
---

# Who designs ICT infrastructure, and what they need from this library

The library has grown quickly: pathways, cabling, optics, copper, spaces, networks, drawings,
sheets and a planning tool, all since the first release on December 5. Each feature answered a
real design problem, but nobody has yet written down *whose* problems they are. This post is a
first attempt. It sets out the people who design, build, test and own ICT infrastructure, the
jobs they're hired to do, what they hand over, where today's tools let them down, and what a
Python library and command line could do for them. It then maps that against what the library
does today, and ends with a ranked list of opportunities and the questions to put to working
engineers before acting on it.

<!-- more -->

!!! warning "A starting point, not findings"

    No engineers have been interviewed for this paper. Everything here comes from three kinds
    of evidence, and each claim says which:

    - **Published sources**, cited and linked: credential bodies, standards bodies, vendors'
      own descriptions of their tools, and trade press.
    - **The repository**: the [roadmap](../../roadmap.md), its
      [tracking issue](https://github.com/eronlloyd/ictdesigntools/issues/149), open issues
      and the posts on this blog, which record problems the maintainer has met in practice.
    - **Assumptions**, marked *Assumption*. These are hypotheses about how people work and
      what hurts, written to be tested, not facts. There are no statistics here because
      there's no data yet to make any from.

## The work

ICT design here means the telecommunications infrastructure of buildings, campuses, data
centers and the networks between them: pathways and spaces, copper and fiber cabling,
bonding, the racks and halls that hold the equipment, and the outside plant that connects
sites. In North America it's a recognized discipline with its own body of knowledge. BICSI's
[*Telecommunications Distribution Methods Manual*](https://www.prnewswire.com/news-releases/bicsi-releases-15th-edition-of-tdmm-for-cabling-design-302044871.html)
(TDMM, 15th edition, January 2024) runs to more than 2,000 pages in 22 chapters and is the
basis of the Registered Communications Distribution Designer credential. BICSI describes the
[RCDD](https://www.credly.com/org/bicsi/badge/rcdd) as someone who "designs communications
distribution systems, supervises the execution of the design, coordinates activities with the
design team and assesses the overall quality of the completed communications distribution
system." That sentence names four jobs, and it's a good frame for everything below:
**design**, **supervise**, **coordinate** and **assess**.

The output is a construction document package. In the US it's organized by the CSI
[MasterFormat](https://en.wikipedia.org/wiki/MasterFormat), where communications is
Division 27 (and electronic safety and security, such as access control and video
surveillance, is Division 28). The drawings follow the
[National CAD Standard](https://www.csiresources.org/standards/ncs), whose Uniform Drawing
System sets how a set is organized, how sheets are laid out and numbered, and its schedules,
symbols and notation. The library already draws to it: the
[Division 27 set for a DGX H100 SU](2026-12-10-h100-su-drawing-set.md) was built to answer
whether a model can produce a set a contractor builds from.

## Eight profiles

The profiles are roles, not job titles. One person often holds several, especially in small
firms, and the same engineer may be an RCDD on an office fit-out in the morning and an AI
hall designer in the afternoon. For each profile: who they are, the jobs they're hired to do,
what they hand over, the tools they use, where those tools hurt, and what they would need
from a library.

### 1. The ITS designer (RCDD)

**Who.** A designer of information transport systems (ITS) in buildings and campuses, often
credentialed by BICSI, at a consulting engineering firm, an architecture firm's technology
group or a design-build contractor. Works for an owner, under an architect or an MEP
engineer of record.

**Jobs to be done.** Size telecom rooms and pathways; lay out horizontal and backbone cabling
to ANSI/TIA-568 and TIA-569; specify cable, connectivity and racks; plan bonding to TIA-607;
set the labeling scheme to TIA-606; budget Power over Ethernet; write the Division 27
specification; review submittals; witness testing.

**Deliverables.** T-series plans, riser diagrams, rack elevations, enlarged telecom room
plans, details and schedules; Division 27 specifications; a basis of design; responses to
RFIs and submittal reviews.

**Tools.** *Assumption:* AutoCAD or Revit for drawings, Visio for risers and single lines,
Excel for fill, PoE and cable counts, vendor configurators for parts, and Word for the
specification.

**Pain points.** *Assumption:* the same numbers (outlet counts, cable counts, conduit sizes)
are typed into a drawing, a spreadsheet and a specification, and drift between them;
calculations such as conduit fill and PoE bundle heating live in personal spreadsheets with
no citation and no review; every project redraws the same riser and rack elevations.

**What they'd need.** Calculations that cite their source and can be shown to a reviewer;
schedules and drawings generated from one model so they can't disagree; output in the
formats the rest of the team uses (DXF and PDF now, perhaps Revit families later); and
imperial units on the page even though the math is metric.

### 2. The data center and AI factory designer

**Who.** An infrastructure or network designer for data halls, colocation and, more and more,
GPU clusters. May hold BICSI's Data Center Design Consultant credential, or come from network
engineering. Works for an operator, a hyperscaler's design team, a colocation provider, a
consultant or an integrator.

**Jobs to be done.** Turn a compute requirement into racks, rows, power and cooling; plan the
fabric (leaf-spine, rail-optimized GPU fabrics) and count its links, optics and fibers; lay
out structured cabling and its pathways in the hall; check clearances, floor loading and
heights; coordinate density with the electrical and mechanical engineers.

**Deliverables.** Test fits, hall plans and sections, row and rack elevations, cabling
schedules and bills of materials, fiber and optic counts, single lines, and capacity plans.

**Tools.** Vendors publish the reference: for example NVIDIA's
[DGX SuperPOD design guide](https://docs.nvidia.com/dgx-superpod/design-guides/dgx-superpod-data-center-design-h100/latest/planning.html)
and Corning's
[AI architecture cabling guide](https://www.corning.com/data-center/worldwide/en/home/knowledge-center/ai-architecture-cabling-guide.html),
which the library follows. *Assumption:* the designer then rebuilds those tables in a
spreadsheet for each project and draws the result in CAD.

**Pain points.** From the repository: the roadmap's
[data hall planning tool](https://github.com/eronlloyd/ictdesigntools/issues/197) names the
problem as "the usual loop of an Excel sizing sheet and a CAD test fit that drift apart with
every change", and the
[building capacity plan](https://github.com/eronlloyd/ictdesigntools/issues/193) issue notes
that a building's capacity numbers are "decided once but repeated in many documents" by each
discipline, so "the copies drift, and nobody can say which number is current or who owns it."
*Assumption:* the reference architectures change every product generation, so a spreadsheet
built for the last one is wrong for the next.

**What they'd need.** Reference architectures as data, checked against the vendor's own
counts; sizing that sweeps options instead of guessing one; a test fit, drawings and a bill of
materials generated from the same plan; and a handoff to the operator's DCIM.

### 3. The outside plant and campus designer

**Who.** A designer of the cabling between buildings and across a region: duct banks,
microtrenches, aerial and underground fiber, splice points, PON. May hold BICSI's OSP
credential, or work for a carrier, a utility, a municipality or an ISP.

**Jobs to be done.** Route pathways; size duct banks and pick conduit; calculate pulling
tension; plan fiber counts, splices and splitters; budget loss to each subscriber; document
the as-built network.

**Deliverables.** Route maps, duct bank sections, splice diagrams and schedules, fiber
assignments, PON loss budgets, permits and as-built records.

**Tools.** GIS-based network design platforms such as Bentley's
[OpenComms Designer](https://www.bentley.com/en/products/opencomms-designer/), which says it
combines GIS and CAD "to plan, engineer, construct, and maintain your fiber, coax, and hybrid
fiber-coax networks", and splice and loss analysis.

**Pain points.** In a Fiber Broadband Association article on
[building fiber networks through software](https://fiberbroadband.org/2025/10/23/building-fiber-networks-through-software/)
(October 2025), vendors describe processes that remain "paper based", data lost between
disconnected tools, and inconsistent designs when several designers work by hand. Those are
vendors describing the market they sell into, so treat them as a signal, not a measurement.

**What they'd need.** *Assumption:* they already have GIS. What they'd use from a library is
the engineering underneath it, in a form a GIS or a script can call: duct bank and
microtrench layouts, pulling tension, splice plans, PON split plans and loss, with the
reference data cited.

### 4. The MEP and BIM coordinator

**Who.** The person who brings the disciplines' models together in Revit or Navisworks,
finds clashes and keeps the model in step with the drawings. Sometimes the telecom designer
works in the MEP firm's model; sometimes the coordinator works on their behalf.

**Jobs to be done.** Model cable tray, conduit and telecom rooms in 3D; coordinate heights
with sprinklers, ductwork and lighting; resolve clashes; publish sheets from the model.

**Tools.** Revit, with visual programming in Dynamo and Python through
[pyRevit](https://wiki.osarch.org/index.php/PyRevit). Firms do automate telecom design this
way: Burns & McDonnell presented
[telecom infrastructure design with Revit and Dynamo](https://www.autodesk.com/autodesk-university/es/class/Telecommunications-Infrastructure-Design-Utilizing-Revit-Dynamo-2022)
at Autodesk University, using Dynamo to "automate many design tasks and functions" and
"minimizing rework and enhancing collaboration between design teams and field crews." The open
[IFC 4.3 schema](https://ifc43-docs.standards.buildingsmart.org/IFC/RELEASE/IFC4x3/HTML/lexical/IfcCableSegment.htm)
has cable segments and cable carriers for vendor-neutral exchange.

**Pain points.** *Assumption:* telecom content in a BIM model is geometry without the
engineering behind it: a tray knows its size but not its fill, and a cable is a line with no
loss budget.

**What they'd need.** Engineering checks they can call from Python inside Revit (pyRevit runs
IronPython or CPython; *assumption:* the library's zero-dependency core helps here, but it
requires Python 3.14, which these hosts may not run); and an exchange path, perhaps IFC, so
heights, pathways and fills can be read from the model and checked.

### 5. The installer, commissioning and test technician

**Who.** The contractor's technicians and project managers, and third-party commissioning
agents, who install, label, test and certify the plant. May hold BICSI installer or
technician credentials, or BICSI's Registered Telecommunications Project Manager.

**Jobs to be done.** Build to the drawings; label every space, rack, panel, port and cable;
certify copper and fiber; record OTDR traces; turn over the test results and as-builts.

**Tools.** Certification testers and their software. Fluke Networks'
[LinkWare PC](https://www.flukenetworks.com/linkware) manages "certification result data from
multiple testers with one PC application", with graphical, text and one-line summary reports,
sent as PDF. OTDR traces are kept in the Telcordia SR-4731 file format.

**Pain points.** *Assumption:* the pass or fail limits are set by the tester's preset, not by
the designed channel, so a long or connector-heavy channel can pass the standard's limit
while missing its own design budget, and nobody compares the as-built to the design.

**What they'd need.** Test limits calculated from the designed channel; a way to read the
tester's export and OTDR files and compare them to the design, link by link; label lists and
cable schedules they can print or load into a label printer.

### 6. The owner's representative and the operator

**Who.** The owner's IT infrastructure manager, a facilities engineer, or a consultant acting
as owner's representative. Writes the design standards for a campus or a portfolio, reviews
designers' work, and lives with the result for 15 years.

**Jobs to be done.** Set and enforce standards; review designs and submittals; keep accurate
records of the plant; plan moves, adds and changes; know how much capacity is left.

**Tools.** A DCIM or network source of truth such as [NetBox](https://netboxlabs.com/docs/netbox/models/dcim/cable/),
whose cable model connects terminations at two ends and can trace a path through patch panels,
with cable profiles for breakouts and shuffles. NetBox keeps no loss or channel engineering of
its own.

**Pain points.** *Assumption:* the design is handed over as PDFs, and the records are typed
into DCIM by hand, late or never; owner standards are prose documents a reviewer checks by
eye.

**What they'd need.** Design review as code: the owner's standard written as checks that run
on any designer's model; a NetBox import of what was designed and built; and diffs between
revisions, so a reviewer sees what changed.

### 7. The network engineer and integrator

**Who.** The network engineer or integrator who turns the physical design into a working
network, often automating with Python, Ansible and NetBox. Comfortable in a terminal.

**Jobs to be done.** Plan addressing; count ports, optics and links; check optical budgets
and reach; build and verify the inventory; automate configuration from the source of truth.

**Tools.** NetBox and its Python client, pynetbox; scripts, notebooks and CI pipelines.

**What they'd need.** Library calls and `ictutils` commands that drop into a pipeline: JSON
in and out, exit codes, and NetBox payloads that load as they are.

### 8. The computational designer and tool builder

**Who.** The engineer who writes the tools other engineers use: a firm's in-house automation
lead, a startup building a design product, the [ICT Design Tools](https://ictdesign.tools)
website, and now AI agents that design on a person's behalf.

**Jobs to be done.** Wrap the rules of ICT design in software that a non-programmer can use,
and keep it correct as standards change.

**What they'd need.** A stable, typed API with cited data; serialization to JSON with schemas;
no runtime dependencies to fight; and an
[MCP server](https://github.com/eronlloyd/ictdesigntools/issues/58) so an agent "proposes,
and the library verifies against data and standards".

## Four jobs, in code

Here are four of those jobs done with the library as it is today. The first is the ITS
designer's: will twelve Category 6A cables fit a 2-inch (metric designator 53) EMT conduit,
under the NEC's 40 % fill for three or more cables? With
[`pathways.conduit`](../../reference/pathways/conduit.md):

```pycon
>>> from ictdesigntools.cabling.cables import CableLine
>>> from ictdesigntools.pathways import conduit
>>> result = conduit.calculate("emt", 53, [CableLine.of("cat6a", 12)])
>>> print(f"{result.fill_pct:.1f}% of {result.limit_pct:.0f}% allowed")
25.3% of 40% allowed
```

The same designer, budgeting PoE for a pan-tilt-zoom camera at Class 8 over a full 90 m
channel, with [`copper.poe`](../../reference/copper/poe.md). A Type 3 switch can't power it;
a Type 4 switch can, sending 81.69 W of the 90 W it reserves:

```pycon
>>> from ictdesigntools.copper.poe import Port, port
>>> camera = Port("PTZ-12", pd_class=8, length_m=90)
>>> port(camera, "Type 3").failures
('A Type 3 PSE assigns classes up to 6, not 8.',)
>>> r = port(camera, "Type 4")
>>> r.passes, r.pse_w, r.allocated_w
(True, 81.69, 90.0)
```

The AI factory designer's question is how many links, optics and fibers one DGX H100 scalable
unit needs. [`network.rail`](../../reference/network/rail.md) answers it from NVIDIA's
reference architecture, checked against the design guide's own table:

```pycon
>>> from ictdesigntools.network.rail import fabric_counts, superpod
>>> c = fabric_counts(superpod("dgx-h100", nodes=31))
>>> c.node_links, c.spine_links, c.modules, c.lit_fibers
(252, 256, 508, 4064)
```

And the test technician's, or the pipeline's: does a 2.71 dB channel fit a 10GBASE-LR budget?
[`ictutils`](2026-12-07-ictutils.md) answers at the terminal, and its exit code fails a CI job
when a check fails:

```console
$ ictutils budget --preset 10gbase-lr --loss 2.71
Equipment              10GBASE-LR, 1310 nm, 10 km
Path attenuation       2.71 dB
Supported attenuation  0.00 to 6.20 dB
Received power         -10.91 to -2.21 dBm
Sensitivity margin     3.49 dB
Budget used            44 %
Result                 pass
```

None of these is hard on its own. The point is that each returns a value a program can check
and a reviewer can trace to its source, which a cell in a personal spreadsheet doesn't.

## What the library covers today

The table maps the jobs above to the library as of this post. *Covered* means a module does
the job end to end; *partial* means part of it is there, or it's there but not yet validated
or not yet in the shape the user needs; *gap* means nothing does it yet. Issue numbers are
open work on the [roadmap](../../roadmap.md).

| Job | Who | Today | Where, or what's missing |
| --- | --- | --- | --- |
| Conduit, tray and duct bank fill, pulling tension | 1, 3 | Covered | [`pathways`](../../reference/pathways/index.md); values still to validate against the NEC and TIA-569 (#83, #84) |
| Horizontal and backbone channel design and loss budgets | 1, 2, 3 | Covered | [`cabling.channels`](../../reference/cabling/channels.md), [`optical.budget`](../../reference/optical/budget.md), [`copper`](../../reference/copper/index.md) |
| PoE port, switch and bundle budgets | 1 | Covered | [`copper.poe`](../../reference/copper/poe.md), including NEC bundle limits |
| Labeling to TIA-606 | 1, 5, 6 | Partial | [`identifiers`](../../reference/identifiers.md) parses and formats names; formats to validate (#50, #80); no label printer output |
| Bonding and backbone risers | 1 | Covered | [`spaces.bonding`](../../reference/spaces/bonding.md), [`spaces.backbone`](../../reference/spaces/backbone.md) |
| Racks, floor plans, halls, clearances | 1, 2 | Covered | [`spaces`](../../reference/spaces/index.md); some checks weakly sourced (#126) |
| Sizing a hall from a compute requirement | 2 | Partial | [`planning`](../../reference/planning/index.md) and [`spaces.capacity`](../../reference/spaces/capacity.md); BICSI 002 classes still to check against the standard |
| GPU fabric links, optics and fiber | 2 | Covered | [`network.rail`](../../reference/network/rail.md), every DGX SuperPOD generation; storage and management fabrics to come (#190) |
| Splices, PON, duct banks, microtrenches | 3 | Covered | [`cabling.splices`](../../reference/cabling/splices.md), [`network.pon`](../../reference/network/pon.md), [`pathways.ductbank`](../../reference/pathways/ductbank.md), [`pathways.microtrench`](../../reference/pathways/microtrench.md) |
| Routes and maps on real geography | 3 | Gap | No GIS input or output; routes are only within a modeled floor |
| Drawings and construction sets | 1, 2 | Covered | [`draw`](../../reference/draw/index.md), [`draw.sheets`](../../reference/draw/sheets.md), [`schematic`](../../reference/schematic/index.md); SVG, PDF and DXF out |
| Revisions and change review | 1, 6 | Covered | [`draw.store`](../../reference/draw/store.md) and [`draw.diff`](../../reference/draw/diff.md) |
| Reading a BIM or CAD model | 4 | Gap | DXF is written, never read; no IFC or Revit exchange |
| Division 27 specification text | 1 | Gap | Materials schedules exist; no specification sections |
| Test limits from the design | 5 | Covered | [`optical.testing`](../../reference/optical/testing.md), [`copper.testing`](../../reference/copper/testing.md) |
| Reading tester exports and OTDR files | 5 | Partial | [`optical.otdr`](../../reference/optical/otdr.md) reads SR-4731; acceptance from traces (#155) and tester CSV imports (#147) are open |
| Handoff to NetBox | 6, 7 | Partial | [`spaces.netbox`](../../reference/spaces/netbox.md) exports a layout, but not yet as NetBox 4.7 loads it (#122, #123, #132) |
| Owner standards as checks | 6 | Partial | Every module has checks; no way yet to state an owner's own rules |
| JSON in and out for every model | 7, 8 | Partial | Some models have `to_dict`; general serialization and schemas are #41 |
| Command line for pipelines | 7 | Partial | [`ictutils`](../../reference/commands.md) has five commands; more in #105 |
| Agents | 8 | Gap | The MCP server is #58, after #41 |
| Wireless, DAS, audiovisual, security | 1 | Gap | Not in scope yet |

## What cuts across the profiles

Reading the profiles side by side, a few needs repeat. These are inferences from the
profiles, so they share the profiles' assumptions.

1. **Trust.** Every profile signs, stamps, certifies or approves something. A number they
   can't trace to a standard is a number they can't use. The library's habit of citing a
   source for every value is its strongest asset, and the open validation issues (#77 to #85,
   #126, #136) are what turn "cited" into "checked".
2. **One model, many deliverables.** The designer, the BIM coordinator and the owner all lose
   time to copies that drift. The capacity plan and the drawing set already show the answer:
   numbers decided once, everything else derived.
3. **Meeting people where their files are.** Nobody will leave Revit, AutoCAD, LinkWare,
   their GIS or NetBox for a Python library. It earns a place by reading and writing what
   those tools read and write: DXF and PDF today; NetBox payloads that load; tester exports;
   IFC; and CSV and spreadsheets in and out.
4. **The person who doesn't write Python.** *Assumption:* most of profiles 1 to 6 don't write
   code day to day. They reach the library through `ictutils`, the website, a spreadsheet
   template, or a tool someone in profile 8 built. The command line and the JSON schemas
   matter as much as the API.
5. **Units on the page.** The library is metric inside, which is right. A US designer still
   reads trade sizes, feet and inches on a sheet. Imperial scales on
   [sheets](2026-12-10-h100-su-drawing-set.md) and the [`units`](../../reference/units.md)
   module are a start; inputs and schedules in imperial are the rest.
6. **Checks that read like review comments.** A review markup says what's wrong, where, and
   which rule it breaks. The library's checks already return messages like that, and making
   them one shape across the library is #128.

## Opportunities, ranked

Ranked by how many profiles each serves, how much it depends on work already done, and how
directly it turns the library's existing strength (cited, checked calculations) into
something a working engineer can hand over. The ranking is a proposal to argue with.

1. **Validate the data.** Finish #77 to #85, #126 and #136. Every profile's trust rests on
   it, and it's the condition for 1.0. *Serves all.*
2. **Serialization and schemas (#41).** JSON in and out for every model unlocks the command
   line, NetBox, the website, spreadsheets and the MCP server at once. *Serves 6, 7, 8, and
   through them everyone.*
3. **A NetBox handoff that loads (#122, #123, #132).** The design becomes the operator's
   record on day one, which is the owner's oldest complaint (*assumption*). *Serves 2, 6, 7.*
4. **Acceptance from the design (#70, #147, #155).** Read the tester's export and the OTDR
   files, compare each link with its designed budget, and write the report. Few tools close
   this loop (*assumption, to check against current tester software*). *Serves 5, 6.*
5. **Owner standards as checks.** Let an owner write their standard (maximum fill, rack
   clearances, labeling format, minimum fiber counts) as rules that run on any model, and
   report against it. Builds on one `Problem` shape (#128). *Serves 6, 1.*
6. **Spreadsheets in and out.** Read room, outlet and rack counts from CSV or Excel, and
   write schedules back. *Assumption:* this is where most designs start today. *Serves 1, 2.*
7. **`ictutils` for the rest of the library (#105).** Fill, PoE, splices and drawings at the
   command line, so profiles 1 and 5 can use the library without writing Python. *Serves 1,
   5, 7.*
8. **Imperial at the edges.** Trade sizes, feet and inches accepted as input and printed on
   schedules, with the metric value kept. *Serves 1, 3, 4 in the US.*
9. **A BIM exchange.** Read pathways, rooms and heights from IFC (or a Revit export), check
   them, and write the results back. Large, and it should wait for evidence that coordinators
   want it. *Serves 4, 1.*
10. **The MCP server (#58).** An agent that designs with the library's checks as its
    guardrail. Depends on 2 and 5. *Serves 8, and through it everyone.*

Specification text, GIS, wireless and audiovisual design are left off on purpose: each is a
large field with established tools, and nothing yet says it's where the library helps most.

## Open questions for working engineers

The ranking rests on the assumptions marked above. These are the questions that would test
them, to put to engineers in each profile, ideally in short interviews about a recent project
rather than a survey about software in general:

1. Walk me through your last project from brief to turnover. Where did you type the same
   number twice? Where did a number change late, and what did it take to update everything?
2. Which calculations do you do in a spreadsheet? Who wrote it, and how do you know it's
   right? Would a reviewer accept it?
3. What do you hand over, in which file formats, and to whom? What do you receive, and in
   which formats?
4. When the design and the installed plant disagree, how is it found, and by whom?
5. How are test limits set on the tester today? Have you seen a link pass the standard and
   still miss its design budget?
6. (Owners) How does your design standard reach designers, and how do you check that a
   design meets it? How do records get into your DCIM?
7. (BIM) What do you need from a telecom model that it doesn't carry today? Would you run a
   Python check from inside Revit?
8. Does anyone on your team write Python? If a tool were a command, a spreadsheet template or
   a website, which would you use?
9. Which of these would you pay for, or ask your firm to adopt: cited calculations, drawings
   from a model, a NetBox handoff, acceptance reports from the design?
10. What would make you distrust a number from this library?

Questions 1, 3 and 4 test the drift assumptions behind opportunities 2, 3 and 6; question 5
tests 4; question 6 tests 5; question 7 tests 9; and question 8 tests whether the command line
and website matter more than the API.

## Where it stops

The eight profiles are a sketch from published role descriptions and the maintainer's
experience, not from interviews, and real people will blur them. The pain points marked as
assumptions may be wrong, and some may be solved by tools not named here. The vendor and
trade press sources describe their own markets and have an interest in them. The coverage
table is a snapshot of the library on the date of this post and will date quickly. The next
step is the interviews: the answers should reorder the opportunities, and the profiles should
be revised with what engineers actually say.

## Learn more

- [The roadmap](../../roadmap.md), and its
  [tracking issue](https://github.com/eronlloyd/ictdesigntools/issues/149), where the order
  of the opportunities above is open for discussion.
- [`pathways.conduit`](../../reference/pathways/conduit.md),
  [`copper.poe`](../../reference/copper/poe.md) and
  [`network.rail`](../../reference/network/rail.md): the reference pages for the code above.
- [The command-line reference](../../reference/commands.md), and the
  [`ictutils` post](2026-12-07-ictutils.md).
- [A Division 27 drawing set for one DGX H100 scalable unit](2026-12-10-h100-su-drawing-set.md)
  and [planning a data hall from a GPU count](2026-12-09-planning.md): two jobs from the
  profiles above, worked end to end.
