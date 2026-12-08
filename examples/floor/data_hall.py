"""A data hall laid out with ictdesigntools.spaces.floor: the floor and its grids, the spaces
and the TIA-942 cabling hierarchy, rows of cabinets in hot and cold aisles, perforated tiles,
telecom and power pathways, cable routes to the MDA, and the checks; a capacity study of the
empty hall with rows facing north and south and with rows facing east and west; the same hall
with deliberate mistakes for every check; and the plan, side, front and rear views of one
cabinet with its clearances.

    python examples/floor/data_hall.py [output folder]

writes the drawings as SVG (data-hall, spaces, routes, dimensions, checks, capacity,
capacity-east-west, cabinet-views), checks.txt, routes.csv, netbox.json and, with
ictdesigntools[pdf], data-hall.pdf with every drawing at 1:50 (the plans) and 1:20 (the
cabinet), and with ictdesigntools[dxf], data-hall.dxf.
"""

import json
import sys
from dataclasses import replace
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
from ictdesigntools.spaces.netbox import to_netbox
from ictdesigntools.spaces.rack_views import rack_views
from ictdesigntools.spaces.racks import Device, DeviceType, Rack, device_type, rack_type
from ictdesigntools.spaces.routes import lengths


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
            12.0,
            concentrated_kn=4.45,
            rolling_kn=2.67,
            raised_floor_mm=600,
            tile_mm=600,
            source="Example ratings: the slab from the structural engineer, the tiles from the "
            "access floor's data sheet",
        ),
        ceiling_mm=3600,
        grids=(Grid(), Grid("Columns", pitch=7200, pitch_y=6600, kind="columns")),
        code="1DC",
    )


def spaces() -> dict[str, Space]:
    """The entrance room, the MDA it serves and the EDA the MDA serves (TIA-942)."""
    er = Space("entrance-room", "Entrance room", rect(0, 0, 4800, 3000))
    mda = Space("mda", "Main distribution area", rect(0, 3000, 4800, 7200), served_by=er)
    eda = Space("eda", "Equipment distribution area", rect(4800, 0, 13500, 13200), served_by=mda)
    return {"er": er, "mda": mda, "eda": eda}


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
                "underfloor", service="power"),
    ]  # fmt: skip
    lay.power_separation_mm = 300  # a design value: TIA-569 asks for separation, not a number
    lay.perforate()
    return lay


def battery_cabinet() -> Rack:
    """A cabinet of battery modules: heavy enough to need care rolling it in."""
    module = DeviceType("Battery module 3U", 3, weight_kg=90, slug="battery-3u")
    return Rack(rack_type("generic-cabinet-45u-800x1200"),
                [Device(module, u) for u in range(1, 43, 3)], name="BATT-01")  # fmt: skip


def mistakes() -> Layout:
    """The hall with one mistake for each check: a zone distribution area cabled from the
    entrance room, a perforated tile in a hot aisle, a busway beside a cable ladder, a battery
    cabinet over the floor's ratings, and a cabinet off the tile lines."""
    lay = layout()
    lay.name = "Data hall 1 · checks"
    er, _, eda = lay.spaces
    lay.spaces.append(Space("zda", "Zone distribution area 1", rect(17400, 10800, 900, 1800),
                            parent=eda, served_by=er))  # fmt: skip
    g = lay.floor.tiles
    lay.perforated.append((g.snap(9000) + 300, 6900))  # the hot aisle between rows B and C
    lay.pathways.append(Pathway("Busway B", ((5400, 5750), (17400, 5750)), 200, 2700,
                                service="power"))  # fmt: skip
    mda = [i for i, p in enumerate(lay.racks) if p.group and p.group.slug == "mda"]
    last = lay.racks[mda[-1]]
    lay.racks[mda[-1]] = replace(last, rack=battery_cabinet())
    d = [i for i, p in enumerate(lay.racks) if p.group and p.group.slug == "row-d"]
    lay.racks[d[-1]] = replace(lay.racks[d[-1]], x=lay.racks[d[-1]].x + 300)
    return lay


def mda_routes(lay: Layout) -> list:
    """The routes from the first and last cabinet of every row to MDA-01."""
    mda = next(p for p in lay.racks if p.rack.name == "MDA-01")
    rows = {}
    for p in lay.racks:
        if p.group and p.group.slug.startswith("row-"):
            rows.setdefault(p.group.slug, []).append(p)
    ends = {lay.racks.index(r[i]) for r in rows.values() for i in (0, -1)}
    return [r for r in lengths(lay, mda, slack_m=3.0) if r.a in ends]


def capacity_study(axis: str = "x") -> tuple[Layout, list]:
    """The empty hall, and the rows of server cabinets its EDA holds in hot and cold aisles:
    rows running east to west (facing north and south), or with ``axis="y"`` north to south
    (facing east and west)."""
    sp = spaces()
    way = "facing east and west" if axis == "y" else "facing north and south"
    empty = Layout(hall(), list(sp.values()), name=f"Data hall 1 · capacity of the EDA, {way}")
    return empty, pack(empty, server_cabinet(), clearance("generic-cold-aisle"), space=sp["eda"],
                       axis=axis)  # fmt: skip


def drawings() -> dict[str, Drawing]:
    """Every drawing, by file name."""
    lay = layout()
    empty, rows = capacity_study()
    empty_y, rows_y = capacity_study("y")
    plan = floor_plan(lay, labels="identifier")
    spaces_plan = floor_plan(lay, clearances=False, hierarchy=True, problems=False,
                             title="Data hall 1 · spaces and the cabling hierarchy")  # fmt: skip
    routes_plan = floor_plan(lay, clearances=False, routes=mda_routes(lay), drops=True,
                             problems=False,
                             title="Data hall 1 · cable routes to MDA-01")  # fmt: skip
    dims = floor_plan(lay, clearances=False, dimensions=True, problems=False,
                      title="Data hall 1 · setting out")  # fmt: skip
    return {
        "data-hall.svg": plan,
        "spaces.svg": spaces_plan,
        "routes.svg": routes_plan,
        "dimensions.svg": dims,
        "checks.svg": floor_plan(mistakes()),
        "capacity.svg": floor_plan(empty, candidates=rows),
        "capacity-east-west.svg": floor_plan(empty_y, candidates=rows_y),
        "cabinet-views.svg": rack_views(network_cabinet(), clearance("tia-569-rack-access")),
    }


def report(lay: Layout) -> str:
    """The checks of a layout, one line each."""
    return "\n".join(f"{'warning' if p.warning else 'problem'} ({p.kind}): {p.message}"
                     for p in lay.check())  # fmt: skip


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    lay = layout()
    text = [f"# {lay.name}", report(lay), "", "# Data hall 1 · checks", report(mistakes())]
    empty, rows = capacity_study()
    _, rows_y = capacity_study("y")
    south = capacity(empty, server_cabinet(), clearance("generic-cold-aisle"),
                     space=empty.spaces[-1])  # fmt: skip
    n, n_y = sum(r.count for r in rows), sum(r.count for r in rows_y)
    text += ["", f"capacity: {n} cabinets 600 × 1070 mm in {len(rows)} runs facing north and "
             f"south, {n_y} in {len(rows_y)} runs facing east and west; {len(south)} runs where "
             "a row facing south fits"]  # fmt: skip
    (out / "checks.txt").write_text("\n".join(text) + "\n")
    print("\n".join(text))
    lines = ["rack,to,pathways,horizontal_m,vertical_m,slack_m,length_m"]
    for r in mda_routes(lay):
        lines.append(f"{lay.identifier(lay.racks[r.a])},MDA-01,{' > '.join(r.pathways)},"
                     f"{r.horizontal_m},{r.vertical_m},{r.slack_m},{r.length_m}")  # fmt: skip
    (out / "routes.csv").write_text("\n".join(lines) + "\n")
    (out / "netbox.json").write_text(json.dumps(to_netbox(lay, "Example campus"), indent=2) + "\n")
    found = drawings()
    for name, d in found.items():
        (out / name).write_bytes(svg_file(d))
    try:
        from ictdesigntools.draw.dxf import to_dxf

        (out / "data-hall.dxf").write_bytes(to_dxf(found["data-hall.svg"]))
    except ImportError:
        pass
    try:
        from ictdesigntools.draw.pdf import pdf_pages
    except ImportError:
        return
    pages = [_scaled(d, 20 if name.startswith("cabinet") else 50) for name, d in found.items()]
    (out / "data-hall.pdf").write_bytes(pdf_pages(pages, title="Data hall 1"))


def _scaled(d: Drawing, k: float) -> Drawing:
    """The drawing at 1:k, for print."""
    x, y, w, h = d.view
    return Drawing(view=(x / k, y / k, w / k, h / k), items=[Group(tuple(d.items), scale(1 / k))],
                   title=d.title, desc=d.desc, units=d.units, stroke=d.stroke / k,
                   font=d.font / k, styles=d.styles, layers=d.layers)  # fmt: skip


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "data-hall"))
