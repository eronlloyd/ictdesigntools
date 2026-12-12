# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Before 1.0, any minor version may change the API.
Minor versions mark milestones (such as the drawing engine); patch versions carry the work in
between, including new data and functions that keep the API compatible.

## Unreleased

## 0.4.1 (2026-12-12)

The first API maintenance release after *Connections*, toward an API that agents can use
as well as people (#289).

### Added
- Closed sets of values as `Literal` types (#283), so type checkers, editors, agents and the
  JSON Schemas see the values a field takes: `spaces.racks` `Face`, `Airflow`, `FormFactor`,
  `RailWidthIn`; `cabling.assemblies` `Polish`, `Pins`, `Polarity`; `cabling.connections`
  `Side`, `CableStatus`; `cabling.splices` `SpliceKind`; `draw.shapes` `ArrowEnds`;
  `pathways.conduit` `SubductKind`; `optical.testing` `EventKind`; and each `Problem`'s
  `kind`. The tuples of values (`FACES`, `POLISHES`, …) are made from the types and stay.
  `serialize` reads a `Literal` field's values as its schema enum and checks them when
  reading, naming the field: `devices[0].face: expected one of 'front', 'rear', got 'top'.`
  The shipped schemas are unchanged. A splice's `kind` read from a record is now checked too.
- Type checking in CI (#282). mypy runs on every pull request through
  `scripts/typecheck.py`, against `scripts/mypy_baseline.txt`: the 706 errors in code written
  before the check, counted file by file. A new error fails CI, and so does a fixed one until
  the baseline is lowered, so the count only shrinks. The coding standard says how.
- `geometry.plan` (#288): `Box`, `Point`, `bounding_box`, `boxes_overlap` and `grow_box`, the
  plan geometry that `spaces.floor`, `spaces.hall` and `spaces.routes` lay out with, public
  instead of private to `spaces.floor`. `draw.route.crosses` (was `_crosses`) tells whether a
  run passes through a box, for `cabling.racksheet`. A test now fails when a module imports a
  private name from another package.
- One base class for the library's errors (#284): `ictdesigntools.errors.ICTDesignError`, a
  `ValueError`, also importable as `ictdesigntools.ICTDesignError`. All 31 error classes
  (`FillError`, `FiberError`, `OtdrError`, `SerializationError` and the rest) now derive from
  it, so `except ICTDesignError` catches everything the library rejects, and `except
  ValueError` and each module's own error work as before.

### Fixed
- Type errors in `pathways`, `copper` and `network` (#282): a data row without the
  quantity a calculation needs now raises `DataError` naming the row (new `data.required`)
  instead of failing later on `None`, and the mypy baseline drops from 628 to 605.
- `serialize` refuses `NaN`, `Infinity` and `-Infinity` when reading (#287), as it already did
  when writing: `loads` names the token, and `from_dict` names the field that holds one
  (`power_budget_w: expected a finite number, got nan.`).
- `to_svg` quotes the `class` and `data-hatch` attributes with `quoteattr`, so a value with a
  double quote can no longer end the attribute early (#286).

## 0.4.0 (2026-12-11)

The *Connections* milestone: see the [release post](https://docs.ictdesign.tools/blog/2026/12/11/0-4-connections/).

### Added
- GPU clusters built in NetBox, down to every port (#194). `network.netbox.superpod_build`
  puts every link of a generation's compute, converged Ethernet and out-of-band fabrics on a
  named interface, as NVIDIA assigns them, with a transceiver of the link's optic in each
  cabled cage; `to_netbox` exports it in bulk-import order and `counts` gives what a round
  trip should find. Device types now carry interface templates (`InterfaceTemplate`, with
  transceiver cages as module bays), and `data/racks.toml` gains the DGX and HGX systems,
  the GB200, GB300 and Vera Rubin compute trays, Quantum-2 and Quantum-X800 switches, the
  Spectrum SN5600 and SN2201, the UFM appliance, and Helios's tray and switch (provisional).
  `scripts/netbox_roundtrip.py` loads each generation into a live NetBox and compares; a
  nightly workflow runs it for every generation.
- TRACE rack sheets (#52): `cabling.racksheet.rack_sheet` draws racks front and rear from a
  TRACE record, to scale, with a gutter beside each rack and a bus over (or under) the row,
  stubs on lanes of their own, left-edge track packing in gutters and buses, exits ordered by
  the far end's height, at most 2 turns within a rack and 4 between racks, white casing where
  lines cross (or broken under-lines for DXF), color by plane, dash by media and weight by
  strand class, badges with each connection's specification and jacket color in words, net
  flags with TIA-606 identifiers for front-to-rear and out-of-view ends, unit numbers on both
  rails, port banks, IC and XC panel roles, a graphic scale and notes. `RackSheet.problems`
  checks for lines over equipment, the turn budget and track overflow; `details` names the
  devices that need a port-patch detail sheet; `table()` and `schedule_csv()` give the
  sheet's patching schedule. A new how-to guide, *Draw a TRACE rack sheet*, shows it.
  A short rack identifier that matches two racks is refused; options after `racks` are
  keyword-only. `cabling.crossconnect.cross_connect` stays for drawings from a `Plant`
  without a record.
- Model records (#41). Racks, rack types, device types, port templates, splice plans,
  assemblies, cables, network topologies and planning graphs have `to_dict()` and
  `from_dict()`, and `ictdesigntools.serialize` saves and loads any of them as JSON. Each
  record starts with `format` and `schema`, so a reader knows the model and migrates an older
  layout; fields keep their NetBox names and defaults are left out. Bad data raises
  `SerializationError`, naming the field by its path (`devices[1].device_type.u_height`).
  Each model's JSON Schema (`json_schema`, `schema_file`) ships in the package and on the docs
  site. See [model records](https://docs.ictdesign.tools/standards/records/).
- NetBox payloads (#41). `DeviceType.to_netbox()` gives the manufacturer, device type and its
  rear and front port templates with NetBox 4.5 port mappings; `PortTemplate.to_netbox()` and
  `Cable.to_netbox()` give port templates and a cable with its terminations and profile.
- `NETBOX_CABLE_PROFILES` and `Profile.netbox` (#123): the slug when NetBox has the profile,
  else `None`, so exports never send one NetBox refuses.
- Storage, in-band and out-of-band fabrics for the DGX SuperPOD (#190). The new
  `network.frontend` builds the converged Ethernet fabric (compute, storage and management
  leaves under spines, uplinks shared by weighted ECMP) and the out-of-band network (a 1 GbE
  switch per rack under OOB spines). `superpod_ethernet` and `superpod_oob` build them for
  GB300 NVL72, Vera Rubin NVL72 and Rubin NVL8 from new keys in `data/superpods.toml`, which
  the tests check against each reference architecture's Table 4. DGX Rubin NVL8's compute
  fabric is now one plane, as its Table 4 gives it, and no longer provisional.
- IEC names for fiber categories (#65). Every row of `data/fibers.toml` but G.651.1 gives its
  name in IEC 60793-2-50 or IEC 60793-2-10 (`B-652.D`, `A1-OM4`) and the name the IEC used
  before (`B1.3`, `A1a.3`), and `optical.media.fiber()` finds a category by either.
- `Channel.loss(fiber=...)` (#65) budgets a channel's fiber with a category's own maximum
  attenuation at the wavelength (`fiber="G.652.D"`, `"OM4"`) instead of the ANSI/TIA-568.3
  cabled maximum, and refuses a category whose mode doesn't match the cable.
- Return loss along a channel (#66). Each fiber part in `data/joins.toml` gives the least
  return loss of its mated pairs (ANSI/TIA-568.3 Annex A: 20 dB multimode, 40 dB single-mode
  UPC, 60 dB APC) and of itself (a splitter body, a fusion splice), with a source.
  `Channel.reflections()` lists them along one fiber path, by the polish of the plugs that
  meet each part, and `Channel.return_loss_db()` combines them.
- API consistency (#240). `Arc`, `Line` and `Text` take a `title`; `Dim` takes `style`, `title`,
  `meta` and `size` (its text height, the drawing's `font` when not set); `Earth` takes `style`
  (its stroke and width), `title` and `meta`. A named style gives a `Dim` its lines' stroke,
  width and dash and its text's color.
- Native arcs and clip paths (#240). `Group` has a `clip` box. SVG writes a `<clipPath>`, PDF a
  clip path and PNG a mask, so each clips the shapes as drawn; DXF cuts the geometry. SVG writes
  arcs and circles as `A` commands, and PNG picks the number of steps for an arc from its size
  on the page, so large circles stay round and small ones take fewer points.
- `draw.lower` (#240), the first step of the lowering pass: `lower()` turns a drawing into
  four primitives (`PathOp`, `TextOp`, `ClipOp` and `GroupOp`) with styles, dash patterns,
  hatch strokes and text baselines worked out once, and paths that keep arcs as arcs. No
  output uses it yet; the next steps move PNG, PDF and SVG onto it.
- One drawing font (#239). Every output sets text in DejaVu Sans 2.37, which now comes with
  the package (`draw.text.FONT_FILE`, about 740 kB): the SVG names it first, PDFs embed it (so
  `⌀` and other symbols print instead of a box) and PNGs draw with it. `draw.text` reads its
  widths from the font itself, so labels fitted there fit in every output; `has_glyph` says
  whether the font draws a character.
- Multi-line `Text` (#239): a newline starts a new line, `line_spacing` (1.2 by default) times
  the size below, and `valign` places the lines by the top of the capitals, the middle, the
  last baseline or the first. Every output sets text on the same baselines
  (`draw.text.baselines`); DXF writes several lines as MTEXT.
- Hatches in every output (#237). A `Style(hatch=Hatch("ANSI31"))` on a `Rect`, `Circle` or
  `Polygon` is drawn in SVG, PDF and PNG as strokes over the fill, lined up with the native
  HATCH that DXF writes: ANSI31 to ANSI38, AR-CONC, AR-SAND, DOTS, EARTH, GRAVEL and NET, from
  the new `data/hatches.toml` (AutoCAD's metric definitions, as ezdxf publishes them), at the
  hatch's scale and angle and in its AutoCAD color. `draw.hatches()` lists them.
- Line types (#238). `Style(linetype="CENTER")` draws a line in a named line type in every
  output: CONTINUOUS, DASHED, HIDDEN, DASHEDSPACED, CENTER, PHANTOM, DOT, DASHDOT, BORDER and
  DIVIDE, by their AutoCAD names and to ISO 128-2 proportions (dashes 12 and long dashes 24 times
  the line's width, gaps 3 times), from the new `data/linetypes.toml`. SVG and PDF get dash
  arrays, PNG cuts the line, and DXF defines the line types to ISO proportions and scales each
  line by its width (`ltscale`). `draw.linetypes()` lists them and `linetype_pattern()` gives
  one. `dash=True` keeps the library's own short dash in SVG, PDF and PNG; in DXF it is now the
  ISO DASHED scaled to the drawing's line width.
- Visual regression tests for the drawing engine (#236): ten reference drawings drawn as PNG and
  compared with golden images under a pixel tolerance, with an overlay of what changed when one
  fails. `ICTDESIGNTOOLS_UPDATE_GOLDEN=1` regenerates them ([contributing](docs/contributing.md#visual-tests)).
- TRACE 1.0 (draft), the library's standard for documenting rack connections (#49), in a new
  *Standards* section of the docs: the record, TIA-606 identifiers, five views (row bedsheet,
  rack sheet, detail sheets, path trace, patching schedule), equipment, corridors, routing,
  encoding, bundles and net flags, polarity, sheets, and which rules the library checks.
- TRACE records (#49, #41). `cabling.trace` reads and writes the record a TRACE set is drawn
  from, as TOML for people or JSON for programs (`load`, `loads`, `dumps`, `save`), with a JSON
  Schema (`schema()`, published as `docs/standards/trace-1.0.schema.json`). A record holds
  planes, its own device types, racks by TIA-606 identifier and every connection by port.
  `Trace.problems` checks it against the TRACE rules, each problem naming its rule, including
  duplex channels where transmit doesn't meet receive; `identifier` and `label` give TIA-606
  labels; `schedule` and `schedule_csv` the patching schedule; `path` a channel's hops with
  the connection count, and `path_drawing` its path trace sheet; `plane_colors` assigns plane
  colors from Okabe and Ito's palette; `rack_list` and `plant` the library's own models.
  A blog post introduces TRACE, drawn by `examples/blog/trace.py`.
- A stress-test harness for the planning tool, `scripts/planning_stress.py`: eleven synthetic
  cases from one B200 SU to a GB200 build past the reference fabric, each composed, test fit,
  drawn and run through N−1, with tool checks (invariants that must hold for any case), a
  design grade from A to F, and `results.json` and `report.md`.
- Construction-document sheets (#55). `draw.sheets` puts drawings on sheets as a set:
  ISO A, ANSI and ARCH paper with a bordered frame and zone references; standard metric and
  imperial scales only (`scale`, `fit_scale`) and a graphic scale; `View`s that fold a drawing
  onto the sheet at its scale, keeping its look in sheet millimeters, cropped (lines and
  outlines cut at the edge) and with annotative text; a title block in the NCS Uniform
  Drawing System's order with RCDD and PE stamp zones and a revision block from
  `draw.store.Revision`; UDS sheet numbers (`sheet_number`, `parse_number`) and set order; a
  cover sheet with the sheet index, "sheet n of N", notes, legends and `Table`s that split
  across columns; `SheetSet.check` for malformed, repeated or out-of-order numbers, views that
  don't fit their scale, and text and lines too small to print; and `SheetSet.pdf` for the
  whole set. `examples/sheets/h100_su.py` draws a 23-sheet Division 27 set for one NVIDIA
  DGX H100 scalable unit in a fictional colocation hall, its fiber cabling after Corning's H100
  Cabling Guide (AEN185) with Corning and NVIDIA part numbers, with a how-to guide and a blog post,
  the first in the blog's new *Research* category (see the contributing guide).
- Storing drawings. `draw.store` saves a drawing's model (shapes, groups, components, styles,
  layers and `Meta`) as canonical JSON (`save`, `dumps`) and loads it back exactly (`load`,
  `loads`): keys sorted, numbers rounded to a millionth, defaults left out, components written
  once, so the same drawing always gives the same bytes and SHA-256 (`content_hash`). A file
  carries a format name, a schema version (older schemas are migrated, newer refused), the
  library version, the hash and a `Revision` (name, issued, by, note, parent hash). A `.svg`
  keeps the model inside it (`svg_with_model`), so an issued SVG can be compared shape by
  shape later. `draw.diff.compare` reads stored files, and `DrawingDiff.log()` gives the
  change log as plain data for a register or JSON. Label ownership and tolerance rounding in
  `draw.diff` are now deterministic, so a stored and reloaded drawing compares as unchanged.
  A feature post offers two stored revisions of the data hall and their change log to
  download, written by `examples/blog/storing_drawings.py`.
- Visual diff of drawings. `draw.diff.compare(old, new)` compares two versions of any
  drawing (or anything with a `drawing()` method: a schematic, a chart) shape by shape, within
  a tolerance, and groups the changes by the part they belong to (its `Meta` id or title, with
  the labels on it): added, removed, changed, or a part replaced by another in its place.
  `moves=True` tells a part a diagram's layout only moved (same `Meta` data, same look) from
  one that changed, and draws a moved part's old shapes where it is now so only the
  difference shows. A part that kept its shapes is fitted with one move, turn and scale and
  marked *moved*, *rotated* or *scaled*, with a `Motion` that says how (`"9 m right, 2.27 m
  down; rotated 180°"`) and an arrow from where it was to where it is; a part renamed for its
  new place (a cabinet moved to another row) is one part relocated. `DrawingDiff.drawing()`
  draws the comparison for every output: the
  unchanged in gray, the old in blue, the new in red, a revision cloud and numbered delta
  around each change and a key, each change on a layer of its own with its old and new sides
  as sublayers, so a PDF viewer or Inkscape switches them; moves wait on a hidden layer.
  `raster_overlay` compares two images pixel by pixel for drawings made elsewhere (needs
  `ictdesigntools[png]`). A feature post and `examples/blog/visual_diff.py` compare
  revisions of the data hall (one with a cabinet moved to another row) and of the campus
  network.
- Planning a data hall from a compute requirement (#197, #198, #199). The new `planning`
  package has a `Requirement` (a system of `data/superpods.toml` and its GPUs, nodes or SUs,
  a BICSI 002 availability class, phases and site limits) and modules that `compose` it into
  a `spaces.capacity.CapacityPlan`: `Compute` and `Network` (racks, fabric switches and
  fibers), `Hall` (computer rooms of rows and their area), `Power` (UPS modules, redundancy
  and power blocks, electrical rooms per path), `Cooling` (CDUs, air and liquid blocks,
  mechanical rooms) and `Support` (entrance and telecommunications rooms, staging, the floor).
  Every number they set is an assumed parameter citing the module and data it came from. The
  new `data/planning.toml` holds the availability classes F0 to F4 (unverified, from a
  restatement of the standard), rack data for DGX H100, H200, B200 and GB200 NVL72, and
  planning defaults. A how-to and `examples/planning/size_hall.py` show it.
- Planning test fits (#201). `planning.fit.fit_layout` lays a capacity plan out on a floor
  as a `spaces.floor.Layout`. Rooms with rows get hot and cold aisle pairs with fronts on
  tile edges, the entrance, telecommunications and support rooms a column beside them, and
  path A's and path B's electrical and mechanical rooms opposite sides. Every rack is placed
  in a rack group per row, tagged with its phase, under an overhead tray. The layout is
  checked by `Layout.check`, and `drift` compares it with the plan: racks per row, each
  room's area and the floor's. Sweeps and searches take `fit=True` and score the fitted floor
  (`fit_floor_m2`). `spaces.floor.SPACE_KINDS` gains computer, electrical, mechanical and
  support rooms.
- Planning review sets (#202). `planning.review` draws a plan and its test fit for review:
  the floor plan with section and elevation marks, a section through the hall, a row
  elevation, the power single line (utility, switchgear, each path's transfer switch,
  generator, UPS modules and distribution), the cooling and network schematics, the capacity
  stack and an option comparison. `review_set` gives them by file name and `review_pdf` as one
  PDF, each drawing fitted to a tabloid sheet.
- Planning graphs (#203). `planning.graphs` turns a plan into space, power, cooling and
  network graphs of plain data, with `single_points_of_failure`, `disjoint_paths` and
  `failure` and `n_minus_1` (the UPS capacity left against the IT load when power nodes
  fail). Graphs export as JSON, to NetworkX, and as cells for Topologic (`topologic_cells`,
  `to_topologic`).
- Planning case files (#204). `planning.case` reads a study from one TOML file (the
  requirement, module settings, sweep ranges, objectives and weights), runs it (`run`: the
  sweep, the Pareto front, the chosen option and its N−1 failures) and writes the option
  table, the chosen plan file, a Markdown summary, the review set and the power graph
  (`write`). `ictutils plan CASE.toml` does it in one step, and exits 1 when nothing is
  feasible. `examples/planning/dc2.case.toml` is the worked case, `notebooks/planning.ipynb`
  walks it, and a feature post introduces the planning tool. `CapacityPlan.to_dict` and
  `dumps` write a plan as TOML that `loads` reads back to an equal plan.
- Planning sweeps (#200). `planning.sweep` composes a requirement over every combination of
  requirement fields and module settings (`Hall.racks_per_row`), checks and scores each
  option (floor area, area per MW, facility load, UPS modules and CDUs, stranded power and
  cooling, halls), and gives the Pareto front, a weighted ranking, a table and CSV, and a
  bisection `search` for the smallest or largest setting that fits. `spaces.capacity.report`
  now checks the spaces on a floor against the floor's area.
- Charts in the drawing engine (#206). `draw.chart` draws `BarChart`s, grouped, stacked or
  across the page, and `LineChart`s over numbers or labels, with round ticks (`nice_ticks`),
  gridlines, a legend, value labels, a title and notes, in a fixed, color-blind-safe
  palette. Each series goes on its own sublayer of `data`, beside the standard `grid`,
  `labels` and `notes` layers, so PDF and SVG viewers can toggle it; bars and points carry
  hover text and a `Meta` for interactive pages, and `group()` places a chart on any sheet.
  No new dependencies. A how-to guide and `examples/charts/charts.py` chart the DGX SuperPOD
  fabrics' fiber per GPU, switches by tier and lit fiber against scalable units.
  The fabric example's fiber-per-GPU chart is now two `BarChart`s.
- AMD Helios, provisional (#191). `data/superpods.toml` gains an `amd-helios` row (72 MI455X
  a rack, three 800G scale-out ports per GPU, an assumed three-tier fabric of 128-port
  switches), and `data/optics.toml` 800GBASE-DR8 and SR8 on MPO-16. The fabric example adds a
  chart of lit fibers and scale-out bandwidth per GPU by generation, and the guide a section
  on Helios and its assumptions.
- Every NVIDIA DGX SuperPOD compute fabric, DGX H100 to Vera Rubin NVL72 (#190).
  `network.rail.rail_optimized` takes leaves per rail, planes, three tiers (spine-leaf groups
  under core groups, as GB200 has) and a spine count; `superpod` builds a generation from the
  new `data/superpods.toml` at a number of SUs. The tests check each against every size its
  reference architecture tabulates: H100, H200 and B200 (Table 4), B300 XDR, GB200 (leaves,
  spines and core switches), GB300 and Vera Rubin NVL72 (two planes). B300 NDR and Rubin NVL8
  are provisional. A `super-spine` tier is added above the spines. The fabric example draws
  GB200 and Vera Rubin and compares every generation's switches, cables and fiber.
- Building capacity plans (#193). `spaces.capacity` reads one TOML file of a building's
  numbers (design basis, rack profiles, floors, and spaces with rows built in phases), each a
  parameter with its owning discipline, status (assumed, proposed, confirmed) and source.
  `report` works out IT and facility load, heat to air and liquid, airflow and liquid flow,
  UPS modules and CDUs for N to 2N+1, row density in kW/m and kW/ft, and each rack's load on
  its footprint, by row, space and building up to a phase, and checks power, cooling, the
  utility, density, floor rating, area, telecommunications rooms per floor, references and
  confirmed values without a source. `view` gives each discipline its figures with the
  parameters behind them, `register` the open assumptions by owner, and `diff` what changed
  between revisions. `data/capacity.toml` holds the fluids and the room rule, cited. A how-to
  guide and `examples/capacity/plan.py`, with two revisions of an example plan, show it.
- Fiber for GPU cluster fabrics (#189). `network.rail.rail_optimized` builds a
  rail-optimized, non-blocking fabric after NVIDIA's DGX SuperPOD reference architectures,
  each device in a rack; its switch, cable and transceiver counts match NVIDIA's published
  tables for DGX B200 (NDR) and DGX B300 (XDR), which the tests check. Links take an `optic`
  from the new `data/optics.toml` (connector, fibers held and lit; the XDR rows are
  assumptions, flagged), and `topology.fiber_runs` adds up links, connectors, fibers lit,
  strands and trunks between tiers or racks. `topology.group` gathers like devices for
  drawing, `from_topology` labels links with the fibers they light and tabulates them by
  tier, and `schematic.models.from_fiber_runs` draws the schedule rack to rack. A how-to
  guide and `examples/schematic/ai_fabric.py` show it.
- Cross-connect maps (#186). `schematic.models.from_plant` draws a `cabling.connections`
  plant room by room: each rack's devices, every cable by its media, numbered and labeled at
  each end with the ports it lands on, a cable schedule (ends, assembly or type, length,
  status), and duplex circuits traced end to end with `Plant.duplex`. What `Plant.problems`
  finds and every circuit that does not cross are numbered in red. A how-to guide and
  `examples/schematic/crossconnect.py` show it.
- Logical network diagrams (#185). `network.topology` holds a network's switches tier by
  tier (core, distribution and access, or spines and leaves), the links between them and the
  VLANs they carry; `from_graph` turns a `network.clos.leaf_spine` fabric into one. `check`
  works out each switch's oversubscription against its tier's limit in `data/network.toml`
  (Cisco's 20:1 access and 4:1 distribution guidance; 3:1 for a leaf) or the topology's own,
  and reports a switch with no uplink or, with `redundant=True`, uplinks to one switch only,
  a VLAN an uplink drops and a VLAN never named. `schematic.models.from_topology` draws it
  with the problems numbered in red. A how-to guide and `examples/schematic/network.py` show
  it.
- A blog post on telecommunications bonding (#178, #179), with `building-risers.pdf`: the
  bonding and backbone risers of one building, with switchable layers.
- Backbone risers, modeled and drawn (#179). `spaces.backbone` holds a building's spaces,
  riser pathways and backbone cables. `check` reports a cable longer than TIA-568 lets its
  media run (`data/backbone.toml`), a riser filled past NEC Chapter 9 (by
  `pathways.conduit`), a space with no backbone, and, with `diverse=True`, a room reached on
  one path or on paths that share a riser. `schematic.models.from_backbone` draws it as a
  riser: rooms by floor, a shaft for each pathway with a lane per cable, a cable schedule and
  each riser's fill. A how-to guide and `examples/schematic/backbone.py` show it.
- TIA-607 bonding, modeled and drawn (#178). `spaces.bonding` holds a building's rooms, their
  busbars (PBB, SBB) and what each bonds (panelboard ACEG, building steel, racks by RBC,
  pathways, a mesh bonding network or SBG), and its TBBs, TBC and BBCs. `check` sizes each
  TBB from its length and the TBC and BBCs from the largest TBB, and reports a missing PBB,
  a room without a busbar or off the backbone, undersized conductors, missing BBCs and
  unbonded equipment. `schematic.models.from_bonding` draws it as a riser with the problems
  numbered in red. New symbols `BuildingSteel` and `BondingGrid`, an `RBC` conductor and
  `Bond(rated=False)`. Sizes are in `data/bonding.toml`, flagged to be checked against
  TIA-607. A how-to guide and `examples/schematic/bonding.py` show it.
- An IEC 60617 look for schematics (#161, M6): `Schematic(symbols="iec")` draws a circuit
  breaker as a switch with a cross and a disconnect as a disconnector, a switch with a bar,
  in the diagram and its legend; `SYMBOL_LOOKS` lists the looks. The forms come from public
  descriptions of IEC 60617, not the standard, and need validation. The topic guide's
  gallery shows them.
- Downloads for the schematics post that show its layers: `class3-single-lines.pdf`, both
  Class 3 diagrams with switchable layers, and a cabling view of the telecom diagram with
  *Bonding* and *Notes* hidden. `examples/schematic/class3.py` gains `pdf()` and `hide()`.
- Line weights and CAD layer names for schematics (#161, M6). `Element.main()` draws an
  element's lines at the schematic's `main_mm` (0.7 mm) against `stroke_mm` (0.35 mm), and
  `Schematic.route(main=True)` a route; both widths must be in the ISO 128 series
  (`LINE_WIDTHS_MM`). `Schematic.save(path, ncs=True)` and `to_dxf(ncs=True)` name the DXF's
  layers by the US National CAD Standard (`NCS_LAYERS`, `ncs_layer`); `draw.dxf.to_dxf`
  takes `layer_names` for any mapping. Bonding busbars and conductors move to the
  *power/bonding* layer.
- TIA-606 identifiers and TIA-607 bonding on telecom single lines (#161, M6). Rooms,
  cabinets, patch panels, links and routes take `ident`, a `Space`, `Rack`, `Panel` or
  `Cable` from `identifiers` or its text, parsed and kept in `Meta`;
  `Schematic.check_identifiers()` reports missing and repeated identifiers and what an
  administration class asks for, and can flag them on the checks layer. New symbols:
  `Demarc`, the demarcation point; `Busbar` (PBB, SBB, RBB) and `Bond` (TBB, TBC, BBC). The
  Class 3 telecom example uses them.
- Ratings and device numbers on power single lines (#161, M6). Power symbols take their
  ratings as keywords (`Breaker(trip_a=600, frame_a=800, poles=3, aic_ka=65)`,
  `Transformer(kva=300, primary=480, secondary="208Y/120", z_pct=5.75)` …) and draw them in
  the usual form; panelboards and rack PDUs draw them inside, under their name. Any element
  takes `device`, its IEEE C37.2 device function number, drawn opposite its label and listed
  in the legend; `power.device_functions` names them from the new
  `data/device_numbers.toml`. `power.Feeder` is a line labeled with its conductors, raceway
  and length.
- `schematic.legend` (#161, M6, standards conformance): `Schematic.legend()` adds a framed
  legend of every symbol the schematic uses, once each, drawn small beside what it means;
  `Schematic.notes()` adds numbered general notes, wrapped and framed under it. Elements
  describe themselves through `Element.legend()` and `legend_text`; `telecom.media_name`
  names a cable type in words; `Schematic.bounds()` gives the extent of what is placed. The
  Class 3 example draws both.
- `examples/schematic/class3.py`: a data hall's power and telecom single lines in a BICSI 002
  Class 3 configuration (N+1 generators and UPSs, A and B paths to dual-corded cabinets;
  diverse entrances, redundant cores and dual-homed cabinets), shown in the schematics post,
  which now covers the complete package.
- Documentation for `schematic` (#161, fifth milestone): a how-to guide, [Draw a single line
  diagram](docs/howto/schematics.md); a topic guide, [Schematics](docs/topics/schematics.md),
  with a gallery of every element and its anchors; and [Coming from
  schemdraw](docs/topics/schemdraw.md). `examples/schematic/feeder.py` and
  `examples/schematic/gallery.py` draw their images.
- `schematic.models`: single line diagrams drawn straight from the models (#161, fourth
  milestone). `from_rack_power` (a rack's feeds, PDUs, buses and loads, and its draw against
  its budget, from `spaces.racks`), `from_poe` (a switch's budget and supply and each powered
  device on its own home run, from `copper.poe.budget`) and `from_channel` (a channel's
  equipment, panels, splices and cables left to right with its loss, from
  `cabling.channels`). The models' problems are drawn in red on the checks layer.
  `Schematic.route()` joins two anchors with orthogonal runs that keep clear of the blocks
  placed, as a `telecom.Route`; `telecom.media_shapes()` draws a cable by its media; `Label`
  takes a `style`. `examples/schematic/from_models.py` draws a diagram from each model.
- `schematic.power`: power symbols for single line diagrams, after IEEE 315 (#161, third
  milestone). Two-terminal `Breaker` (with a draw-out form), `Fuse`, `Disconnect`,
  `Transformer` (with `primary` and `secondary` anchors) and `Battery`; the sources
  `Utility` and `Generator`; the blocks `TransferSwitch` (`normal`, `alternate` and `load`
  anchors), `UPS` (rectifier and inverter, optionally with its battery), `Panelboard` (a bus
  with `tap1` … `tapN` anchors) and `RackPDU`; and `Ground`. Labels now keep clear of a
  symbol drawn inside an element, such as a transformer's windings on a vertical line. The
  power single line example and the schematics post use the new symbols.
- `schematic.telecom`: telecom symbols for single line diagrams (#161, second milestone).
  `Room` (a dashed frame on the spaces layer, tinted and captioned by its kind from
  `spaces.floor.SPACE_KINDS`), `Cabinet`, `PatchPanel` (fiber, copper or MPO ports),
  `Switch`, `Carrier` (a cloud), `SpliceClosure`, `Outlet`, and `Link`, a cable drawn by its
  NetBox cable type: fiber in its TIA-598 jacket color around a dark core, copper plain, coax
  dashed, with a slash and count for several cables. A placed label now defaults to the right
  of any element placed going up or down, blocks included, so it keeps clear of the chain.
  The backbone and entrance-to-rack examples and the schematics post use the new symbols.
- `schematic`, a new package for single line diagrams and schematics drawn in code, with an
  API that follows schemdraw (#161, first milestone). A `Schematic` places each element where
  the last one ended, in the direction it is given; elements chain `right()`, `left()`,
  `up()`, `down()`, `theta()`, `at()`, `to()`, `tox()`, `toy()`, `length()`, `anchor()`,
  `drop()`, `hold()` and `label()`, and `push()`/`pop()` branch and come back. Placed
  elements expose their anchors (`box.south`, `line.end`). The generic elements are `Line`,
  `Arrow`, `Gap`, `Box` (sized to its text, kept upright), `Dot` and `Label`, and `Element`
  and `Element2Term` are the bases for symbols of your own. A schematic is a `draw.Drawing`
  on the standard layers (boxes on equipment, lines on cabling, labels on each element's
  labels sublayer), written as SVG, PDF or DXF, with `save()` choosing by extension; element
  ids and data go into `Meta` for interactive pages. A blog post, *Single line diagrams in
  code*, shows a power single line, a backbone and one circuit's path, drawn by
  `examples/schematic/single_line.py`.
- Layers in every output, from one model in `draw`. A shape is on its own `layer`, else its
  named style's (the new `Style.layer`), else its group's; a slash makes a sublayer
  (`"cabling/fiber"`). `Layer` gains `label`, `visible`, `printable` and `locked`, and
  `Drawing.layer_of()` and `Drawing.layer_tree()` give every output the same answer. PDF writes
  optional content groups that viewers can switch, nested, shared across pages and kept by a
  `to_reportlab` drawing on a canvas of your own; SVG writes Inkscape layers
  (`inkscape:groupmode="layer"`, labels, `data-layer`, hidden and locked layers); DXF carries
  each layer's label, visibility, printing and lock, with sublayers as `cabling-fiber`.
  `to_svg`, `to_reportlab`, `pdf_file` and `pdf_pages` take `layers=False` to leave them out.
  `standard_layers()` names the layers the library's drawings share, bottom to top (frame,
  spaces, grid, underfloor, equipment, pathways, power, cabling, labels, dimensions, checks,
  notes), and floor plans, hall elevations and sections, rack elevations and views,
  cross-connects, splice diagrams, bedsheets and channel drawings now use them. Annotations
  go on a sublayer of what they annotate (`annotation("cabling")` is `"cabling/labels"`,
  stacked over its parent's other sublayers), so rack names, aisle widths and tray tags show
  and hide with their racks, spaces and trays; the top-level labels, dimensions and notes
  layers keep what annotates the sheet as a whole. A blog post,
  *Layers in every drawing*, shows them with a layered PDF of the data hall.
- `draw.png`: drawings as PNG images through Pillow, the new `png` extra
  (`pip install ictdesigntools[png]`). `png_file()` and `to_image()` draw every shape the
  engine has at a resolution in dpi, or scaled to `width_px` for a floor plan drawn at full
  size, supersampled so lines and text are smooth, with see-through fills, dashes, rotated
  text and themes.

### Changed
- `Dim` and `Earth` default to the standard layers `dimensions` and `spaces` instead of `DIM`
  and `EARTH` (#240), so a drawing's layers list only standard names. Name `layer="DIM"` to
  keep the old one. Stored drawings are schema 2: the store reads schema 1 files, keeping their
  old layers, and their hashes still match the files as they were written.
- A cropped sheet view is now a `Group` with a `clip` (#240). Shapes are clipped whole, text
  that crosses the edge is cut instead of dropped or kept, and the outline that used to run
  along the cut edge is gone. `View.place` returns the view's items unclipped, with its box.
- SVG output draws the primitives of `draw.lower` (#240) instead of each kind of shape, so
  `draw/svg.py` no longer knows about rectangles, rings or dimensions. The SVG is the same
  byte for byte on every drawing in the docs. With it, all three of SVG, PDF and PNG draw
  from one pass over the shapes.
- Drawings resolve a shape's look faster (#240): `Drawing.style` finds a shape's resolved
  style by its own values instead of building a `Style` to look it up, 5 times faster on
  30,000 shapes. SVG output of the H100 set is about 10% faster.
- PDF output draws the primitives of `draw.lower` (#240) instead of each kind of shape. An
  `Arc` is now a true curve (Bézier curves, a quarter turn each) instead of a 72-step
  polyline, and rectangles, circles and lines stay reportlab's own, so files draw as before
  and take as long to write.
- PNG output draws the primitives of `draw.lower` (#240) instead of each kind of shape, so
  `draw/png.py` no longer knows about rectangles, rings or dimensions, and a component placed
  many times is worked out once. Rounded corners are drawn smoother (18 steps a corner, from 8);
  everything else draws as before, and a drawing of 30,000 shapes draws about 5% faster.
- One port per interface on equipment (#256). A duplex interface is one port with two
  positions (1 transmit, 2 receive), as TRACE's new rule E-7 asks, so a label names it once and
  a path trace names the lane: `LEAF-1 Eth1.1` reaches `SRV-1 P1.2`, the server's receive,
  instead of looking like a mispatch onto a second port. `cabling.connections.Plant` lets a
  port with several positions take as many single-position plugs, in order (a duplex cord's
  two LC plugs on one interface), and `Trace.problems` checks such an interface's two lanes
  for P-2. The sample record's switch and server use duplex ports.
- TRACE records are JSON only (#257). `.trace.json` is the one canonical form, so there is no
  second copy to drift: `cabling.trace` drops its TOML reader and writer, `dumps` and `save`
  take no format, and the sample record is now `row-a.trace.json`. The standard's rule R-7 asks
  for one canonical format.
- PDF drawings build about 20% faster (#240): the writer makes reportlab's shapes through
  subclasses that skip its check of every attribute as it is set, so 30,000 shapes take 1.55 s
  instead of 1.95 s. reportlab's own classes still check for any other code.
- The TRACE post and the standard's Annex A now describe Splice.me's color rule (4.7) correctly:
  cable faces in black and white, and splices that may be colored, but never by the fiber
  color code.
- PNG pages draw about twice as fast (#233): the supersampled canvas is a whole number of
  pixels to each one and is averaged down (`Image.reduce`) instead of resampled with Lanczos,
  the same picture at full size (under 0.01% of pixels differ on the H100 set) in about a third
  of the time. The H100 set's 23 pages take 5.4 s instead of 12.6 s, or 2.6 s with `png_files`.
  Turned labels are drawn once each into their own box and turned, a quarter turn exactly,
  instead of on a square tile: 6,000 of them take 0.8 s instead of 1.7 s.
- Text is fitted to DejaVu Sans instead of Helvetica (#239). DejaVu is about 7% wider, so
  `fit_size`, `truncate` and `wrap` give smaller or shorter labels and boxes sized to their text
  are a little wider. Text is centered on the height of its capitals in every output; the SVG
  sets it on its baseline rather than with `dominant-baseline`. The splice diagram's fiber
  column is 25 mm wide (from 24 mm), so every spare label still fits.
- `draw.png` draws text in the bundled font by default and no longer looks for a system font:
  `draw.png.FONTS` is gone, and `font=` still takes another file. PNG text no longer kerns, so it
  is as wide as the PDF's and as `draw.text` says. DXF text heights are the font's capitals and
  its `Standard` style names `DejaVuSans.ttf`.
- PNG output draws a drawing too big to supersample at once in bands instead of refusing it, so
  the 258-rack GB200 test fit writes 3,000 px wide (3,000 × 8,616) in 3.5 s; only the finished
  image is limited to 40 million pixels (#233).
- PNG files write about 2.5 times faster: `png_file` compresses at zlib level 6 instead of
  searching for the smallest file (`optimize=True`, still there), for files 1% larger.
  `compress_level` sets the level, and `palette=True` reduces a page to 256 colors, about a third
  of the bytes for a line drawing. `png_files` draws many drawings, such as a sheet set's pages,
  in worker processes. The H100 example set now builds in 6 s instead of 25 s on four cores
  (#232, #235).
- Drawings write faster: each distinct look (a shape's own values over its named style and the
  theme) is worked out once and shared, so SVG output of a 30,000-shape plan takes about a third
  less time and `draw.diff.compare` about a fifth less (#234).
- The contributing guide and `AGENTS.md` ask that every pull request tick the boxes it
  completes in the issues it touches, and say what is still open
  ([issues and pull requests](docs/contributing.md#issues-and-pull-requests)).
- The draft rack and interconnect drawing standard is renamed from REIR to TRACE (#49):
  every connection in a TRACE drawing can be traced end to end.
- PNG output leaves out hidden layers (`Layer(visible=False)`), as SVG and PDF show them.
- American spelling throughout, so key terms stay consistent (*fiber*, *meter*, *color*,
  *center*, *catalog*). This renames public API; the next release is a minor version:
  - `cabling.catalogue` is now `cabling.catalog`, with `Catalog` (was `Catalogue`),
    `HOUSING_COLORS`, and `catalog=` arguments to `read()`, `channel()`, `spec_sheet()` and
    `kit_sheet()`. The command-line `catalogue` command is now `catalog`, and the example is
    `examples/catalog/make_catalog.py`.
  - `parts.plugs.catalogue()` is now `catalog()`.
  - `optical.grid`: `Slot.centre_thz` and `centre_nm` are `center_thz` and `center_nm`,
    `slot_at(center_thz=...)`, and `FLEX_CENTRE_STEP_GHZ` is `FLEX_CENTER_STEP_GHZ`.
  - `network.roadm`: `PathResult.fibre_loss_db` is `fiber_loss_db`, and `neighbours()` is
    `neighbors()` there and in `draw.graph`.
  - `optical.budget`: the fiber item's key is `"fiber"` (was `"fibre"`).
  - `pathways.pull`: `utilisation` is `utilization`.
  - `draw.layout.centred()` is `centered()`.
- A spelling test (`tests/test_spelling.py`) fails on British spellings in code, data and
  docs; the coding standard explains the policy.
- Loss constants come from one place (#127). `data/components.toml` has a cited
  `[[loss_allowance]]` table, and `optical.components` reads it under distinct names:
  `TIA_568_3_MAX_CONNECTION_DB` and `TIA_568_3_MAX_SPLICE_DB` (0.75 and 0.3 dB, the
  ANSI/TIA-568.3 maxima channels budget with) and `PLANNING_CONNECTION_DB` and
  `PLANNING_SPLICE_DB` (0.5 and 0.1 dB, the library's own planning values link budgets use),
  with `loss_allowance()`. The old names, `cabling.channels.CONNECTION_LOSS_DB` and
  `SPLICE_LOSS_DB`, `optical.interfaces.CONNECTION_LOSS_DB` and `SPLICE_LOSS_DB`, and
  `optical.budget.CONNECTOR_LOSS` and `SPLICE_LOSS`, are deprecated aliases, removed in the
  next release.

### Deprecated
- `Line(color=…)` and `Ring(color=…)` (#240) are now `stroke`, as on every other shape. The old
  keyword and the `color` attribute still work and warn with `DeprecationWarning`; they go in
  the next minor version. Positional calls are unchanged, and `draw.store` reads files written
  with the old names.

### Fixed
- `spaces.floor`: rows facing east and west get aisles (#124). `Layout.aisles()` finds the
  hot and cold aisles between them (the west row first), so `perforate()` places tiles in
  their cold aisles, a perforated tile there is no longer reported as outside one,
  `spaces.hall.Containment` finds its aisle, and the check that rows across an aisle start
  and end together runs along y.
- `ictutils channel --preset` checks the power budget at the preset's own wavelength (the
  new `PowerPreset.wavelength_nm`), not the worst loss of the listed wavelengths, and says
  which (`Path attenuation 2.71 dB at 1310 nm`, and `wavelength_nm` in the JSON); a preset
  without one (`custom`) still takes the worst listed (#125).
- `ictutils catalog -o` removes sheets an earlier run left for SKUs no longer in the list,
  and its docs no longer claim the files move into place all at once (#125).
- `cabling.catalog.from_part_number` names the part number in an assembly's errors, which
  began with an empty name (#125).
- `cabling.catalog.Problem` has a `table` (`sku` or `kit`), so a kit's row 1 is no longer
  mistaken for the first SKU; `ictutils catalog` reports `sku row 2` or `kit row 1` and puts
  `table` in the JSON (#125).
- Every code example in the docs runs as a reader would run it. The visual diff post shows a
  relocation with a self-contained example, not by importing an example script from
  `examples/blog`; the storing drawings post reads its downloads by their bare names; the
  python blocks around `--8<--` snippets carry their imports; and the schematics how-to's save
  calls are a session that runs. The docs tests now run every `pycon` page and `python` block
  in an empty folder holding the downloadable files, and the contributing guide and
  `AGENTS.md` make runnable, correct examples a rule.
- PNG output drew rounded rectangles with a spike at each corner: `rect_points` started each
  corner's arc a quarter turn late.
- `cabling.channels`: `loss()` at a wavelength no longer counts RJ45 couplers and jacks as
  fiber mated pairs.
- `spaces.hall.row_elevation` drew rows mirrored: it now reads left to right as seen from the
  face drawn.
- `spaces.routes.route` counts the drop at the far end when it picks the shortest route,
  no longer joins overhead and underfloor pathways at a shared point, and works with
  pathways that share a name (`Drop.index`).
- `spaces.netbox`: a round trip keeps each space's kind (an entrance room no longer comes back
  as an equipment room), heights and minimum area, each rack's clearance, and rack types the
  library does not publish; rack names are made unique, so racks no longer share devices.
- `spaces.floor.capacity` keeps a row's clearances off racks already placed, and a power
  pathway no longer counts as the cable pathway over a rack.
- `spaces.hall`: an underfloor zone no longer catches the racks over it, and a telecom
  pathway may run through several ICT pathway zones that meet.

### Added
- Docs: a blog with a post for each milestone (0.1, 0.2, 0.3 and 0.4 so far), each with its
  objectives, what it added, sample code run as tests, and drawings made with the library
  (`examples/blog/milestones.py`); a *New features* post on splice diagrams, with a PDF
  (`examples/blog/splice_diagrams.py`); a living *New features* post on `ictutils`, whose
  console examples are run as tests; a *New features* post on cable assemblies
  (`examples/blog/assemblies.py`); *New features* posts on the drawing engine, with a
  leaf-spine fabric, a GPON split plan and a cross-connect (`examples/blog/drawing_engine.py`),
  and on data hall design; posts tagged by package, with a *Posts by package* page listing the
  packages still without one; cross links between the posts, guides and reference pages, and
  tests that every relative link in the docs resolves and every post has a package tag; and a
  roadmap page, tracked in #149. The contributing guide and `AGENTS.md` ask for a post and a
  roadmap update at the end of every milestone, a post for every package, package tags and
  cross links, and describe feature posts. `scripts/docs_images.py` also writes the PDFs the
  docs link to.
- `copper.pinouts` (#74): T568A and T568B wiring on an RJ45's pins, the 10/100BASE-T and
  1000BASE-T signals and PoE Alternative A, B and 4-pair polarity on each, `crossover()`,
  and `pinout_drawing()`: each scheme's plug with its wires in order, and a pin table.
- `copper.testing` (#74): certify a twisted-pair link from a field tester's readings.
  `certify()` grades each worst-case reading against the channel or permanent link limit,
  marking results within the tester's accuracy as `PASS*` or `FAIL*`, applies the 3 dB rule to
  return loss, finds opens, shorts, reversed and crossed pairs in a wire map (`wire_map()`),
  and checks the tester's TIA-1152-A accuracy level (`accuracy_level()`, `can_certify()`).
- `copper.budget` (#74): RF level budgets for coaxial distribution. A chain of `Run`s,
  `Split`s, `Loss`es and `Gain`s gives the level at the outlet across the band and its tilt,
  checked against a DOCSIS modem's receive window (`downstream()`), and the transmit level a
  modem needs to reach the network (`upstream()`).
- `copper.interfaces` (#74): BASE-T Ethernet from 100BASE-TX to 40GBASE-T with the
  categories each runs over and how far, DOCSIS 3.0 levels, and SDI from SD to 12G with the
  loss at half the clock that receivers equalize. `assess()` checks a twisted-pair link (its
  category, length and channel limits) or a coax run, and `sdi_reach_m()` gives a cable's
  reach. Data in `data/copper_interfaces.toml`.
- `cabling.channels` takes twisted pair (#74): copper cords, horizontal `Bulk` cable punched
  down on the new Category 5e, 6 and 6A jacks (`parts.joins`, kind `jack`), and couplers.
  `problems()` checks categories (a channel performs at its weakest part), lengths and
  connections; `copper_check()` checks the channel or permanent link limits;
  `loss(mhz=...)` and `channel_drawing(mhz=...)` give its insertion loss at a frequency.
- `copper.components` (#74): twisted-pair connecting hardware by category (the IEC 60603-7
  or IEC 61076-3 part unscreened and screened, frequency, insertion loss per connection,
  untwist limit), `mated_category()` for the weakest of mated parts, and six coaxial
  splitters with insertion loss by port and band, return loss and isolation. Data in
  `data/copper_components.toml`; the connection losses move there from `copper_links.toml`.
- `copper.poe` bundles (#135): `bundle()` works out the temperature rise at the center of a
  powered bundle in open air, tray or conduit, from each cable's I²R loss and a thermal
  resistance calibrated to TSB-184-A, and checks it against the 15 °C rise, the cable's
  rating and NEC Table 725.144 (with the 0.3 A exemption, the two-pair factor and the LP cable
  to use instead). `max_bundle()` finds the most cables that pass, and
  `derated_horizontal_m()` how far the heat shortens a link.
- `copper.media`, the first part of copper cabling (#74): twisted-pair Categories 5e, 6 and
  6A with their ANSI/TIA-568.2-D limits across frequency (insertion loss, NEXT, PSNEXT, ACRF,
  PSACRF, return loss, delay, skew and DC resistance), derated for length, temperature and
  finer-gauge cords; Categories 7, 7A, 8 and 8.2 with their ISO/IEC classes, frequency and
  lengths; shielding codes; and five coaxial cables (RG-6, RG-59, RG-11, LMR-400) with their
  published attenuation by frequency. Data in `data/copper_cables.toml`.
- `copper.transmission` (#74): channel and permanent link limits for Categories 5e, 6 and 6A
  across frequency (insertion loss, NEXT, PSNEXT, ACRF, PSACRF, return loss, delay, and
  Category 6A alien crosstalk), and `check()`, which estimates a planned link of `Span`s from
  its parts and checks insertion loss, delay, skew, length, cords, connections and that every
  part meets the target category. `combined_cord_length_m()` gives the MUTOA cord length.
  Data in `data/copper_links.toml`.
- `copper.poe`, the first part of PoE power planning (#135): PSE Types 1 to 4 and PD
  Classes 0 to 8, the PSE power that delivers a device's power over its real cable (gauge,
  length, temperature, cords, two or four pairs), with current per pair set, voltage at the
  device and cable loss; and a switch's budget by class allocation or by draw, with the ports
  it would deny by priority, the supply's AC input, UPS VA and heat. Data in `data/poe.toml`.
- A coding standard for people and agents in the contributing guide, with `AGENTS.md` pointing
  to it. CI now runs `ruff check` and `ruff format --check`, with more rules: comprehensions,
  simplifications, naming, pytest style, no `print()` in the library, and no module-level import
  of an optional dependency.
- Docs: a generated reference page for every data file, with each table, its rows and their
  sources, and a "provisional" note where values are still being checked against the
  standard (#89). A test fails when a public module, class or function has no docstring;
  `tests/docstring_baseline.txt` lists the older ones still to document.
- `examples/` has an index (`examples/README.md`) and a script for every drawing in the docs:
  `channel/draw_channel.py` (the tutorial's channel), `racks/cabinet_views.py` (a cabinet's
  views with clearances, and its elevations with ports), and `floor/data_hall.py`, which now
  also exposes its drawings. `scripts/docs_images.py` redraws every docs image from them, and
  the tests fail while an image is out of date. They also run every example script.
- `draw.Style.opacity`: a fill's opacity, in SVG and PDF.

- `spaces.floor`: floor plans laid out from code (#109). A `Floor` has an outline, keepouts
  (columns, electrical gear and its working space, cooling units), a `Structure` load rating,
  and `Grid`s. A tile grid gives TIA-606 locations (`AJ06`) and a column grid gives bay names
  (`B-2`). A `Space` marks a TIA-942 or TIA-569 area (MDA, IDA, HDA, ZDA, EDA, entrance room,
  TR, TE, WA). A `Layout` places racks in rows as NetBox rack groups, with role, status,
  tenant, tags and facility ID, and holds overhead and underfloor `Pathway`s. `Layout.check`
  finds racks off the floor, on a keepout or overlapping, blocked clearances, fronts off the
  tile grid or out of line, racks outside their space, floor overloads, and racks with no
  pathway. `aisles()` measures hot and cold aisles. `capacity()` and `pack()` find how many
  racks fit, in hot and cold aisle pairs, before any is placed. `floor_plan()` draws it all
  with grid labels, a legend, a north arrow and a scale bar. New how-to: "Lay out a data hall",
  with the example script `examples/floor/data_hall.py`.
- `spaces.floor`, more of #109: `Structure` takes the access floor's concentrated and rolling
  loads, checked per caster. A floor's `code` gives TIA-606 rack identifiers
  (`Layout.identifier`, `1DC.AJ06`). `Space.served_by` and `SERVED_BY` follow the TIA-942
  cabling hierarchy, `Space.parent` nests one space in another and `min_area_m2` sets a size.
  `Layout.perforate()` places perforated tiles in cold aisles. A `Pathway`'s `service` is
  telecom or power, kept `Layout.power_separation_mm` apart. `check` also finds tile seams,
  overlapping or small spaces, the wrong source space, perforated tiles outside cold aisles,
  telecom too close to power, and rows across an aisle that do not line up. `capacity` takes
  rows facing east and west, and `pack(axis="y")` packs them. `floor_plan` adds `routes`,
  `drops`, `dimensions`, `hierarchy`, `labels="identifier"` and `title`.
- `spaces.hall`: the data hall in height (#113). `CoordinationZone` keeps a volume for one
  trade, its kind (`ZONE_KINDS`: ICT pathway, power, sprinkler, lighting, ductwork,
  structure, clearance) setting what may be inside; `CoordinationZone.over(space, ...)`
  takes its outline from a space and follows it when the space moves. `Containment` closes a
  hot or cold aisle. `tiers` stacks pathways over one route. `Keepout` gains `z_min_mm` and
  `z_max_mm` for lights, sprinklers, ducts and beams; overhead keepouts no longer keep racks
  off the floor. `check_heights`, part of `Layout.check`, finds racks over the clear height
  or their containment, pathways clashing with racks, crowding the ceiling, a light or a
  sprinkler, tiers too close, and zones holding what they keep out, with defaults and their
  sources in `data/clearances.toml` (`[[overhead]]`) and the rest set on `Heights`.
  `row_elevation` and `section` draw a row front or rear and a cut across the hall with the
  raised floor, pathways in section, zones, containment and levels; `floor_plan(sections=...)`
  marks the cuts and draws zones and containment. New how-to: "Coordinate a data hall in
  height", with `examples/floor/hall_views.py`.
- `spaces.hall`, more of #113: `row_elevation` draws each rack's cable drops and their
  waterfalls from the tiers over it (`drops=True`) and the containment's doors;
  `ElevationMark` and `floor_plan(elevations=...)` mark row elevations on the plan, and
  `SectionLine.sheet` and `ElevationMark.sheet` put sheet references in the bubbles; the plan
  draws containment doors. `check_heights` also finds containment with no aisle between its
  rows or on an aisle of the other kind.
- `spaces.routes`: where racks drop out of their pathways (`drops`), the shortest cable route
  between two racks through the pathway network with its horizontal and vertical length
  (`route`), and the route from every rack to one (`lengths`).
- `spaces.netbox`: a layout as NetBox locations, rack roles, rack groups, rack types, racks and
  devices (`to_netbox`), with each rack's place on the plan in custom fields, and back again
  (`from_netbox`).
- `spaces.rack_views`: a rack or cabinet in plan, left and right side, front and rear views,
  and all five on one third-angle sheet (`rack_views`), with door swings and tinted,
  dimensioned clearance zones (#56). `frame()` gives the outer size and rail positions, with
  typical values for what a rack type leaves out. `DeviceType.depth_mm`, also in
  `data/racks.toml`, sets how far a device reaches back from its rail.
- `spaces.clearances` and `data/clearances.toml`: the TIA-569 front and rear clearances, a
  generic cold-aisle layout, and NEC 110.26 working space by voltage and condition
  (`working_space()`), each with its source. `zones()` turns a clearance into rectangles
  around a footprint.
- `ictutils`, the command-line utilities (#105), also run as `python -m ictdesigntools`:
  `catalog` (check a SKU list or build a catalog), `budget` (an optical power budget for a
  path attenuation), `channel` (a channel's loss budget and checks from TOML, optionally against
  equipment) and `grid` (DWDM and CWDM channels). Every command takes `--json` and `-` for
  standard input, and exits 0 on a pass, 1 on a failed check and 2 on bad input, for pipelines
  and CI. `cabling.catalog.channel()` builds a channel from part numbers and join slugs. New
  pages: a generated command-line reference and the how-to "Check designs in a pipeline with
  `ictutils`"; an example channel in `examples/channel/link.toml`.
- `cabling.catalog`: catalogs of cable assemblies and channel kits from code (#103).
  `part_number()` and `from_part_number()` encode every field of an assembly in a part number
  (`2LCU-2LCU-OS2-3M-B`, `MPO8AM-8LCU-OS2-5M-A-L0.5`) and parse it back; `read()` builds a
  catalog from TOML or CSV SKU rows and `[[kit]]` channel kits, reporting rows it can't build
  (`check()`: APC on multimode, a polish on copper, an MPO without pins, twisted pair over
  100 m); `spec_sheet()` and `kit_sheet()` draw a landscape page per SKU with the drawing, the
  specification, performance from IEC 61753-1 grades and TIA-568.3 attenuation, and a title
  block; `write()` puts an index (CSV, HTML), an SVG per sheet and a multi-page PDF in a folder.
  New how-to: "Generate a cable assembly catalog", and an example script with a SKU list,
  `examples/catalog/make_catalog.py`.
- `draw.pdf.pdf_pages()`: a multi-page PDF of page-sized drawings, each at 1:1.
- A `GitHub release` workflow publishes a GitHub release for every version tag, with that
  version's changelog section as its notes (`scripts/release_notes.py`). It can be run by hand
  for an older tag.
- `cabling.splices.jacket()` gives the TIA-598 premises jacket color for a fiber cable type
  (yellow singlemode, orange OM1 and OM2, aqua OM3 and OM4, lime green OM5), from new `jacket`
  rows in `data/fiber_colors.toml`.

### Fixed
- `spaces.hall`: a telecom pathway counted as "wholly inside" an ICT pathway zone when it only
  touched one in plan. It must now lie within the ICT zones, one or several side by side, end
  to end.
- `spaces.netbox`: an entrance room came back from NetBox as an equipment room (both are ER).
  Each space's kind now travels in the custom field `space_kind`.
- `spaces.floor.Grid`: column grids past Z lettered their lines A again; they go on AA, AB.
- `cabling.catalog`: channel kits of multimode fiber were budgeted at 1310 and 1550 nm. Kits
  and `ictutils channel` now default to 850 and 1300 nm for multimode (`wavelengths_for`).
- `channel_drawing()`: when a cord's split was shorter than its bend (a short drawn length,
  as kits draw them), the cord curved past its plug's boot and doubled back, leaving a stub
  beyond the joint. The bend now ends inside the split.
- `parts.plugs.plug_side()`: boots now taper from the plug to the cord, wide end at the plug,
  whatever the cable's size (an RJ45's boot widened towards its thick cable). The RJ45 plug is
  drawn clear, with its gold contact blades and the four pairs behind them showing through, and
  its latch as a molded lever with the shoulders that catch in the jack, like the LC's.
  The SC plug shows its key on top, as its mating face does.
- Catalog sheets: table headings and rows are centered in their boxes (text is placed by its
  middle), and the title block's values sit clear of its rules.
- `cabling.channels.Channel.loss()` counted every adapter of a duplex (or wider) port as a
  mated pair in series, so a duplex LC channel through two panels was budgeted 4 × 0.75 dB
  instead of 2 × 0.75 dB. A fiber path crosses one adapter of each pair; `testing.loss_limit()`
  and `acceptance()` change with it.

### Removed
- `optical.fiber`, the first prototype of the fiber module: nothing used it, and
  `optical.media` (fiber categories) and `optical.grid` (WDM grids, including the CWDM
  wavelengths it listed) replace it.
- The empty `cabling/twistedpair.py`; twisted pair will be part of the `copper` package.

### Changed
- `cabling.splices.splice_diagram` and `bedsheet` draw cable faces, headers and page borders in
  neutral grays only (pure black text, a gray header fill), so the faces are black and white as
  the Splice.me proposal's rule 4.7 asks; the headers had a warm tint and some labels a warm
  gray. Tests now check rules 4.5 and 4.7 on every sheet.
- Clearance zones in the rack views and floor plans are semi-transparent red, the usual
  convention. Electrical working space is semi-transparent orange.
- The ANSI/TIA-568.3 cabled-fiber attenuation maxima that `cabling.channels` budgets with now
  live in `data/fibers.toml` with their source, and `optical.media.cabling_attenuation_db_per_km()`
  gives them. `cabling.channels.ATTENUATION_DB_PER_KM` stays, built from the data.
- `cabling.assemblies.assembly_drawing()` draws the cable in its TIA-598 jacket color too
  (copper: the assembly's `color`, else gray), inside a thin dark outline as channel drawings
  draw it.
- `cabling.channels.channel_drawing()` draws each cable and cord in its jacket color (copper
  stays gray), and replaces the "(not to scale)" on a coiled run's dimension with one "Not to
  scale" note for the whole drawing.
- The splitter limits in `data/components.toml` now cite ITU-T G.671 (11/2025), which
  superseded the 05/2025 edition; every value was checked and is unchanged.
- `optical.fibers` is now `optical.media`, so the copper categories can match it as
  `copper.media`; nothing has been released under the old name.

### Added
- A documentation site, built with Zensical for https://docs.ictdesign.tools and organized as
  Django's is: getting started (overview, installation and a tutorial that plans a DWDM path),
  topic guides, how-to guides, an API reference generated from the docstrings for every public
  module, release notes from this changelog, and contributing notes. A *Docs* workflow builds
  it strictly on every pull request and deploys it to GitHub Pages from `main`.
  `scripts/docs_reference.py` generates the reference pages and navigation, and the tests fail
  when they are out of date or when an example in the docs stops working.
- `network.roadm`: ROADM networks. `Roadm` nodes (add, drop and express filter chains, with a
  pre-amplifier and booster), `route_and_select()` for the common architecture, fiber `Link`s
  by category, and a `Network` with line degrees, shortest routes by length and `path()`:
  filter loss and narrowed passband, fiber loss, OSNR, received power, latency, and the
  channel's power after every event. `path_drawing()` draws a path as a span diagram over a
  power-level chart, and `to_graph()` hands the network to `draw.graph`.
- The README lists the optical modules added since 0.3.
- `optical.grid`: WDM wavelength grids. ITU-T G.694.1 fixed DWDM grids (12.5, 25, 50 and
  100 GHz from 193.1 THz) and flexible-grid `Slot`s (center n × 6.25 GHz, width m × 12.5 GHz),
  the 18 G.694.2 CWDM wavelengths, the O to U spectral bands, frequency and wavelength
  conversion, and `check_plan()` for overlapping slots or slots outside a band.
- `optical.filters`: a WDM `Filter` (mux, demux, OADM, WSS) from data-sheet values, with
  cascaded insertion loss, the narrowed 3 dB passband of a chain (super-Gaussian shapes),
  `check_passband()` against a signal's width, crosstalk into a dropped channel, and the
  ITU-T G.671 limits for a 1 × X WWDM mux/demux.
- `optical.testing` and `data/inspection.toml`: acceptance criteria worked out from a
  `cabling.channels.Channel`: Tier 1 loss limits per wavelength for one-, two- and
  three-cord references (with an optional connector grade), the OTDR events to expect (position,
  loss, and reflectance by return loss grade), bidirectional splice averaging, IEC 61300-3-35
  end-face inspection against Tables A.1 to A.3, and `acceptance()` with lines for a test
  plan.
- `optical.osnr`: OSNR along a chain of amplified `Stage`s (span loss, then an `Amplifier`
  with its noise figure and gain), from the ASE each amplifier adds in the 0.1 nm reference
  band, summed in linear terms with an optional transmitter OSNR; per-channel power from a
  total, amplifier output limits, and `check()` against an amplified interface's required
  OSNR with a margin.
- `optical.interfaces` and `data/interfaces.toml`: transceiver interfaces with cited limits
  (ITU-T G.959.1 10G application codes P1S1-2D1, -2D2a, -2D2b, P1L1-2D1, -2D2, and OIF
  400ZR), and `assess()`, which checks a planned link against one: attenuation range (or a
  note that an amplified interface is limited by OSNR), chromatic dispersion at each end of
  its wavelength range, and the chance that DGD exceeds its tolerance.
- `optical.dispersion`: chromatic dispersion and PMD along a link of `Span`s, each a length
  of an `optical.media` category with optional compensation. CD adds linearly as a range
  from the category's bounds, PMD in quadrature, and `check()` compares both with a
  receiver's tolerances and gives the CD margin.
- `optical.components` and `data/components.toml`: connector attenuation grades (B, C, D;
  Bm, Cm) and return loss grades (1 to 4; 2m) from IEC 61753-1, the ITU-T G.671 limits for
  1×X and 2×X splitters (insertion loss range, reflectance, directivity, uniformity), and
  `combined_return_loss_db()` for several reflections together.
- `cabling.channels.Channel.loss(grade=...)` budgets mated pairs at an attenuation grade's
  97 % maximum instead of the ANSI/TIA-568.3 0.75 dB.
- `optical.media` and `data/fibers.toml`: optical fiber categories with their published
  limits: ITU-T G.652.B/D, G.653.A/B, G.654.A to E, G.655.C to E, G.656, G.657.A1/A2/B3 and
  G.651.1, and the OM1 to OM5 multimode categories. Each gives the maximum cable attenuation
  by wavelength (the narrowest range that holds it), dispersion bounds (from the bounding
  curves, or from the zero-dispersion wavelength and slope), the PMD link design value and how
  it grows with length, mode field diameter, cable cut-off, macrobending limits and multimode
  bandwidth. `fiber()` reads names written any common way (`G.652.D`, `g652d`, `OM4`), and
  `for_bend_radius()` lists the categories rated for a bend.
- `optical.budget.LossInput(fiber=...)` takes the attenuation coefficient from a fiber
  category at the link's wavelength.
- `cabling.channels.Channel.polarity()`: a channel of array trunks, cassettes, adapters and
  duplex cords as `cabling.polarity` parts, with its TIA-568.3-E method named. `problems()`
  adds what that finds (transmit meeting transmit, pins, APC in key-up to key-up adapters),
  and `channel_drawing()` labels array trunks with the descriptor, such as
  `U1 / Type-B / KU-KD / M-M`. Cassettes in `data/joins.toml` carry their rear adapter's
  keying: Type-A cassettes key-up to key-up (method B), U1 key-up to key-down.
- `cabling.channels`: whole cable channels, equipment port to equipment port. A `Channel` is
  `Equipment` ports, cable `Assembly`s, `Bulk` cable (bare fiber or pigtail ends, for
  splicing) and `Part`s from the join library, each optionally in a patch panel named by its
  TIA-606 identifier; cassettes turn round to suit the plugs that enter them. `problems()`
  finds plugs meeting plugs, sockets meeting sockets, connectors that do not fit, more plugs
  than ports, APC meeting UPC in an adapter, and splices not between bare fiber. `loss()`
  budgets fiber, mated pairs, splices and splitters with the ANSI/TIA-568.3 maxima.
  `channel_drawing()` draws parts and plugs at 1:1 and cable lengths to scale, winds runs over
  `coil_over_m` into a coil marked with the length, gives each part an optional dimension
  line (`dims`) and the channel's total length, and can add the loss table.
- `parts.joins` and `data/joins.toml`: adapters (LC, SC, SN, MPO and MMC in key-up to key-down
  or key-up to key-up, RJ45 coupler), MPO-to-LC cassettes (Type-A and U1 transitions), PLC
  splitters 1:2 to 1:32, and fusion (40 and 60 mm sleeves) and mechanical splices, each with a
  side view, the mated pairs and splices it adds, and its sources.
- `cabling.polarity`: array polarity as TIA-568.3-E builds it. `method()` makes a duplex
  channel by method A, B, C, U1 or U2 from its trunk, adapters (key-up to key-down or key-up
  to key-up), fiber transitions (Type-A, U1, U2) and duplex cords. A `Channel` of any parts
  traces each lane end to end and reports transmit landing on transmit (duplex or parallel),
  pinned meeting pinned or unpinned meeting unpinned, APC meeting flat plugs, and APC plugs in
  key-up to key-up adapters. `descriptor()` gives a line for badges, such as
  `U1 / Type-B / KU-KD / M-M / APC`.
- `identifiers`: names for spaces, racks, panels, ports, cables and patch cords in the
  ANSI/TIA-606 forms (`1DC.AD02-35:01`, near `/` far for cables, near `\` far for cords),
  with campus and building prefixes, port ranges and sub-panels. Each parses back from its
  string unchanged. `panel_unit()` and `panel_of()` name a panel by its top-most unit counted
  from the bottom of the rack (or by the rails' own numbers in a rack numbered top-down), and
  `check_class()` says what an administration class 3 or 4 identifier lacks.
- `parts.plugs`: detailed connector plugs for drawings where detail earns its place. Each plug
  in `data/plugs.toml` (LC, SC, SN, MPO, MMC, RJ45 and F) has a side view (`plug_side`) and
  a mating-face view (`plug_face`) as engine components. Faces look as a person sees them:
  the colored housing with its opening shaded and the latch or key end on, white ferrules
  with cladding and core, an MT ferrule's dark face with fibers as light points numbered from 1
  (unused places faint; an MPO-8 uses the outer four of each side), steel guide pins or dark
  holes, an RJ45's gold contacts in their slots with pin 1, and an F connector's hex nut. Side
  views have ribbed boots. Housings take the TIA-568
  connector colors (`tone_for` a NetBox cable type and polish). Ferrule, pitch and contact
  sizes cite their sources; plug bodies are proportions for drawing and each row lists them
  under `schematic`. `catalog()` draws every plug for review.
- `draw.route.s_curve`: a smooth S between two points, leaving and arriving level, for cable
  legs and bundles.
- `draw.route`: orthogonal connector routing in pure Python. `orthogonal()` finds the
  shortest route of horizontal and vertical runs around boxes, with a cost per bend, by A* over
  a sparse grid of the boxes' sides and any channel lines given; `nudge()` spreads parallel runs
  that share a line `spacing` apart, keeping each route's ends in place.
- `cabling.crossconnect`: `cross_connect(plant, racks, face)` draws rack elevations in a row
  with every cable between ports on that face routed through the channels between racks and
  over their tops, dropping from each port to the unit line below it, with parallel runs spread
  apart. Cables are colored by their NetBox color (else by cable type), titled with what they
  are, and carry a `Meta` of kind `cable` for interactive drawings; cables with an end not on
  the face are listed in the description.
- `cabling.connections`: cables between ports, as NetBox models them. `Cable` has NetBox's
  `a_terminations` and `b_terminations` (front or rear ports, by device and port name),
  `type`, `status`, `label`, `color`, `length` and `length_unit`, and optionally the
  `Assembly` it is built from. A `Plant` holds devices by name (or `Plant.from_racks`) and their
  cables. `problems()` finds unknown devices and ports, ports cabled twice, plugs that do not
  fit a port (including NetBox's polished types such as `lc-apc`), and connector counts or
  positions that differ from the ports'. `trace()` follows one lane across cables and through
  each device's front-to-rear port mappings, as NetBox's cable trace does, and `duplex()` says
  whether a duplex channel crosses so transmit meets receive.
- `cabling.assemblies`: cable assemblies (patch cords, trunks and breakouts) modeled as NetBox
  models cables. `Assembly` carries NetBox's cable fields (`type`, `length`, `length_unit`,
  `label`, `color`) and a NetBox 4.5 cable `Profile` (`single-1c12p`, `trunk-2c1p`,
  `breakout-1c8p-8c1p`; shuffle profiles are refused for now), its two ends (connector,
  polish and pins), breakout legs and TIA-568 polarity (type A, B or C). `lanes()` maps each
  lane from end A to end B, connector and position, so paths can be traced lane by lane.
  `spec` gives spec sheet rows, `bom` bill of materials lines, and `assembly_drawing` a side
  view with the lane map. Generic assemblies come from `data/assemblies.toml`, each citing its
  source.
- `cabling.connectors`: connector footprints from `data/connectors.toml` (RJ45 keystone, LC,
  SC, SN, MPO, MMC and F, each with its panel cutout, a cited source and its NetBox port type)
  as engine components, one SVG `<use>` target and one DXF block per connector. A port is a
  NetBox port, one connector: each LC is its own port, two to a duplex adapter drawn once;
  MMC, which NetBox has no type for, is `other` with the footprint named.
  `panel_layout` places ports on a panel face in rows and groups of six, centered in the rack
  opening, and says when they do not fit; `patch_panel` builds a panel face from its parameters
  (the same parameters give the same component, so a 24-port and a 48-port panel come from one
  function); `panel_drawing` draws one on its own.
- `spaces.racks`: device types take NetBox front and rear port templates (`PortTemplate`: a
  NetBox port type, a count, positions and a name pattern), loaded from `racks.toml` for the
  generic patch panels and fiber enclosures (48 LC to four MPO-12 in 1U). `port_map` and
  `DeviceType.port_mappings` pass front port positions through to rear port positions in
  order, as NetBox assigns them, and a device type whose positions differ is refused. `elevation(ports=True)` draws each device's ports on its face,
  each with a `Meta` of kind `port` (id `device-<i>-<front|rear>-port-<name>`, with the device,
  port name, type and side), and moves the label left of the ports.
- `draw` interactive script: a small tooltip with the part's title and data on hover and focus,
  in place of the browser's title text (`data-draw-tooltip="off"` keeps the browser's), styled
  by `.draw-tooltip` in `interactive_css()`.
- `draw.graph`: network topologies. `topology()` draws a graph from networkx (read by duck
  typing; networkx is never imported), node-link JSON (`edges` or the older `links`) or the new
  `Graph`, with nodes and edges styled by an attribute (`role`, `media`) in colors that follow
  in turn, labels from templates (`"{speed} · {length_m} m"`), a generated legend and a `Meta`
  carrying each node's and edge's attributes for the interactive script.
- Layouts: `layered()` puts nodes in rows by an attribute (`tier`, or a dict of layer → nodes
  as `networkx.multipartite_layout` takes) and orders each row to reduce crossings; `tree()`
  spreads a point-to-multipoint network such as GPON from its root; or any networkx `pos`.
- Edge routing: orthogonal, with each parent's drops sharing a bus and overlapping buses in
  separate lanes, for trees and sparse layered graphs; straight for meshes such as a Clos
  fabric (`routing="auto"` picks). Parallel edges merge with a count; directed edges get
  arrowheads.
- `Route`: node paths (as `nx.shortest_path` returns) or edge lists drawn over the graph, each
  in its own color, with `Meta` kind `route`, e.g. ECMP paths or working and protection;
  routes that share an edge are drawn side by side.
- `network.pon`: `gpon()` builds a split plan (OLT, splitter stages, ONTs, fiber lengths) as a
  graph; `ont_losses()` works out every ONT's link attenuation with `optical.budget` (fiber,
  splices, connectors, splitters on the path, cable margin) against a PON class's attenuation
  range, and writes `loss_db`, `margin_db` and `passes` on the ONT nodes for drawing.
- `network.clos`: `leaf_spine()` builds a two-tier fabric (with parallel uplinks and servers);
  `fabric_report()` gives each leaf's capacity, oversubscription, ECMP path count and the
  leaf-to-spine bisection capacity.
- `cabling.splices`: fiber splice plans and diagrams. `FiberCable` and `strand` give each
  fiber's buffer tube, color and stripe by the TIA-598 color code (fibers and tubes past 12
  take black, orange and green stripes; black takes yellow). `SplicePlan.join` splices runs of
  fibers from A-side to B-side cables into tray slots, filling each tray in turn; `check` finds
  fibers spliced twice or out of range, unknown cables and trays over capacity; `schedule` and
  `schedule_csv` give the splice schedule; and `splice_diagram` draws the plan as a sheet
  following the Splice.me proposal for a splice diagram standard: a centered title block, A and
  B cable faces in two upright columns with tubes, fibers and tray·slot in black and white,
  nothing but the splices between them (level at each face, two bends at most), one pitch
  throughout, and splices colored by destination cable rather than by the fiber color code.
  Spare fibers are listed on request, and each splice has `Meta` for the interactive script.
- `data/fiber_colors.toml`: the TIA-598 fiber and tube colors and stripes.
- `cabling.splices.Splitter`: splitters as equipment on a splice sheet, drawn in a column like
  a cable (Splice.me rule 4.4) with their inputs and outputs in place of tubes. Ports take the
  color code; `input(k)` and `output(k)` give port numbers for `join`, and `loss_db` gives a
  1×N PLC splitter's typical loss from `optical.budget`. `check` also finds splices that run
  from the wrong side. Splices are now colored by the pair of items they join.
- `cabling.splices.bedsheet`: every sheet of a network on one drawing (rules 5.1–5.4), each on
  a portrait A4 or Letter page (larger, the same for every cell, where a sheet doesn't fit),
  on a grid read left to right and top to bottom from the top-left. Splice ids are prefixed
  with the sheet number (`splice_diagram(id_prefix=...)`) so they stay unique.

### Changed
- `cabling.assemblies.assembly_drawing` draws detailed plugs at 1:1 by default, with each end's
  mating face enlarged, and breakout legs curving out of a furcation sleeve;
  `detail="simple"` keeps the plain bodies and panel footprints.

### Removed
- The empty `locations` and `projects` packages: `projects.management.Site` declared no field
  (`name = str`). Project planning returns as a designed module.

## 0.3.2 (2026-12-06)

### Added
- `spaces.racks`: racks and cabinets and the equipment in them, modeled on NetBox DCIM
  (`RackType`, `DeviceType`, `Role`, and `Device` at a `position` and `face`, with NetBox's
  field names) so a design maps onto NetBox without translation. Whole and half units, top-down
  numbering and unracked (0U) devices.
- `spaces.racks.check`: positions off the rails, overlaps on a face (a full-depth device takes
  both), units used and the longest free run on each face, equipment weight against the rack's
  rating, planned and maximum power against a budget, and airflow running against the rest of
  the rack (a warning).
- `spaces.racks.elevation`: front and rear elevations as an engine drawing, with unit numbers,
  devices colored by role and labeled to fit, full-depth devices shown from behind, problems
  outlined, and `Meta` on each device for the interactive script.
- `data/racks.toml`: generic racks, cabinets and equipment (patch panels, fiber enclosures,
  cable managers, shelves, switches, servers, a UPS, a PDU) and roles with colors.

### Changed
- The library is licensed under the Apache License 2.0 (with a NOTICE file) instead of MIT, in
  line with NetBox. Versions 0.3.1 and earlier remain available under MIT.

## 0.3.1 (2026-12-06)

### Added
- `draw.to_svg(classes=True)`: every shape with a named style also gets the class
  `<class_prefix><name>` (default `d-`), so a page's stylesheet can theme a drawing, e.g. for
  dark mode, over the colors written as attributes; `Ring` takes a `style` for this.
- `draw.to_svg(interactive=True)` and `draw.interactive_script()` / `interactive_css()`: a small
  dependency-free script, shipped in the package, that makes parts with a `Meta` id hoverable,
  focusable and selectable (a bubbling `draw:select` event with the part's id, kind and data),
  links them to page elements marked `data-draw-ref="<id>"` both ways, and with
  `data-draw-zoom` adds wheel zoom, drag to pan and double-click to reset. No inline code, so
  it runs under a strict Content-Security-Policy.
- `Hatch(outline=True)` keeps a hatched shape's boundary in the DXF, e.g. so CAD can snap to a
  bar's center.

## 0.3.0 (2026-12-05)

### Added
- `ictdesigntools.draw`, a drawing engine shared by the tools (#25): shapes (`Rect`, `Circle`,
  `Ring`, `Polygon`, `Polyline`, `Arc`, `Line` with arrowheads, `Text`, `Dim`, `Earth`) in
  millimeters by default with y down; `Group` with affine `Transform`s; `Component` drawn once
  and placed with `Use`; named `Style`s with `theme` overrides and CAD `Hatch`es; `Meta` (id,
  kind, data) for interactive pages; `Drawing.bounds()` and `.fit()`. Outputs: `to_svg` and
  `svg_file` with the standard library (components as `<defs>`/`<use>`, meta as `data-`
  attributes, no inline styles); `draw.pdf` (reportlab) and `draw.dxf` (ezdxf, components as
  blocks, native dimensions and hatches) as the optional extras `[pdf]` and `[dxf]`.
  `draw.text` estimates Helvetica widths to fit, truncate and wrap labels; `draw.layout` has
  grids, stacks, rack units (EIA/ECA-310) and convex outlines around circles.
- `microtrench.MICRO_CABLES`: typical micro cables (fiber count, OD, weight, installation
  tension) from AFL MicroCore (PP-1-00136 rev. 15) and OFS MiDia Micro GX (osp-166) data
  sheets, in `data/micro_cables.toml`; `MicroCable.of(product, way, cable_type)`, and
  `MicroCable.cable_type`, `.name`, `.weight_kg_per_m` and `.max_tension_n`.
- `TrenchResult.microduct_fills`: every MicroDuct with its cable or as a spare, and
  `JettingCheck.area_ratio` (fill by area); `TrenchResult.cable_lines` itemises the cables by
  kind, with `fibers_total` and `spares`.

## 0.2.0 (2026-12-05)

### Added
- FuturePath Flex in 2-, 4- and 6-way (12.7/10 and 18/14 mm) and 8-way (12.7/10 mm), from
  the Dura-Line Flex brochure (#15).
- `ictdesigntools.data`: product and reference data as TOML files in the package, one per
  family (`cables`, `nema_ve1`, `depth`, `duraline`), written as published with the unit in
  each key and a `source` on every row; `data.load`, `data.rows` and `data.value`. The cable
  types, NEMA load classes, burial depths and Dura-Line products now load from them (values
  unchanged). No new dependency: `tomllib` is in the standard library.
- `pathways.pull`: bends take an optional radius (`Section.bend(90, radius_m=0.6)`) and are
  checked for sidewall bearing pressure (one cable, two, three cradled, or a group) and the
  cables' least bend radius while pulled; `PullResult.bend_checks()`, `.utilization`,
  `.governing` (pulling tension, sidewall pressure or bend radius) and `.passes_all`.
  `PullSummary.passes` now covers all three limits.
- `CableLine` and `CableType`: optional `min_bend_radius_mm` and `max_swbp_n_per_m`.
- Cable tray pulls: `Section.rollers` (a straight on support rollers with its own friction,
  0.15 to start) and `Section.sheave` (a bend through free-turning sheaves that adds a fixed
  tension instead of multiplying it, with its radius checked for sidewall pressure), per
  Polywater's Pull-Planner guidance. `tray.calculate` and `calculate_lanes` take `run=` and
  pull each lane; `pull(..., inner_mm=None)` is an open tray (no weight correction or jam
  ratio).
- Tray load at the support span: `tray.LoadInput` (support span, default 12 ft; a NEMA VE 1
  load/span class from `LOAD_CLASSES`, 8A–20C, or a manufacturer's working load at its
  published span; optional tray weight) passed as `load=`. A rating applies at its span or
  shorter; at a longer span it is reduced by the square of the spans and
  `result.load_extrapolated` is set. `result.support_load_kg` adds the tray's weight.
  `rating_at_span()`.
- Duct bank: `DEPTH_REQUIREMENTS` (NEC Table 300.5 rigid metal 6 in, nonmetallic 18 in,
  under roadways 24 in, and a typical owner's standard) chosen with
  `DuctBankInput.depth_requirement`; `inp.required_depth_mm` and `inp.depth_source` name the
  basis. `result.spares` lists conduits with no cables.
- Microtrench cover: `COVER_REQUIREMENTS` (examples from published standards: 12 in under
  asphalt roadway per LA County 1050-0 and San Diego SDG-165, 55 mm per City of Toronto)
  chosen with `TrenchInput.cover_requirement`; `inp.required_cover_mm`, `inp.cover_source`,
  `result.bottom_of_trench_mm`.
- Microtrench cables: `MicroCable(product, way, od_mm, label, fibers)` in
  `TrenchInput.cables`, one per MicroDuct; `result.jetting` checks cable OD / MicroDuct ID
  against Dura-Line's 50–75% jetting fill ratio, and the issues say which way to resize.
  `Product.microducts`.
- Cable type `fiber-osp`: loose tube outside plant fiber, 6–72 fibers (Corning ALTOS data).

## 0.1.0 (2026-12-05)

The pathway modules are metric-native and take typed values only; URL formats and form
handling moved to the website. This changes their API throughout.

### Added
- `units`: exact conversion factors and helpers between metric and imperial.
- `pathways.sizes`: conduit trade sizes keyed by metric designator (27 is trade size 1).
- `CableLine.of` and `CableLine.custom`; `SubductSpec.preset` and `SubductSpec.custom`;
  `Section.straight`, `.bend`, `.up` and `.down`; `microtrench.Product.make`.
- Validation in the dataclasses' constructors, so invalid values raise `FillError` wherever
  they come from.
- `network.subnet.calculate` also takes an `ipaddress` interface.

### Changed
- Cables, conduit, tray, pulling, duct bank and microtrench values are in mm, mm², m, kg/m
  and N, with the unit in each name. Published imperial tables are converted on load.
- Conduit and duct bank sizes are metric designators; rebar sizes are A615M soft-metric
  designations ("13" is #4).
- Tray sizes are given as a width and depth in mm, not as a `12x4` string.
- Duct bank and microtrench quantities are methods that take a length in meters.
- Results no longer carry display text in inches (titles, size labels); notes that are
  unit-free remain.

### Removed
- Path and form parsing: `parse_cables`, `parse_groups`, `groups_from_query`, `build_spec`,
  `parse_run`, `parse_input`, `form_values` and the like, `spec` properties and URL keywords.

## 0.0.1 (2026-12-05)

First release, mainly to reserve the name on PyPI.

### Added
- `pathways`: conduit fill, cable tray fill and load, pulling tension, duct bank and
  microtrench layouts (from the ICT Design Tools website).
- `cabling.cables`: cable lists with presets, weights and pulling tension limits.
- `optical.budget`: optical loss and power budgets in metric units following ITU-T.
- `optical.fiber`: fiber performance classes, ITU-T fiber Recommendations and WDM bands.
- `network.subnet`, `geometry.packing`.
