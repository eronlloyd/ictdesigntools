"""Single line diagrams drawn with ``ictdesigntools.schematic``: power to a telecom room's
cabinets, a backbone from the carriers to the telecom rooms, and one circuit's path from the
entrance room to a switch port.

    python examples/schematic/single_line.py [out_dir]

Writes ``power-single-line.svg``, ``backbone-single-line.svg`` and ``entrance-to-rack.svg``,
and a PDF and DXF of each
when ``ictdesigntools[pdf]`` and ``ictdesigntools[dxf]`` are installed. The elements here are
the generic ones (boxes, lines, dots and labels); symbols for breakers, transfer switches and
UPS come later (#161).
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.schematic import Arrow, Box, Dot, Label, Line, Schematic

CABINETS = ("A01", "A02", "A03", "A04")


def power() -> Schematic:
    """Utility and generator through a transfer switch and a UPS to a panelboard, and a branch
    circuit and rack PDU for each cabinet. Power equipment and feeders are on the power layer,
    cabinets on equipment."""
    d = Schematic("TR-2 power single line")
    d += Box("Utility\n480 V 3Ø", layer="power").down()
    d += Arrow(layer="power").length(12).label("400 A")
    d += (ats := Box("ATS-1", w_mm=24, layer="power"))
    d += Line(layer="power").left().at(ats.west).length(16)
    d += Box("GEN-1\n500 kW", layer="power")
    d += Line(layer="power").down().at(ats.south).length(12).label("400 A")
    d += Box("UPS-A\n80 kVA, double conversion", layer="power", id="ups-a", kva=80)
    d += Line(layer="power").length(12).label("225 A")
    d += (pp := Box("PP-2A  208/120 V  42 circuits", w_mm=110, layer="power"))
    pitch = 26
    x0 = pp.center[0] - pitch * (len(CABINETS) - 1) / 2
    for i, rack in enumerate(CABINETS):
        d.move_to((x0 + i * pitch, pp.south[1]))
        d += Line(layer="power").down().length(14).label(f"{2 * i + 1},{2 * i + 3}\n30 A", "right")
        d += Box(f"PDU-{rack}-A", layer="power", id=f"pdu-{rack}-a")
        d += Line(layer="power").length(6)
        d += Box(f"Cabinet\n{rack}", w_mm=20, h_mm=16, id=f"cab-{rack}")
    d += Label("Branch circuits 2-pole, 30 A, L6-30R", align="start").at(pp.sw, 0, 46)
    return d


def backbone() -> Schematic:
    """Two carriers into the entrance room, on to the main distribution area, and a backbone
    up to each telecom room, fanned out from one junction."""
    d = Schematic("Backbone single line")
    d += (a := Box("Carrier A\n10G DIA", id="carrier-a")).right()
    d += (b := Box("Carrier B\n10G DIA", id="carrier-b").at(a.sw, 0, 4).anchor("nw"))
    mid_y = (a.center[1] + b.center[1]) / 2
    d += (
        er := Box("ER-1\nentrance room", w_mm=34, h_mm=b.south[1] - a.north[1], id="er-1").at(
            (a.east[0] + 22, mid_y)
        )
    )
    d += Arrow().at(a.east).tox(er.west)
    d += Arrow().at(b.east).tox(er.west)
    d += Line().right().at(er.east).length(24).label("OS2 24f")
    d += (mda := Box("MDA\nmain distribution", w_mm=34))
    d += Line().up().at(mda.north).length(10)
    d += (hub := Dot())
    for i, room in enumerate(("TR-1", "TR-2", "TR-3")):
        d.move_to(hub.center)
        x = mda.center[0] + (i - 1) * 40
        if i != 1:
            d += Line().right().tox(x)
        d += Line().up().length(14).label("OS2 12f\nCat 6A × 4", "right")
        d += Box(f"{room}\nfloor {i + 1}", w_mm=26, id=room.lower())
    return d


def entrance_to_rack() -> Schematic:
    """One circuit's path, left to right: the carrier's demarc in the entrance room, the main
    cross-connect, the horizontal cross-connect and the patch panel in the cabinet that holds
    the switch. Each link is labeled with its cable."""
    d = Schematic("Entrance to rack: circuit 10G-DIA-001")
    hops = [
        ("Demarc\nER-1 / CA-01", "OS2 2f\n18 m"),
        ("MC\nMDA / FP-01", "OS2 24f trunk\n62 m"),
        ("HC\nHDA-2 / FP-04", "OS2 LC duplex\n9 m"),
        ("Patch panel\nA03 / U42", "LC duplex cord\n2 m"),
    ]
    for i, (name, cable) in enumerate(hops):
        d += Box(name, id=f"hop-{i}")
        d += Line().right().length(28).label(cable)
    d += (sw := Box("SW-A03-01\nport 49", id="switch"))
    d += Label("10G LR, 1310 nm", align="middle").at(sw.south, 0, 4)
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
