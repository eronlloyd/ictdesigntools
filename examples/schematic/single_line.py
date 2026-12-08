"""Single line diagrams drawn with ``ictdesigntools.schematic``: power to a telecom room's
cabinets, a backbone from the carriers to the telecom rooms, and one circuit's path from the
entrance room to a switch port.

    python examples/schematic/single_line.py [out_dir]

Writes ``power-single-line.svg``, ``backbone-single-line.svg`` and ``entrance-to-rack.svg``,
and a PDF and DXF of each
when ``ictdesigntools[pdf]`` and ``ictdesigntools[dxf]`` are installed. The telecom diagrams
use the symbols of ``schematic.telecom`` and the power single line those of
``schematic.power``.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.schematic import (
    UPS,
    Breaker,
    Cabinet,
    Carrier,
    Dot,
    Generator,
    Ground,
    Label,
    Line,
    Link,
    Outlet,
    Panelboard,
    PatchPanel,
    RackPDU,
    Room,
    Schematic,
    SpliceClosure,
    Switch,
    TransferSwitch,
    Transformer,
    Utility,
)

CABINETS = ("A01", "A02", "A03", "A04")


def power() -> Schematic:
    """Utility and generator through a transfer switch and a UPS to a panelboard, and a branch
    breaker, rack PDU and cabinet for each cabinet, in the IEEE 315 symbols of
    ``schematic.power``. Power equipment is on the power layer, cabinets on equipment."""
    d = Schematic("TR-2 power single line")
    d += Utility("Utility\n13.2 kV").down()
    d += Transformer().length(16).label("T-1  500 kVA\n13.2 kV : 480Y/277 V")
    d += Breaker().length(12).label("MB  800 A")
    d += (ats := TransferSwitch(w_mm=22))
    d += Breaker().left().at(ats.alternate).length(14).label("400 A")
    d += Line().length(4)
    d += Generator("GEN-1\n500 kW, 480 V")
    d += Breaker().down().at(ats.load).length(14).label("400 A")
    d += UPS("UPS-A  80 kVA\ndouble conversion", id="ups-a", kva=80)
    d += Breaker().length(14).label("225 A")
    d += Transformer().length(16).label("T-2  75 kVA\n480 : 208Y/120 V")
    d += Line().length(4)
    d += (pp := Panelboard("PP-2A  208Y/120 V  42 circuits", taps=len(CABINETS), w_mm=104))
    d += Line().left().at(pp.west).length(6)
    d += Ground()
    for i, rack in enumerate(CABINETS):
        tap = getattr(pp, f"tap{i + 1}")
        d += Breaker().down().at(tap).length(14).label(f"{2 * i + 1},{2 * i + 3}\n30 A 2P")
        d += RackPDU(f"PDU-{rack}-A", id=f"pdu-{rack}-a")
        d += Line().length(5)
        d += Cabinet(f"Cabinet\n{rack}", id=f"cab-{rack}")
    return d


def elbow(d: Schematic, start, end, media: str = "", label: str = "") -> None:
    """A link from ``start`` to ``end`` that runs across, then up or down, then across, as a
    single line diagram draws it (routed connections come with #161's M4)."""
    mid = (start[0] + end[0]) / 2
    d += Link(media).right().at(start).tox(mid)
    if abs(end[1] - start[1]) > 1e-6:
        d += Link(media).down().toy(end[1])
    d += Link(media, label=label).right().tox(end[0])


def backbone() -> Schematic:
    """Two carriers spliced in the entrance room, a trunk on to the main distribution area,
    and a backbone up to a panel and switch in each telecom room, in the telecom symbols of
    ``schematic.telecom``."""
    d = Schematic("Backbone single line")
    d += (ca := Carrier("Carrier A", id="carrier-a")).right()
    d += (cb := Carrier("Carrier B", id="carrier-b").at(ca.sw, 0, 8).anchor("nw"))
    x = ca.east[0] + 30
    d += Link("smf-os2").at(ca.east).tox(x).label("OSP 24f")
    d += (sa := SpliceClosure("SC-01"))
    d += Link("smf-os2").at(cb.east).tox(x).label("OSP 24f")
    d += (sb := SpliceClosure("SC-02"))
    mid_y = (sa.center[1] + sb.center[1]) / 2
    d += (
        mc := PatchPanel("FP-MDA-01", ports=48, media="fiber").right().at((sa.east[0] + 52, mid_y))
    )
    elbow(d, sa.east, mc.west, "smf-os2", "OS2 24f")
    elbow(d, sb.east, mc.west, "smf-os2")
    d += Link("smf-os2").right().at(mc.east).length(14).label("LC cord")
    d += (core := Switch("Core-1", ports=48, uplinks=8, id="core-1"))
    d += (
        Room(
            "ER-1",
            sa.east[0] - sa.west[0] + 24,
            sb.south[1] - sa.north[1] + 18,
            kind="entrance-room",
        )
        .anchor("nw")
        .at((sa.west[0] - 8, sa.north[1] - 12))
    )
    d += (
        Room("MDA", core.east[0] - mc.west[0] + 12, 30, kind="mda")
        .anchor("nw")
        .at((mc.west[0] - 6, mc.north[1] - 12))
    )
    d += Link("smf-os2").up().at(mc.north).length(26)
    d += (hub := Dot())
    for i, room in enumerate(("TR-1", "TR-2", "TR-3")):
        d.move_to(hub.center)
        x = mc.center[0] + (i - 1) * 52
        if i != 1:
            d += Link("smf-os2").right().tox(x)
        d += Link("smf-os2", count=2).up().length(22).label("OS2 12f")
        d += (pp := PatchPanel(f"FP-{room}", ports=24, media="fiber"))
        d += Link("smf-os2").length(6)
        d += (sw := Switch(f"SW-{room}", ports=48, uplinks=4))
        d += (
            Room(room, 46, pp.south[1] - sw.north[1] + 16, kind="telecommunications-room")
            .anchor("nw")
            .at((pp.center[0] - 23, sw.north[1] - 11))
        )
        d += Link("cat6a").up().at(sw.north).length(16)
        d += Outlet(f"{room}-WA-001")
    return d


def entrance_to_rack() -> Schematic:
    """One circuit's path, left to right: the carrier, its demarc in the entrance room, the
    main cross-connect, the horizontal cross-connect and the patch panel in the cabinet that
    holds the switch. Each link is drawn by its media and labeled with its cable."""
    d = Schematic("Entrance to rack: circuit 10G-DIA-001")
    d += Carrier("Carrier A").right()
    hops = [
        ("smf-os2", "OSP 2f", "Demarc", "ER-1", "entrance-room"),
        ("smf-os2", "OS2 2f, 18 m", "MC FP-01", "MDA", "mda"),
        ("smf-os2", "OS2 24f trunk, 62 m", "HC FP-04", "HDA-2", "hda"),
        ("smf-os2", "OS2 12f, 9 m", "FP-A03", "", ""),
    ]
    for media, cable, panel, room, kind in hops:
        d += Link(media).length(36).label(cable)
        d += (pp := PatchPanel(panel, ports=12, media="fiber"))
        if kind:
            d += (
                Room(room, pp.east[0] - pp.west[0] + 8, 26, kind=kind)
                .anchor("nw")
                .at((pp.west[0] - 4, pp.north[1] - 12))
            )
    cab = d.elements[-1]
    d += Link("smf-os2").length(22).label("LC cord, 2 m")
    d += (sw := Switch("SW-A03-01  port 49"))
    d += (
        Room("Cabinet A03", sw.east[0] - cab.west[0] + 8, 26)
        .anchor("nw")
        .at((cab.west[0] - 4, cab.north[1] - 12))
    )
    d += Label("10G LR, 1310 nm").at(sw.south, 0, 4)
    return d


def drawings() -> dict[str, Drawing]:
    return {
        "power-single-line.svg": power().drawing(),
        "backbone-single-line.svg": backbone().drawing(),
        "entrance-to-rack.svg": entrance_to_rack().drawing(),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, sch in (("power-single-line", power()), ("backbone-single-line", backbone()),
                      ("entrance-to-rack", entrance_to_rack())):  # fmt: skip
        for ext in (".svg", ".pdf", ".dxf"):
            try:
                print(f"Wrote {sch.save(out / (name + ext))}")
            except ImportError as e:
                print(f"{ext[1:].upper()} output needs an extra: {e}")
