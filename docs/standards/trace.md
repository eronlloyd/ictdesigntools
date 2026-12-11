# TRACE 1.0: documenting rack connections

**Telecom Rack And Cabling Exchange** · Draft 1.0 · December 2026 ·
[Discuss on GitHub](https://github.com/eronlloyd/ictdesigntools/issues/49)

TRACE is a way to document the connections in and between racks that people can read on a
drawing and programs can read as data. Both come from one record of every port, cord, cable
and trunk. The drawings are generated from it, so they can't disagree with it, and every rule a
program can check, it checks.

The name says what the drawings are for: any connection on a TRACE sheet can be traced end to
end, from one piece of equipment to the other, through every panel, trunk and cord on the way.

!!! note "Status"

    This is a draft. Its rules are the library's own, written for high-density and AI-factory
    builds where rack and interconnect drawings become construction documents. It is not an
    ANSI/TIA document and claims no TIA compliance. Comments and corrections are welcome on
    [issue #49](https://github.com/eronlloyd/ictdesigntools/issues/49).

## 1. Scope

TRACE covers:

- the record of the connections in a set of racks: devices, ports, cords, cables, trunks and
  their polarity;
- the identifiers that label them;
- five views of that record: the row bedsheet, the rack sheet, detail sheets, the path trace
  and the patching schedule;
- how those views are laid out, routed, encoded and put on sheets;
- the checks a tool makes on the record and on the drawings.

TRACE doesn't cover the physical construction of the rack (blanking, power distribution,
bonding and grounding, cabinet zones), the pathways between rooms, or the logical network.
Other parts of the library draw those; a TRACE set refers to them.

## 2. Conformance

The words **shall**, **should** and **may** state a requirement, a recommendation and a
permission. Each rule has an identifier (such as **C-2**) so a review, a check or an issue can
cite it.

There are three things that can conform:

- **A TRACE record** conforms when it meets the rules of sections 4 and 5.
- **A TRACE drawing set** conforms when it is generated from a conforming record and meets the
  rules of sections 6 to 13 that apply to its views.
- **A TRACE tool** conforms when the records and sets it produces conform, and it reports a
  breach of every rule marked *checked* in the [conformance table](#14-conformance).

A drawing that follows these rules but was drawn by hand, without a record behind it, is "drawn
in the TRACE style", not a TRACE drawing.

## 3. Terms

**Connection**
:   A cord, cable or trunk joining two or more ports.

**Cord**
:   A connection between two ports in the same space, made and changed by patching: a patch
    cord or equipment cord.

**Cable**
:   A connection installed as permanent cabling between two panels. A **trunk** is a cable of
    several fibers or pairs, terminated in array connectors (MPO, MMC) or fanned out.

**Channel**
:   The path from one piece of equipment to another: every cord, cable and connection point
    in order.

**Mated pair**
:   Two plugs meeting in an adapter. A channel's **connection count** is its number of mated
    pairs, not counting the equipment ports at its ends.

**Interconnect, cross-connect**
:   As TIA-568 uses them. A panel is an **interconnect** when it is cabled straight to
    equipment, and a **cross-connect** when cords join it to another panel.

**Plane**
:   The network a connection belongs to, as the design names it: a back-end GPU fabric, a
    front-end fabric, storage, out-of-band management.

**Media class**
:   Single-mode fiber, multimode fiber, balanced twisted-pair copper or twinax (DAC).

**Strand class**
:   A duplex connection (two fibers or one pair), an array (MPO or MMC), or a bundle of
    several connections drawn as one.

**Gutter, bus, stub**
:   The reserved routing space on a sheet. A **gutter** runs beside a rack, a **bus** runs
    across the row above (or below) the racks, and a **stub** is the short horizontal run from
    a port to the edge of its rack.

**Net flag**
:   A labeled marker where a connection leaves a view, naming where it goes.

**Scaled, NTS**
:   A scaled view is drawn to a standard scale. An NTS view (not to scale) is schematic.

## 4. The record

**R-1. One record.** Every view of a TRACE set shall be generated from one record. A drawing
shall not show a connection, port or label that the record doesn't hold.

**R-2. Both ends, by port and position.** Every connection shall name every port it lands on,
by device and port, on the front or the rear. A connection that joins ports of several
positions (an MPO trunk, a breakout) shall say how its positions meet, by its assembly and
polarity.

**R-3. Devices from their types.** Every device shall have a type that lists its ports and,
for a panel, how its front ports pass through to its rear ports. A record may use the
library's device types or define its own.

**R-4. Planes declared.** A record that uses planes shall declare them, and every connection
in a plane shall name a declared one. A record without planes is valid: its drawings are drawn
in ink.

**R-5. Status.** Each connection shall carry a status: planned, connected or decommissioning.

**R-6. Units.** Lengths shall be in meters, millimeters or the units the record declares for
them, never unitless.

**R-7. Readable by people and programs.** The record shall be plain text that a person can
read and edit, with a version key, in one canonical format, and shall load and save without
loss.

[TRACE records](trace-format.md) specifies the record's format: one canonical JSON file (`*.trace.json`), checked by a
[JSON Schema](trace-1.0.schema.json).

## 5. Identifiers

TRACE labels use the ANSI/TIA-606 identifier forms, as
[`identifiers`](../reference/identifiers.md) builds them. Check them against the edition of
TIA-606 a project names.

| Object | Form | Example |
| --- | --- | --- |
| Space | `[[c-]b-]fs` | `1DC` |
| Rack or cabinet | `fs.xy` | `1DC.AD02` |
| Panel | `fs.xy-r` | `1DC.AD02-35` |
| Port | `fs.xy-r:p` | `1DC.AD02-35:01` |
| Cable, near `/` far | `fs.xy-r:p / fs.xy-r:p` | `AD02-35:01 / AG13-07:A1` |
| Cord, near `\` far | `fs.xy-r:p \ fs.xy-r:p` | `AD07-37:01 \ AD07-07:A1` |

**ID-1. One source for every label.** Badges, net flags, schedule rows and exported labels
shall take their identifiers from the record, so the same object reads the same everywhere.

**ID-2. Administration class.** A record shall declare its TIA-606 administration class (1 to
4), and every space shall carry the building and campus that class needs.

**ID-3. Parse-safe characters.** Identifiers shall use only ASCII letters, digits and the
delimiters `-`, `.`, `:`, `_`, `/` and `\`, so they pass through CSV and DCIM imports intact.

**ID-4. Units counted from the bottom.** Panel units shall be counted from the bottom of the
rack's usable space. Where an owner numbers from the top, the record shall say so and every
sheet that shows the rack shall note it.

**ID-5. Equipment by name.** Equipment that isn't a panel shall be named as the record names
it (its NetBox device name, for one). Its ports are named as the device type names them.

## 6. Views

A TRACE set has five views. Each answers one question.

| View | Question it answers | Shows | Scale |
| --- | --- | --- | --- |
| Row bedsheet | How do the racks and pods connect? | Elevations side by side, connections bundled into trunks | Scaled |
| Rack sheet | What is cabled in this rack, and where does it leave? | One rack, front and rear, every cord | Scaled |
| Detail sheets | Which port or fiber meets which? | Port-patch maps, breakouts, splice-to-patch cassettes | NTS |
| Path trace | Does this channel work end to end? | One channel as a chain of hops | NTS |
| Patching schedule | What is the record? | Every connection, one row each | Table and CSV |

**V-1. Separate scales.** Scaled views and NTS views shall be on separate sheets or in separate
viewports, and every NTS view shall be marked NTS.

**V-2. Detail sheets for dense equipment.** A device shall get a port-patch detail sheet when
its ports, drawn at the rack sheet's scale, are closer together than the track pitch (G-2), so
that each port's stub can't have a track of its own. At 1:10 with the default 1.5 mm pitch, that
is a row of more than about 32 ports across a 19-inch panel. The rack sheet then shows the
device's port banks and refers to the detail sheet.

**V-3. Breakouts and cassettes in detail.** A breakout shall be drawn on a detail sheet that
shows which positions are lit and which are dark (an MPO-12 carrying DR4 uses 8 of its 12). A
splice-to-patch cassette shall show its internal splices apart from its mated front ports.

**V-4. A path trace per channel on request.** A tool shall draw the path trace of any channel
in the record: each hop's identifier, the position or lane it uses (`MPO 1.12`, not `MPO 1`),
the connection's assembly, polarity and length, and the connection count so far.

## 7. Equipment

**E-1. Plain equipment.** Equipment shall be drawn as plain outlines in neutral gray: no
photographs, vendor bezels, vents or lights. Connections are the figure and equipment the
ground.

**E-2. Port banks.** Ports shall be drawn as uniform cells grouped by module or bank, with a
bank label, rather than a label on every port.

**E-3. Rails both sides.** A rack elevation shall show unit numbers on both rails.

**E-4. Front and rear together.** When a rack sheet shows both faces, they shall be side by
side with a corridor between them, so a front-to-rear connection runs straight across at its
unit.

**E-5. Panel roles.** Every panel shall be marked as an interconnect or a cross-connect, from
the cabling (section 3).

**E-6. Mirrored fields.** A patching field that mirrors its equipment port for port should be
drawn mirrored: equipment-side panels above, the far side below, matching banks aligned, so an
out-of-pattern cord stands out.

**E-7. One port per interface.** A duplex or parallel interface on equipment shall be one port
with a position for each lane, not a port per fiber: a duplex LC interface is one port whose
position 1 transmits and position 2 receives. Its label names the interface once, and a path
trace names the lane (`Eth1.1`). A panel's simplex adapters stay a port each, and a duplex
cord's two plugs land on an interface's two positions in order.

## 8. Corridors

Corridors are the space on a sheet reserved for routing. They mirror the vertical managers and
overhead pathway of a real row.

**C-1. Nothing crosses equipment.** No line shall cross the face of a device other than the
one it starts or ends on.

**C-2. Gutters beside every rack.** Every rack shall have a gutter on each side, sized from the
tracks it carries.

**C-3. Buses over the row.** Connections between racks shall run in a bus above the top unit
(for overhead pathway), or below the first unit (for underfloor pathway), and not across
intermediate racks.

**C-4. Stubs.** Every connection shall leave its port by a horizontal stub to the edge of its
rack, then enter a gutter.

**C-5. Gutter choice.** A connection shall take the gutter on the side of its far end
(*destination side*). A record may instead assign gutters by plane (*plane side*: one plane
left, another right) where the physical managers are split that way, and its sheets shall say
so.

## 9. Routing

**G-1. Turn budget.** A route shall make at most 2 turns within a rack and 4 between racks,
counted as orthogonal turns: a chamfered corner is one turn. A connection that needs more
shall end in a net flag (section 11).

**G-2. Tracks.** Parallel connections in a gutter or bus shall run on separate tracks at a
fixed pitch, measured in millimeters on the printed sheet (1.5 mm by default). No two
connections share a track where they overlap.

**G-3. Exit order.** Connections leaving a rack shall be ordered by the height of their far
ends, to keep crossings within the rack few.

**G-4. Crossings.** Where two lines cross, the upper shall be cased: drawn over a white stroke
wider than itself, so the line beneath shows a gap. A format without strokes (DXF) shall break
the line beneath instead. Bridges (semicircular hops) shall not be used.

**G-5. Chamfers.** Corners may be chamfered at 45°. A style that uses them shall use them
throughout a sheet.

## 10. Encoding

**K-1. Color by plane.** A line's color shall show its plane, from a palette that people with
the common forms of color blindness can tell apart, such as Okabe and Ito's. Colors shall be
assigned once per record and kept on every sheet. Without planes, lines are drawn in ink.

**K-2. No physical colors on lines.** Lines shall not be colored by jacket, boot or fiber color:
yellow and aqua jackets don't show on white paper or in grayscale. Physical colors appear only
as text, in badges and schedules.

**K-3. Pattern by media.** A line's dash pattern shall show its media class: solid for
single-mode, long dash for multimode, short dash for copper or twinax.

**K-4. Weight by strand class.** A line's weight shall show its strand class: thinnest for a
duplex connection, heavier for an array, heaviest for a bundle.

**K-5. Badges.** A badge shall state a connection's or bundle's specification in text (count,
connector and polish, media, polarity method), placed on a horizontal run where it collides
with nothing.

**K-6. Print equality.** A sheet shall lose no information when printed in grayscale: pattern,
weight and badges carry everything color does.

**K-7. Termination fields.** Panel headers may take the TIA-606 color of their termination
field, as a fill behind the label, never as a line color.

## 11. Bundles and net flags

**B-1. Bundle by everything that matters to loss.** Connections may be drawn as one bundle only
when they share their racks, devices, plane, media, connector and polish, polarity method and
connection count. Bundling never hides a connection whose loss would differ.

**B-2. Bundle badges.** A bundle's badge shall give its count and what its members share, for
example `8× MPO16/APC · OS2 · U1 · 2C`: eight MPO-16 angled connections, single-mode, polarity
method U1, two mated pairs.

**B-3. Members on the detail sheet.** The connections in a bundle shall each appear on a
detail sheet and in the schedule.

**F-1. Flags where a view ends.** A connection shall end in a net flag where its far end is on
another face, another sheet or another space, or where it would cross more than three
intermediate racks on a row bedsheet.

**F-2. Flags name both ends.** A flag shall give the far end's identifier and the connection's
identifier. The flag at the far end shall name this end.

**F-3. Flags resolve.** Every flag shall resolve to a row in the patching schedule.

## 12. Polarity and channels

**P-1. A polarity descriptor.** Every array channel shall have a polarity descriptor: method (A,
B, C, U1 or U2, from TIA-568.3), trunk type, adapter keying, end genders and polish, written
as [`cabling.polarity`](../reference/cabling/polarity.md) writes it:
`U1 / Type-B / KU-KD / M-M / APC`.

**P-2. Transmit meets receive.** Every duplex channel shall be traced lane by lane, and a
transmit lane that doesn't land on a receive lane shall be reported.

**P-3. Mating.** Two pinned plugs or two unpinned plugs meeting, angled and flat polish meeting,
and angled plugs in a key-up to key-up adapter shall be reported.

**P-4. Fit.** A plug that doesn't fit the port it is cabled to, or whose position count
differs from the port's, shall be reported.

**P-5. Connection count.** Each channel's connection count shall be reported, so it can be
checked against the channel model and loss budget the project uses.

## 13. Sheets and the schedule

**S-1. Standard scales.** Scaled views shall be at a standard scale (such as 1:10 or 1:20, or
1" = 1'-0" or 1/2" = 1'-0") with a graphic scale, as
[`draw.sheets`](../reference/draw/sheets.md) offers.

**S-2. Legible text.** Text shall be at least 2.5 mm high at print size.

**S-3. Sheet numbers.** Sheets shall be numbered and ordered as the National CAD Standard's
Uniform Drawing System numbers them, with a title block.

**S-4. The patching schedule.** A set shall include a patching schedule with one row for each
connection: its identifier, both ends, assembly, media, plane, polarity, length and status. The
schedule shall also be available as CSV.

**S-5. Notes for departures.** A sheet shall note anything that departs from these defaults:
units numbered from the top, plane-side gutters, a different track pitch.

## 14. Conformance

The table says which rules the library checks today, which a drawing meets by construction, and
which are planned. A rule a reviewer must judge is marked *review*.

| Rules | How they're met | Status |
| --- | --- | --- |
| R-2 to R-7, ID-2 to ID-5, C-5, E-7, P-2, P-4 | `cabling.trace`: `Trace.problems` checks the record, then its cabling with `Plant.problems` and every duplex channel, by port pair or by an interface's two positions | Checked |
| ID-1, S-4, V-4, P-5 | `cabling.trace`: identifiers, `schedule` and `schedule_csv`, `path` with the connection count and `path_drawing` | Generated |
| P-1, P-3 | `cabling.polarity`: descriptor, gender and polish | Checked |
| S-1, S-2, S-3 | `draw.sheets`: standard scales, `SheetSet.check` for text size and numbering | Checked |
| R-1 | `cabling.trace` and `cabling.racksheet`: the schedule, path trace and rack sheet are drawn from the record | Generated |
| C-1, G-1, G-2 | `cabling.racksheet`: `RackSheet.problems` reports a line over equipment, a route over its turn budget and a stub with no free lane | Checked |
| C-2 to C-5, G-3, G-4, E-1 to E-5, K-1 to K-6, F-1 to F-3, S-4 | `cabling.racksheet`: gutters and bus sized from their tracks, left-edge track packing, casing or broken under-lines, plane, media and strand encoding, badges, net flags and the sheet's schedule | Drawn by construction |
| V-2 | `cabling.racksheet`: `RackSheet.details` names the devices that need a port-patch detail sheet | Checked; the detail sheet is planned (#53) |
| V-3, B-3 | Detail sheets | Planned (#53) |
| B-1, B-2, E-6 | The row bedsheet | Planned (#54) |
| V-1, G-5, K-7, S-5 | Sheet layout and style | Review |

## Annex A (informative): where the rules come from

TRACE adopts the geometric discipline of a proposal for splice diagrams: Splice.me's [*You were
making fiber splice diagrams
wrong*](https://splice.me/blog/you-were-making-fiber-splice-diagrams-wrong/), proposed to
ANSI/TIA as TIA-599. The proposal is credited here, not cited: TRACE writes its own rules, and
no TRACE drawing claims TIA-599 compliance. The library's [splice
diagrams](../blog/posts/2026-12-07-splice-diagrams.md) follow the proposal directly.

| Splice.me proposal | Why it works | TRACE |
| --- | --- | --- |
| Sheets and bedsheets | Separates local continuity from the whole network | Five views at two kinds of scale (section 6) |
| Vertical columns with a free center corridor | No grid of right-angle crossings | Gutters and buses, nothing over equipment (section 8) |
| At most two bends, horizontal at each face | Every path stays traceable | Stubs and the turn budget (C-4, G-1) |
| Uniform heights and spacing | Visual rhythm, fewer bends | Unit grid, bank cells, fixed track pitch (E-2, G-2) |
| Black-and-white cable faces; splices may be colored, never by the fiber color code | Contrast on paper, and color that means something | Lines colored by plane, physical colors only as text (K-1, K-2) |
| Read left to right from the top left | No spiderwebs from a central core | Aggregation racks at the left of a row bedsheet |
| Equally usable on screen and on paper | Field printouts | Print equality (K-6) |

The other sources:

- **Interconnect and cross-connect.** TIA-568's definitions, as [Cabling Installation &
  Maintenance](https://www.cablinginstall.com/home/article/16468993/crossconnect-vs-interconnect)
  explains them, and the mirrored, port-for-port patching field of Leviton's centralized
  patching white paper.
- **Tracing.** NetBox's [cable trace](https://netboxlabs.com/docs/netbox/models/dcim/cable/),
  which follows a path through pass-through ports, as
  [`cabling.connections`](../reference/cabling/connections.md) does.
- **Routing.** EDA bus routing for bundles, and the left-edge algorithm for packing tracks in
  a channel.
- **Color.** Okabe and Ito's palette for color-blind readers.

## Annex B (informative): changes from REIR v1

TRACE began as the draft *Rack Elevation and Interconnect Representation* (REIR v1). This
version changes it as follows.

- **Renamed** to TRACE, for what the drawings let you do.
- **A record first.** REIR described drawings. TRACE describes the record they're drawn from,
  and makes the record readable by people and programs (section 4).
- **TIA-606 identifiers** on every label, with the administration class declared (section 5).
- **Two more views:** the path trace and the patching schedule, beside REIR's three physical
  scales; breakout and cassette detail sheets (section 6).
- **Interconnect and cross-connect** made visible: panel roles and mirrored fields (E-5, E-6).
- **One gutter rule.** REIR gave two that conflicted (by fabric, and by port position). TRACE
  takes the destination side by default, and the plane side as an option (C-5).
- **Turns, not bends.** The budget counts orthogonal turns, so a chamfered corner counts once
  (G-1). Chamfers are a style, not a rule (G-5).
- **Paper millimeters, not pixels**, for track pitch and text (G-2, S-2).
- **Casing in DXF** is a broken under-line, since DXF has no stroke casing (G-4).
- **Bundles preserve loss.** REIR bundled by racks, media and plane only. TRACE also requires
  the same connector, polish, polarity method and connection count (B-1).
- **A density threshold** for detail sheets, defined by the track pitch, so each port's stub
  has a track of its own (V-2).
- **Polarity** as a full descriptor with mating checks (section 12).
- **Scaled and schematic** views kept apart, with standard scales and minimum text (V-1, S-1,
  S-2).
- **Out of scope:** bonding and grounding, rack power, blanking and cabinet zones belong to the
  rack's construction detail, not to its connections (section 1).
