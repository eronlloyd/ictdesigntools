# TRACE records

A TRACE record is the file every view of a [TRACE](trace.md) set is drawn from. It is the
half of TRACE that programs read: one JSON file, `*.trace.json`, that people review in a diff
and programs exchange, checked by a [JSON Schema](trace-1.0.schema.json). It is the only
canonical form, so there is no second copy to drift, and it loads and saves without loss
(rule R-7). Author records however suits you, in a spreadsheet, a script or NetBox, and
exchange them as JSON.
[`cabling.trace`](../reference/cabling/trace.md) reads, checks and writes it.

## A record

This record describes two racks in a row. A leaf switch in rack AD02 reaches a storage server
in rack AD03 through a patch panel at the top of each rack and a 12-fiber MPO trunk between
them. Download it as [`row-a.trace.json`](../blog/files/row-a.trace.json).

```json
--8<-- "docs/blog/files/row-a.trace.json"
```

The record has five parts:

| Key | Holds | Rules |
| --- | --- | --- |
| `trace` | The TRACE version, `"1.0"`. Required. | R-7 |
| `title`, `admin_class`, `gutters` | The record's title, its TIA-606 administration class (1 to 4) and its gutter rule (`destination`, the default, or `plane`) | ID-2, C-5 |
| `planes` | The planes connections belong to, each with a name and an optional color | R-4, K-1 |
| `device_types` | Device types the record defines itself, by slug, with NetBox's field names and port templates | R-3 |
| `racks` | Each rack by its TIA-606 identifier and rack type, with its devices: name, device type, position and face | R-3, ID-4 |
| `connections` | Every cord, cable and trunk: the ports on each end, and its assembly or cable type, plane, polarity method, status, length and label | R-2, R-5, R-6 |

Device and rack types not defined in the record come from the library's
[rack data](../reference/data/racks.md), and assemblies from its
[assemblies](../reference/data/assemblies.md). A port is written as its device, side and port,
such as `PP-A rear MPO 1`.

## Reading and checking

`load` reads a `.trace.json` file, and `problems` lists everything the record breaks,
each problem naming its TRACE rule:

```pycon
>>> from ictdesigntools.cabling import trace
>>> doc = trace.load("row-a.trace.json")
>>> doc.problems()
[]
>>> from dataclasses import replace
>>> doc.connections[2] = replace(doc.connections[2], plane="front-end")
>>> for problem in doc.problems():
...     print(problem)
R-4: Connection 3: plane “front-end” is not declared.

```

The checks cover the record's version and administration class, rack identifiers, device
types and positions, ports, assemblies, cable types, planes, statuses, polarity methods and
lengths. A record that passes those is then checked as cabling: unknown ports, a port cabled
twice, plugs that don't fit their ports (P-4), and duplex channels where transmit doesn't meet
receive (P-2).

## Identifiers

Labels come from the record (rule ID-1). A port on a racked panel gets its TIA-606 identifier,
built by [`identifiers`](../reference/identifiers.md) from the rack, the panel's top unit and
the port. Equipment keeps its own name and port name (rule ID-5):

```pycon
>>> from ictdesigntools.cabling import trace
>>> doc = trace.load("row-a.trace.json")
>>> doc.identifier("PP-A rear MPO 1")
'1DC.AD02-42:MPO1'
>>> doc.identifier("LEAF-1 front Eth1")
'LEAF-1 Eth1'
>>> print(doc.label(0))
AD02-42:MPO1 / AD03-42:MPO1
>>> print(doc.label(1))
LEAF-1 Eth1 \ AD02-42:01

```

A connection between two panels' rear ports is a cable, labeled near `/` far. Anything else is
a cord, labeled near `\` far.

## The patching schedule

`schedule` gives the patching schedule (rule S-4), one row for each connection, and
`schedule_csv` the same as CSV:

```pycon
>>> from ictdesigntools.cabling import trace
>>> doc = trace.load("row-a.trace.json")
>>> print(doc.schedule_csv())
id,kind,a,b,assembly,media,plane,polarity,length_m,status
AD02-42:MPO1 / AD03-42:MPO1,cable,1DC.AD02-42:MPO1,1DC.AD03-42:MPO1,mpo12-trunk-om4-15m,multimode,storage,Method B,15,connected
LEAF-1 Eth1 \ AD02-42:01,cord,LEAF-1 Eth1,"1DC.AD02-42:01, 1DC.AD02-42:02",lc-lc-duplex-om4-2m,multimode,storage,Type-B,2,connected
SRV-1 P1 \ AD03-42:11,cord,SRV-1 P1,"1DC.AD03-42:11, 1DC.AD03-42:12",lc-lc-duplex-om4-2m,multimode,storage,Type-B,2,connected
<BLANKLINE>

```

The polarity column gives the channel's TIA-568.3 method where the record names one, and
otherwise the assembly's polarity type.

## Path traces

`path` follows one lane from a port to the far end (rule V-4), through every cord, panel and
trunk. Each hop gives its identifier, the position it uses on a multi-fiber port, and the
connection count so far (rule P-5), counted where a connection lands on a panel:

```pycon
>>> from ictdesigntools.cabling import trace
>>> doc = trace.load("row-a.trace.json")
>>> for hop in doc.path("LEAF-1 front Eth1"):
...     print(hop)
LEAF-1 Eth1.1
1DC.AD02-42:02 (1C)
1DC.AD02-42:MPO1.2
1DC.AD03-42:MPO1.11 (2C)
1DC.AD03-42:11
SRV-1 P1.2 (2C)

```

The leaf's transmit lane (`Eth1.1`) reaches the server's receive lane (`P1.2`), so the pair
crosses, as a duplex channel must, through two mated pairs.

`path_drawing` draws the same channel as a path trace sheet, not to scale: each hop in a port
box, grouped by device, and each connection colored by its plane, dashed unless it is
single-mode, with a badge giving its identifier, assembly, media, polarity and length:

```pycon
>>> from ictdesigntools.cabling import trace
>>> doc = trace.load("row-a.trace.json")
>>> drawing = doc.path_drawing("LEAF-1 front Eth1")
>>> drawing.title, drawing.desc
('Path trace: LEAF-1 Eth1 to SRV-1 P1 (NTS)', '6 hops, 2 mated pairs.')

```

## Writing

`dumps` writes the record as JSON, keys in order with a two-space indent, and `save` writes it
to a file. Values left at their defaults are left out, so a record reads the same however it
was made, and saving one that was loaded gives back the same bytes:

```pycon
>>> from ictdesigntools.cabling import trace
>>> doc = trace.load("row-a.trace.json")
>>> trace.loads(trace.dumps(doc)) == doc
True
>>> trace.dumps(doc) == open("row-a.trace.json").read()
True
>>> trace.schema()["title"]
'TRACE 1.0 record'

```

`rack_list` and `plant` give the record as the library's own models, a list of
[`spaces.racks`](../reference/spaces/racks.md) racks and a
[`cabling.connections`](../reference/cabling/connections.md) plant, so the elevations,
cross-connect drawings and checks of the rest of the library work on it too.
