"""The gallery of schematic elements: every element of ``ictdesigntools.schematic``, drawn on
its own with its anchors marked and named, as the schematics topic guide shows them.

    python examples/schematic/gallery.py [out_dir]

Writes ``gallery-generic.svg``, ``gallery-telecom.svg`` and ``gallery-power.svg``.
"""

import math
import sys
from pathlib import Path

from ictdesigntools import schematic as sch
from ictdesigntools.draw import Circle, Drawing, Text, svg_file

CELL_W, CELL_H, COLUMNS = 56.0, 32.0, 4
QUIET = {"center", "nw", "ne", "sw", "se"}  # marked with a dot, not named
ANCHOR = "#c92a2a"

GENERIC = [
    ("Line", lambda: sch.Line().right().length(24)),
    ("Arrow", lambda: sch.Arrow().right().length(24)),
    ("Gap", lambda: sch.Gap("gap").right().length(24)),
    ("Box", lambda: sch.Box("Box").right()),
    ("Dot", lambda: sch.Dot()),
    ("Dot(open=True)", lambda: sch.Dot(open=True)),
    ("Label", lambda: sch.Label("Label")),
]
TELECOM = [
    ("Room", lambda: sch.Room("TR-1", 30, 16, kind="telecommunications-room").anchor("center")),
    ("Cabinet", lambda: sch.Cabinet("A01").right()),
    ("PatchPanel (fiber)", lambda: sch.PatchPanel("FP-01", ports=12, media="fiber").right()),
    ("PatchPanel (copper)", lambda: sch.PatchPanel("PP-01", ports=12, media="copper").right()),
    ("PatchPanel (mpo)", lambda: sch.PatchPanel("MP-01", ports=6, media="mpo").right()),
    ("Switch", lambda: sch.Switch("SW-1").right()),
    ("Carrier", lambda: sch.Carrier("Carrier").right()),
    ("SpliceClosure", lambda: sch.SpliceClosure("SC-01").right()),
    ("Outlet", lambda: sch.Outlet("WA-001").right()),
    ("Link('smf-os2')", lambda: sch.Link("smf-os2").right().length(24)),
    ("Link('mmf-om4', count=4)", lambda: sch.Link("mmf-om4", count=4).right().length(24)),
    ("Link('cat6a')  Link('rg-6')", lambda: sch.Link("rg-6").right().length(24)),
    ("Demarc", lambda: sch.Demarc().right()),
    ("Busbar(role='PBB')", lambda: sch.Busbar(role="PBB", taps=2).right()),
    ("Bond('TBB')", lambda: sch.Bond("TBB").right().length(24)),
    ("BuildingSteel", lambda: sch.BuildingSteel()),
    ("BondingGrid", lambda: sch.BondingGrid().right()),
]
POWER = [
    ("Breaker", lambda: sch.Breaker().right().length(20)),
    ("Breaker(drawout=True)", lambda: sch.Breaker(drawout=True).right().length(20)),
    ("Fuse", lambda: sch.Fuse().right().length(20)),
    ("Disconnect", lambda: sch.Disconnect().right().length(20)),
    ("Transformer", lambda: sch.Transformer().right().length(20)),
    ("Battery", lambda: sch.Battery().right().length(20)),
    ("Utility", lambda: sch.Utility().right()),
    ("Generator", lambda: sch.Generator().right()),
    ("TransferSwitch", lambda: sch.TransferSwitch().right()),
    ("UPS", lambda: sch.UPS().right()),
    ("Panelboard(taps=3)", lambda: sch.Panelboard("PP-1", taps=3, w_mm=40).right()),
    ("RackPDU", lambda: sch.RackPDU("PDU-A").right()),
    ("Ground", lambda: sch.Ground()),
]

# The symbols IEC 60617 draws differently, in Schematic(symbols="iec").
IEC = [
    ("Breaker", lambda: sch.Breaker().right()),
    ("Breaker(drawout=True)", lambda: sch.Breaker(drawout=True).right().length(14)),
    ("Disconnect", lambda: sch.Disconnect().right()),
    ("Disconnect(closed=True)", lambda: sch.Disconnect(closed=True).right()),
]


def _sheet(title: str, entries, symbols: str = "ieee") -> Drawing:
    """Each element in a cell of its own, its anchors marked in red and named."""
    d = sch.Schematic(title, margin_mm=4, symbols=symbols)
    marks = []
    for i, (name, make) in enumerate(entries):
        row, col = divmod(i, COLUMNS)
        cx, cy = col * CELL_W + CELL_W / 2, row * CELL_H + CELL_H / 2 - 3
        el = make()
        el.at((cx - 12, cy) if el.rotates or (isinstance(el, sch.Box) and not
              isinstance(el, sch.Room)) else (cx, cy))  # fmt: skip
        if isinstance(el, sch.Box) and not isinstance(el, sch.Room):
            el.anchor("center").at((cx, cy))
        d.add(el)
        marks.append(Text(cx, row * CELL_H + CELL_H - 3, name, 2.2, color="#52514e",
                          layer="notes"))  # fmt: skip
        seen: dict[tuple, list[str]] = {}
        for anchor, p in el.anchors.items():
            seen.setdefault(p, []).append(anchor)
        ox, oy = el.anchors["center"]
        small = max(math.dist(p, (ox, oy)) for p in seen) < 4
        for (x, y), names in seen.items():
            marks.append(Circle(x, y, 0.45, fill=ANCHOR, layer="notes"))
            shown = [n for n in names if n not in QUIET]
            if not shown or (small and len(seen) > 1):
                continue
            ex, ey = x - ox, y - oy
            k = math.hypot(ex, ey)
            ux, uy = (ex / k, ey / k) if k else (0.0, -1.6)
            side = "end" if ux < -0.7 else "start" if ux > 0.7 else "middle"
            tx, ty = x + 1.2 * ux, y + (2.4 * uy if side == "middle" else 0.0)
            if el.rotates and names[0] not in ("start", "end"):
                # inner taps of a two-terminal element: below the line, away from its middle
                side = "middle" if not k else "end" if ex < 0 else "start"
                tx, ty = x, y + 2.8
            marks.append(Text(round(tx, 3), round(ty + 0.45, 3), ", ".join(shown), 1.3,
                              color=ANCHOR, anchor=side, layer="notes"))  # fmt: skip
    drawing = d.drawing()
    drawing.add(*marks)
    return drawing.fit(4)


def drawings() -> dict[str, Drawing]:
    return {
        "gallery-generic.svg": _sheet("Generic elements", GENERIC),
        "gallery-telecom.svg": _sheet("Telecom symbols", TELECOM),
        "gallery-power.svg": _sheet("Power symbols", POWER),
        "gallery-iec.svg": _sheet("Power symbols, IEC look", IEC, symbols="iec"),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
