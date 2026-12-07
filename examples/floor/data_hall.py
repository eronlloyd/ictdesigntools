"""A data hall laid out with ictdesigntools.spaces.floor: the floor and its grids, the spaces,
rows of cabinets in hot and cold aisles, pathways, and the checks; a capacity study of the
empty hall; and the plan, side, front and rear views of one cabinet with its clearances.

    python examples/floor/data_hall.py [output folder]

writes data-hall.svg, capacity.svg, cabinet-views.svg and, with ictdesigntools[pdf],
data-hall.pdf with every drawing at 1:50 (the plans) and 1:20 (the cabinet).
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing, Group, scale, svg_file
from ictdesigntools.spaces.clearances import clearance, working_space
from ictdesigntools.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Layout,
    Pathway,
    RackGroup,
    RackRole,
    Space,
    Structure,
    capacity,
    floor_plan,
    pack,
    rect,
)
from ictdesigntools.spaces.rack_views import rack_views
from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type


def column(name: str, x: float, y: float) -> Keepout:
    return Keepout(name, rect(x - 300, y - 300, 600, 600), "column")


def hall() -> Floor:
    nec = working_space(277, condition=2)  # 480Y/277 V PDUs, grounded wall behind
    return Floor(
        "Data hall 1",
        rect(0, 0, 19200, 13200),
        keepouts=[
            column("Column B-2", 7200, 6600),
            column("Column B-3", 14400, 6600),
            Keepout("CRAH-1", rect(18300, 1200, 900, 2400), "equipment"),
            Keepout("CRAH-2", rect(18300, 5400, 900, 2400), "equipment"),
            Keepout("PDU-1", rect(15600, 12300, 1800, 900), "electrical"),
            Keepout(
                "PDU-1 working space (NEC 110.26)",
                rect(
                    15600 + 900 - max(1800, nec.width_mm) / 2,
                    12300 - nec.front_mm,
                    max(1800, nec.width_mm),
                    nec.front_mm,
                ),
                "working-space",
            ),
        ],  # fmt: skip
        structure=Structure(
            12.0, raised_floor_mm=600, tile_mm=600, source="Structural engineer's rating (example)"
        ),
        ceiling_mm=3600,
        grids=(Grid(), Grid("Columns", pitch=7200, pitch_y=6600, kind="columns")),
    )


def spaces() -> dict[str, Space]:
    return {
        "er": Space("entrance-room", "Entrance room", rect(0, 0, 4800, 3000)),
        "mda": Space("mda", "Main distribution area", rect(0, 3000, 4800, 7200)),
        "eda": Space("eda", "Equipment distribution area", rect(4800, 0, 13500, 13200)),
    }


def server_cabinet() -> Rack:
    return Rack(rack_type("generic-cabinet-42u-600x1070"), [
        Device(device_type("patch-panel-24-1u"), 42), Device(device_type("switch-48-1u"), 41),
        *(Device(device_type("server-2u"), u) for u in range(4, 40, 2)),
    ])  # fmt: skip


def network_cabinet() -> Rack:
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


def layout() -> Layout:
    sp = spaces()
    lay = Layout(hall(), list(sp.values()), name="Data hall 1 · layout")
    net = RackRole("network", "Network", "#1baf7a")
    srv = RackRole("server", "Server", "#6250d6")
    ent = RackRole("entrance", "Entrance", "#eda100")
    cold = clearance("generic-cold-aisle")
    ent_rack = rack_type("generic-2-post-45u")
    lay.row(
        [Rack(ent_rack), Rack(ent_rack)],
        (1200, 1420),
        "south",
        RackGroup("er", "Entrance racks"),
        role=ent,
        space=sp["er"],
        clearance=clearance("tia-569-equipment-room"),
        tags=("carrier",),
    )
    mda = [network_cabinet()] + [Rack(rack_type("generic-cabinet-45u-800x1200"))
                                 for _ in range(4)]  # fmt: skip
    lay.row(mda, (1200, 4200), "east", RackGroup("mda", "MDA row"), role=net, space=sp["mda"],
            clearance=cold, status="active")  # fmt: skip
    rows = [("A", "south", 2530), ("B", "north", 4800), ("C", "south", 7330), ("D", "north", 9600)]
    for name, facing, y in rows:
        lay.row([server_cabinet() for _ in range(20)], (5400, y), facing,
                RackGroup(f"row-{name.lower()}", f"Row {name}"), role=srv, space=sp["eda"],
                clearance=cold)  # fmt: skip
    lay.pathways += [
        Pathway("Spine tray", ((4500, 1600), (4500, 10200)), 600, 2900),
        Pathway("Entrance tray", ((1000, 1600), (4500, 1600)), 450, 2900),
        Pathway("MDA tray", ((4500, 3600), (1800, 3600), (1800, 8600)), 450, 2700),
        *(Pathway(f"Row {n} ladder", ((4500, y + 535), (17400, y + 535)), 450, 2700)
          for n, _, y in rows),
        Pathway("Power, under the hot aisle", ((5400, 6600), (15600, 6600)), 300, -300,
                "underfloor"),
    ]  # fmt: skip
    return lay


def capacity_study() -> tuple[Layout, list]:
    """The empty hall, and the rows of server cabinets its EDA holds in hot and cold aisles."""
    sp = spaces()
    empty = Layout(hall(), list(sp.values()), name="Data hall 1 · capacity of the EDA")
    return empty, pack(empty, server_cabinet(), clearance("generic-cold-aisle"), space=sp["eda"])


def drawings() -> dict[str, Drawing]:
    """The floor plan, the capacity study and the cabinet views, by file name."""
    empty, rows = capacity_study()
    return {
        "data-hall.svg": floor_plan(layout()),
        "capacity.svg": floor_plan(empty, candidates=rows),
        "cabinet-views.svg": rack_views(network_cabinet(), clearance("tia-569-rack-access")),
    }


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for p in layout().check():
        print(f"{'warning' if p.warning else 'problem'}: {p.message}")
    empty, rows = capacity_study()
    south = capacity(empty, server_cabinet(), clearance("generic-cold-aisle"),
                     space=empty.spaces[-1])  # fmt: skip
    print(f"capacity: {sum(r.count for r in rows)} cabinets 600 × 1070 mm in {len(rows)} runs "
          f"in hot and cold aisles; {len(south)} runs where a row facing south fits")  # fmt: skip
    found = drawings()
    for name, d in found.items():
        (out / name).write_bytes(svg_file(d))
    try:
        from ictdesigntools.draw.pdf import pdf_pages
    except ImportError:
        return
    plan, study, views = found.values()
    pages = [_scaled(plan, 50), _scaled(study, 50), _scaled(views, 20)]
    (out / "data-hall.pdf").write_bytes(pdf_pages(pages, title="Data hall 1"))


def _scaled(d: Drawing, k: float) -> Drawing:
    """The drawing at 1:k, for print."""
    x, y, w, h = d.view
    return Drawing(view=(x / k, y / k, w / k, h / k), items=[Group(tuple(d.items), scale(1 / k))],
                   title=d.title, desc=d.desc, units=d.units, stroke=d.stroke / k,
                   font=d.font / k, styles=d.styles)  # fmt: skip


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "data-hall"))
