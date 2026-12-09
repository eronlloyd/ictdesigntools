"""A building's cross-connects mapped room to room, with circuits traced for polarity.

    python examples/schematic/crossconnect.py [out_dir]

Writes ``cross-connect-map.svg``, and a PDF of it when ``ictdesigntools[pdf]`` is installed.

The main distribution area holds the core switch and a fiber enclosure. An MPO trunk runs
from it to an enclosure in each of two telecommunications rooms, where duplex cords patch
the access switches; in TR-2 a Category 6A cord also patches a copper panel. The map numbers
each cable and names the ports at each end, and the schedule below traces the uplink
circuits end to end. ``Plant.problems`` and the trace find two things to fix, which the map
numbers in red.
"""

import sys
from pathlib import Path

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.connections import Plant, Termination
from ictdesigntools.draw import Drawing
from ictdesigntools.schematic.models import from_plant
from ictdesigntools.spaces.racks import Device, DeviceType, PortTemplate, Rack, rack_type
from ictdesigntools.spaces.racks import device_type as catalog

CORE = DeviceType("Core switch", front_ports=(PortTemplate("lc", 32),))
ACCESS = DeviceType("Access switch",
                    front_ports=(PortTemplate("lc", 4, name="Up {n}"),
                                 PortTemplate("8p8c", 48)))  # fmt: skip

CORD = assembly("lc-lc-duplex-om4-2m")
TRUNK = assembly("mpo12-trunk-om4-15m")
COPPER = assembly("cat6a-8p8c-3m")


def rooms() -> dict[str, list[Rack]]:
    rt = rack_type("generic-4-post-42u")
    enclosure, panel = catalog("fiber-enclosure-1u"), catalog("patch-panel-48-2u")
    return {
        "MDA": [Rack(rt, [Device(enclosure, 40, name="FE-MDA"), Device(CORE, 38, name="SW-CORE")],
                     name="MDA-01")],
        "TR-2": [Rack(rt, [Device(enclosure, 40, name="FE-TR2"), Device(ACCESS, 38, name="SW-2A"),
                           Device(panel, 36, name="PP-TR2")], name="TR2-01")],
        "TR-3": [Rack(rt, [Device(enclosure, 40, name="FE-TR3"), Device(ACCESS, 38, name="SW-3A")],
                      name="TR3-01")],
    }  # fmt: skip


def plant() -> Plant:
    p = Plant.from_racks([r for racks in rooms().values() for r in racks])
    # Core uplinks to the MDA enclosure: SW-CORE 1/2 to fronts 1/2 (behind them MPO 1, for
    # TR-2), and 3/4 to fronts 13/14 (MPO 2, for TR-3).
    for core, front in ((1, 1), (3, 13)):
        p.connect([("SW-CORE", "front", str(core)), ("SW-CORE", "front", str(core + 1))],
                  [("FE-MDA", "front", str(front)), ("FE-MDA", "front", str(front + 1))],
                  CORD)  # fmt: skip
    # Trunks to each room: MPO 1 to TR-2 and MPO 2 to TR-3, each landing on MPO 1.
    p.connect([("FE-MDA", "rear", "MPO 1")], [("FE-TR2", "rear", "MPO 1")], TRUNK, length=45)
    p.connect([("FE-MDA", "rear", "MPO 2")], [("FE-TR3", "rear", "MPO 1")], TRUNK, length=60)
    # In each room, the far end of the pair the core patched (fronts 12 and 11) to the
    # switch's first uplinks. TR-3's cord was put in the wrong way round: the polarity to find.
    p.connect([("FE-TR2", "front", "11"), ("FE-TR2", "front", "12")],
              [("SW-2A", "front", "Up 1"), ("SW-2A", "front", "Up 2")], CORD)  # fmt: skip
    p.connect([("FE-TR3", "front", "12"), ("FE-TR3", "front", "11")],
              [("SW-3A", "front", "Up 1"), ("SW-3A", "front", "Up 2")], CORD)  # fmt: skip
    # A copper cord to the panel, and a second one landed on a port already in use.
    p.connect([("SW-2A", "front", "1")], [("PP-TR2", "front", "1")], COPPER)
    p.connect([("SW-2A", "front", "2")], [("PP-TR2", "front", "1")], COPPER)
    return p


CIRCUITS = [
    (Termination("SW-CORE", "front", str(k)), Termination("SW-CORE", "front", str(k + 1)))
    for k in (1, 3)
]


def cross_connect_map():
    d = from_plant(plant(), rooms(), circuits=CIRCUITS, name="Building 1 cross-connects")
    d.legend()
    d.notes([
        "Cable numbers are the labels to print for each end (ANSI/TIA-606).",
        "Duplex circuits must cross, transmit to receive, end to end (ANSI/TIA-568).",
    ])  # fmt: skip
    return d


def drawings() -> dict[str, Drawing]:
    return {"cross-connect-map.svg": cross_connect_map().drawing()}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    p = plant()
    for problem in p.problems():
        print(f"{problem.kind}: {problem.message}")
    for tx, rx in CIRCUITS:
        a, b, crossed = p.duplex(tx, rx)
        print(f"{tx}/{rx.port} to {a} and {b}: {'crossed' if crossed else 'not crossed'}")
    d = cross_connect_map()
    for ext in (".svg", ".pdf"):
        try:
            print(f"Wrote {d.save(out / ('cross-connect-map' + ext))}")
        except ImportError as e:
            print(f"{ext[1:].upper()} output needs an extra: {e}")
