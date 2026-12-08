"""Single line diagrams drawn straight from the library's models with
``ictdesigntools.schematic.models``: a rack's power, a PoE switch's budget and a fiber channel.

    python examples/schematic/from_models.py [out_dir]

Writes ``rack-power.svg``, ``poe-budget.svg`` and ``channel-single-line.svg``. Each diagram
draws what its model works out, and the models' problems in red: the rack is planned over its
budget, and two cameras are on cables the switch can't power them over.
"""

import sys
from dataclasses import replace
from pathlib import Path

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.channels import Channel, Equipment, Part
from ictdesigntools.copper.poe import Port, Switch, budget
from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.schematic.models import from_channel, from_poe, from_rack_power
from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type


def rack() -> Rack:
    r = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A03", power_budget_w=2500)
    r.devices += [
        Device(device_type("pdu-1u"), None, name="PDU-A03-A"),
        Device(device_type("pdu-1u"), None, name="PDU-A03-B"),
        Device(device_type("switch-48-poe-1u"), 40, name="SW-A03-01"),
        Device(device_type("switch-48-1u"), 39, name="SW-A03-02"),
        Device(device_type("server-2u"), 30, name="ESX-01"),
        Device(device_type("server-2u"), 28, name="ESX-02"),
        Device(device_type("server-1u"), 26, name="NAS-01"),
        Device(device_type("ups-2u"), 1, name="UPS-A03"),
    ]
    return r


def poe():
    ports = [Port(f"AP-{i:02d}", pd_class=6, length_m=60) for i in range(1, 5)]
    ports += [Port(f"CAM-{i:02d}", pd_class=4, length_m=40) for i in range(1, 5)]
    ports += [Port("CAM-05", draw_w=12, length_m=95, cord_m=10, awg=26)]
    ports += [Port("SIGN-01", pd_class=8, length_m=30, priority=-1)]
    return budget(Switch("SW-2-01", budget_w=370, pse="Type 4", base_w=60), ports)


def channel() -> Channel:
    cord = assembly("lc-lc-duplex-os2-3m")
    link = replace(cord, name="Permanent link, OS2", length=1200)
    return Channel((
        Equipment("Switch A", "lc", ports=2),
        cord,
        Part("lc-adapter", panel="1MC.AA01-40"),
        link,
        Part("lc-adapter", panel="2TR.AB01-40"),
        cord,
        Equipment("Switch B", "lc", ports=2),
    ), name="Building 1 to building 2")  # fmt: skip


def drawings() -> dict[str, Drawing]:
    return {
        "rack-power.svg": from_rack_power(rack(), panels=("PP-2A", "PP-2B")).drawing(),
        "poe-budget.svg": from_poe(poe(), columns=5).drawing(),
        "channel-single-line.svg": from_channel(channel()).drawing(),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
