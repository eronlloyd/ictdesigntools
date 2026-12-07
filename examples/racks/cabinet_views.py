"""Draw a network cabinet in plan, side, front and rear views with its clearances, and its front
and rear elevations with ports.

    python examples/racks/cabinet_views.py [output folder]

writes cabinet-views.svg (all five views on one third-angle sheet, with the TIA-569
clearances), elevation.svg (front and rear with ports) and, with ictdesigntools[pdf],
cabinet.pdf with the views at 1:20.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing, Group, scale, svg_file
from ictdesigntools.spaces.clearances import clearance
from ictdesigntools.spaces.rack_views import rack_views
from ictdesigntools.spaces.racks import Device, Rack, check, device_type, elevation, rack_type


def cabinet() -> Rack:
    return Rack(rack_type("generic-cabinet-45u-800x1200"), [
        Device(device_type("fiber-enclosure-4u"), 41, name="FE-1"),
        Device(device_type("cable-manager-2u"), 39),
        Device(device_type("fiber-enclosure-4u"), 35, name="FE-2"),
        Device(device_type("switch-48-1u"), 30, name="Spine 1"),
        Device(device_type("cable-manager-1u"), 29),
        Device(device_type("switch-48-1u"), 28, name="Spine 2"),
        Device(device_type("ups-2u"), 2, name="UPS"),
        Device(device_type("pdu-1u"), 20, face="rear", name="PDU-A"),
    ], name="MDA-01")  # fmt: skip


def views() -> Drawing:
    return rack_views(cabinet(), clearance("tia-569-rack-access"))


def scaled(d: Drawing, k: float) -> Drawing:
    """The drawing at 1:k, for print."""
    x, y, w, h = d.view
    return Drawing(view=(x / k, y / k, w / k, h / k), items=[Group(tuple(d.items), scale(1 / k))],
                   title=d.title, desc=d.desc, units=d.units, stroke=d.stroke / k,
                   font=d.font / k, styles=d.styles)  # fmt: skip


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rack = cabinet()
    report = check(rack)
    print(f"{rack.label}: {report.u_used:g}U used, {report.weight_kg:g} kg, "
          f"{'passes' if report.passes else 'fails'}")  # fmt: skip
    sheet = views()
    (out / "cabinet-views.svg").write_bytes(svg_file(sheet))
    (out / "elevation.svg").write_bytes(svg_file(elevation(rack, ports=True)))
    try:
        from ictdesigntools.draw.pdf import pdf_pages
    except ImportError:
        return
    (out / "cabinet.pdf").write_bytes(pdf_pages([scaled(sheet, 20)], title=rack.label))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "cabinet"))
