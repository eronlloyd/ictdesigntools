# Model records

A model record is one of the library's models saved as JSON: a rack, a rack or device type,
a port template, a splice plan, a cable assembly, a cable, a network topology or a planning
graph. A record written by one program reads back unchanged in another, so tools built on the
library can save designs, send them through an API and exchange them.
[`serialize`](../reference/serialize.md) reads and writes records, and a
[JSON Schema](#json-schemas) for each model lets programs in any language check them.

TRACE records ([TRACE records](trace-format.md)) and stored drawings
([`draw.store`](../reference/draw/store.md)) keep formats of their own.

## A record

Every record starts with a header, `format` and `schema`, then the model's fields by their
names in the library. These are NetBox's names wherever NetBox has the concept, and every
quantity carries its unit in its name. A field left at its default is left out.

```pycon
>>> import json
>>> from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type
>>> rack = Rack(
...     rack_type("generic-cabinet-42u-600x1070"),
...     [Device(device_type("patch-panel-24-1u"), 42, name="PP-A")],
...     name="AD02",
... )
>>> data = rack.to_dict()
>>> print(json.dumps(data["devices"][0]["device_type"], indent=1))
{
 "model": "Patch panel, 24-port copper, 1U",
 "is_full_depth": false,
 "airflow": "passive",
 "depth_mm": 120.0,
 "weight_kg": 1.2,
 "role": {
  "slug": "patching",
  "name": "Patching",
  "color": "#2a78d6"
 },
 "slug": "patch-panel-24-1u",
 "source": "Generic: typical loaded weight of a 24-port Category 6A panel",
 "front_ports": [
  {
   "type": "8p8c",
   "count": 24
  }
 ],
 "rear_ports": [
  {
   "type": "110-punch",
   "count": 24
  }
 ]
}
>>> data["format"], data["schema"], data["name"]
('ictdesigntools.rack', 1, 'AD02')
>>> Rack.from_dict(data) == rack
True

```

| Model | `format` | Class |
| --- | --- | --- |
| Rack | `ictdesigntools.rack` | [`spaces.racks.Rack`](../reference/spaces/racks.md) |
| Rack type | `ictdesigntools.rack-type` | [`spaces.racks.RackType`](../reference/spaces/racks.md) |
| Device type | `ictdesigntools.device-type` | [`spaces.racks.DeviceType`](../reference/spaces/racks.md) |
| Port template | `ictdesigntools.port-template` | [`spaces.racks.PortTemplate`](../reference/spaces/racks.md) |
| Splice plan | `ictdesigntools.splice-plan` | [`cabling.splices.SplicePlan`](../reference/cabling/splices.md) |
| Cable assembly | `ictdesigntools.assembly` | [`cabling.assemblies.Assembly`](../reference/cabling/assemblies.md) |
| Cable | `ictdesigntools.cable` | [`cabling.connections.Cable`](../reference/cabling/connections.md) |
| Network topology | `ictdesigntools.topology` | [`network.topology.Topology`](../reference/network/topology.md) |
| Planning graph | `ictdesigntools.graph` | [`planning.graphs.Graph`](../reference/planning/graphs.md) |

## Saving and loading

`to_dict()` and `from_dict()` work on each model; `serialize`'s `save`, `load`, `dumps` and
`loads` work on any of them, reading the model from the record's `format`:

```python
from ictdesigntools import serialize
from ictdesigntools.cabling.splices import FiberCable, SplicePlan, Splitter

feeder, drop, splitter = FiberCable("F1", 48), FiberCable("D1", 12), Splitter("S1", 8)
plan = SplicePlan([feeder, splitter], [drop], name="Closure 7")
plan.join(feeder, 1, drop, 1, count=4)
plan.join(splitter, splitter.output(1), drop, 5, count=4)

serialize.save(plan, "closure-7.json")
assert serialize.load("closure-7.json") == plan
```

The files are UTF-8 JSON, indented two spaces, with a newline at the end, so they review well
in a diff. Data without a header reads as the current schema when you name the model, so a
hand-written record can start with just the fields:

```pycon
>>> from ictdesigntools.spaces.racks import RackType
>>> RackType.from_dict({"model": "Open frame, 45U", "u_height": 45, "form_factor": "2-post-frame"})
RackType(model='Open frame, 45U', u_height=45, form_factor='2-post-frame', width=19, starting_unit=1, desc_units=False, outer_width_mm=None, outer_height_mm=None, outer_depth_mm=None, mounting_depth_mm=None, weight_kg=None, max_weight_kg=None, slug='', source='')

```

## Errors that name the field

Reading checks every value against its field's type and runs the model's own checks. A bad
value raises `SerializationError`, a `ValueError` whose message starts with the field's path:

```pycon
>>> from ictdesigntools.serialize import SerializationError
>>> bad = {**data, "devices": [{"device_type": {"model": "Server", "u_height": "2U"}, "position": 10}]}
>>> try:
...     Rack.from_dict(bad)
... except SerializationError as exc:
...     print(exc)
devices[0].device_type.u_height: expected a number, got '2U'.
>>> try:
...     Rack.from_dict({**data, "devices": [{**data["devices"][0], "face": "top"}]})
... except SerializationError as exc:
...     print(exc)
devices[0].face: expected one of 'front', 'rear', got 'top'.

```

Unknown fields are refused rather than dropped, so a record never loses data passing through
a program that doesn't know a field.

## Versions

`schema` is the version of a model's layout, counted per model. A new optional field keeps
the number; renaming or removing a field raises it. Reading migrates a record of an older
schema one version at a time, and refuses one of a newer schema, naming the newest this
version of the library reads:

```pycon
>>> try:
...     Rack.from_dict({**data, "schema": 2})
... except SerializationError as exc:
...     print(exc)
schema: this rack is in schema 2; this version of ictdesigntools reads up to 1.

```

## JSON Schemas

Each model's [JSON Schema](https://json-schema.org/) (draft 2020-12) is made from the same
dataclasses that read the records, so the two cannot disagree. Nested models are `$defs`,
unknown fields are refused, and text fields with a closed set of values (a face, a NetBox
cable type, a polarity) are enums. The schemas ship in the package, where `schema_file` finds
them, and are published here. A schema describes a record as `to_dict` writes it, header
included; a hand-written record without a header reads in the library but does not meet the
schema until its `format` and `schema` are added.

[rack](../schemas/rack-1.schema.json) ·
[rack type](../schemas/rack-type-1.schema.json) ·
[device type](../schemas/device-type-1.schema.json) ·
[port template](../schemas/port-template-1.schema.json) ·
[splice plan](../schemas/splice-plan-1.schema.json) ·
[assembly](../schemas/assembly-1.schema.json) ·
[cable](../schemas/cable-1.schema.json) ·
[topology](../schemas/topology-1.schema.json) ·
[graph](../schemas/graph-1.schema.json)

```pycon
>>> from ictdesigntools.serialize import json_schema, schema_file
>>> s = json_schema("cable")
>>> s["$id"]
'https://docs.ictdesign.tools/schemas/cable-1.schema.json'
>>> s["$defs"]["Termination"]["properties"]["side"]
{'type': 'string', 'enum': ['front', 'rear']}
>>> schema_file("cable").name
'cable-1.schema.json'

```

## NetBox payloads

Device types, port templates and cables also give the request bodies of NetBox's REST API
(NetBox 4.5 and later), with no NetBox client. Objects refer to each other by slug or name, as
a bulk import does, and a loader swaps those for NetBox's ids as it creates them, in the order
the lists come. [`spaces.netbox`](../reference/spaces/netbox.md) does the same for a whole
layout.

```pycon
>>> from ictdesigntools.cabling.assemblies import assembly
>>> from ictdesigntools.cabling.connections import Cable, Termination
>>> panel = device_type("fiber-enclosure-1u").to_netbox()
>>> list(panel)
['manufacturers', 'device_types', 'rear_port_templates', 'front_port_templates']
>>> panel["front_port_templates"][12]
{'device_type': 'fiber-enclosure-1u', 'name': '13', 'type': 'lc', 'positions': 1, 'rear_ports': [{'position': 1, 'rear_port': 'MPO 2', 'rear_port_position': 1}]}
>>> trunk = Cable(
...     (Termination("PP-A", "rear", "MPO 1"),),
...     (Termination("PP-B", "rear", "MPO 1"),),
...     assembly("mpo12-trunk-om4-15m"),
...     status="planned",
... )
>>> trunk.to_netbox()
{'a_terminations': [{'object_type': 'dcim.rearport', 'device': 'PP-A', 'name': 'MPO 1'}], 'b_terminations': [{'object_type': 'dcim.rearport', 'device': 'PP-B', 'name': 'MPO 1'}], 'status': 'planned', 'type': 'mmf-om4', 'profile': 'single-1c12p', 'length': 15, 'length_unit': 'm'}

```

A cable's `profile` is sent only when NetBox has that profile: NetBox has no single profile
over 16 positions and no breakout of an MPO-12, and `Profile.netbox` gives `None` for those.
