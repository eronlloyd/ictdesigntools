# Map a building's cross-connects

A cross-connect map shows which port goes to which, room to room: the trunks between the
main distribution area and each telecommunications room, and the cords that patch the
equipment onto them. This recipe draws one from a cable plant in
[`cabling.connections`](../reference/cabling/connections.md), with
[`schematic.models.from_plant`](../reference/schematic/models.md). Each cable is numbered and
labeled with the ports it lands on, a schedule lists them, and duplex circuits are traced end
to end for polarity. The whole script is
[`examples/schematic/crossconnect.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/crossconnect.py).
Where [`cabling.crossconnect`](../reference/cabling/crossconnect.md) draws the cords on
rack elevations, port by port, this map shows the whole building at once.

![A cross-connect map of three rooms: the MDA's fiber enclosure and core switch, MPO trunks to an enclosure in each telecommunications room, duplex cords to the access switches and a copper cord to a patch panel, each cable numbered with its ports; a cable schedule, two circuits traced, and two problems numbered in red](images/cross-connect-map.svg)

## Model the plant

A `Plant` holds the devices, by name, and the cables between their ports. `Plant.from_racks`
takes the devices from racks, and `connect` adds a cable from one end's ports to the other's,
built from an [assembly](../reference/cabling/assemblies.md) whose profile and polarity say
which lane meets which:

```pycon
>>> from ictdesigntools.cabling.assemblies import assembly
>>> from ictdesigntools.cabling.connections import Plant, Termination
>>> from ictdesigntools.spaces.racks import Device, DeviceType, PortTemplate, Rack
>>> from ictdesigntools.spaces.racks import device_type, rack_type
>>> rt, enclosure = rack_type("generic-4-post-42u"), device_type("fiber-enclosure-1u")
>>> switch = DeviceType("Switch", front_ports=(PortTemplate("lc", 8),))
>>> rooms = {
...     "MDA": [Rack(rt, [Device(enclosure, 40, name="FE-1"), Device(switch, 38, name="SW-1")])],
...     "TR-2": [Rack(rt, [Device(enclosure, 40, name="FE-2"), Device(switch, 38, name="SW-2")])],
... }
>>> plant = Plant.from_racks([r for racks in rooms.values() for r in racks])
>>> cord, trunk = assembly("lc-lc-duplex-om4-2m"), assembly("mpo12-trunk-om4-15m")
>>> _ = plant.connect(
...     [("SW-1", "front", "1"), ("SW-1", "front", "2")],
...     [("FE-1", "front", "1"), ("FE-1", "front", "2")],
...     cord,
... )
>>> _ = plant.connect([("FE-1", "rear", "MPO 1")], [("FE-2", "rear", "MPO 1")], trunk)
>>> _ = plant.connect(
...     [("FE-2", "front", "11"), ("FE-2", "front", "12")],
...     [("SW-2", "front", "1"), ("SW-2", "front", "2")],
...     cord,
... )
>>> plant.problems()
[]
```

## Trace the circuits

`Plant.duplex` follows a pair of lanes through every cable and every enclosure's
front-to-rear mapping, and says whether they cross, as ANSI/TIA-568 needs so that transmit
meets receive. Behind front ports 1 and 2 is MPO position 1 and 2; the trunk flips them to 12
and 11 at the far end, where the cord takes them to the switch:

```pycon
>>> far_tx, far_rx, crossed = plant.duplex(
...     Termination("SW-1", "front", "1"), Termination("SW-1", "front", "2")
... )
>>> str(far_tx), str(far_rx), crossed
('SW-2 front 2', 'SW-2 front 1', True)
```

## Draw the map

`from_plant` draws each room as a column of its racks' devices, the patch panels and
enclosures by their media and the switches as switches. Each cable is drawn by its media,
numbered, and labeled at each end with its ports. Cables that stay in a room loop out beside
it, and cables between rooms are routed from one to the next. Below go the cable schedule,
with each cable's ends, assembly, length and status, and the circuits you ask it to trace.
What `Plant.problems` finds (a port cabled twice, a plug that does not fit, an assembly with
the wrong number of connectors) and every circuit that does not cross are numbered in red:

```pycon
>>> from ictdesigntools.schematic.models import from_plant
>>> d = from_plant(
...     plant, rooms, circuits=[(Termination("SW-1", "front", "1"), Termination("SW-1", "front", "2"))]
... )
>>> d.save("cross-connect-map.svg")  # doctest: +SKIP
```

The cables and devices carry NetBox's field names, so the same plant can be checked here,
drawn, and loaded into NetBox: see the
[connections progress post](../blog/posts/2026-12-07-0-4-progress-connections.md).
