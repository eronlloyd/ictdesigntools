"""A data hall's power and telecom single lines in a BICSI 002 Class 3 configuration:
concurrently maintainable, with N+1 components and two distribution paths, so any one
component or path can be taken out for maintenance without dropping the load.

    python examples/schematic/class3.py [out_dir]

Writes ``class3-power.svg`` and ``class3-telecom.svg``, each with a legend of its symbols and
general notes, and a PDF and a DXF of each (its layers by US National CAD Standard names)
when ``ictdesigntools[pdf]`` and ``ictdesigntools[dxf]`` are installed. ``drawings()`` adds
``class3-telecom-cabling.svg``, the telecom diagram with its bonding and notes layers hidden,
and ``pdf()`` puts both diagrams in one PDF whose layers a viewer can switch.

Power (Class F3): a utility service and N+1 generators on a paralleling bus feed two transfer
switches, each to its own N+1 UPS, PDU transformer and remote power panel, so every cabinet
is dual-corded from an A path and a B path. Telecom (Class C3): two access providers enter on
diverse outside plant pathways, at least 20 m apart, the main distribution area has two core
switches, and each horizontal distribution area takes a backbone from each core on a
separate pathway.
"""

import itertools
import sys
from dataclasses import replace
from pathlib import Path

from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.schematic import (
    UPS,
    Bond,
    Breaker,
    Busbar,
    Cabinet,
    Carrier,
    Demarc,
    Dot,
    Generator,
    Ground,
    Label,
    Line,
    Link,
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

CABINETS = ("B01", "B02", "B03", "B04")


def power() -> Schematic:
    """Utility and N+1 generators through A and B transfer switches, UPSs, transformers and
    remote power panels to dual-corded cabinets."""
    d = Schematic("Data hall 2 power single line: BICSI Class F3")
    # Generators, N+1 (two carry the load), on a paralleling bus.
    gens = []
    for i in range(3):
        d += Generator(f"GEN-{i + 1}", kw=1500).down().at((-150 + i * 34, -12))
        d += Breaker(trip_a=2000, frame_a=2000, poles=3, aic_ka=65, device="52").length(16).main()
        gens.append(d.here)
    d += (
        (
            pg := Panelboard(
                "PSG-1  paralleling bus  480Y/277 V\nN+1: any two generators carry the load",
                taps=2,
                w_mm=96,
            )
        )
        .down()
        .anchor("north")
        .at((gens[1][0], gens[1][1] + 8))
    )
    for x, y in gens:
        d += Line().down().at((x, y)).toy(pg.north[1]).main()
    # Utility service.
    d += Utility("Utility", volts="13.2 kV", fault_ka=25).down().at((40, -6))
    d += (
        Transformer("T-1", kva=2500, primary="13.2 kV", secondary="480Y/277", z_pct=5.75)
        .length(18)
        .main()
    )
    d += Breaker("MB", trip_a=4000, frame_a=4000, poles=3, aic_ka=65, device="52").length(14).main()
    d += (sw := Panelboard("SWGR-1", taps=2, w_mm=200, volts="480Y/277 V", bus_a=4000))
    d += Line().right().at(sw.east).length(6)
    d += Ground()
    rpps = {}
    for side, tap, gen_tap in (("A", sw.tap1, pg.tap1), ("B", sw.tap2, pg.tap2)):
        d += (
            Breaker(trip_a=1600, frame_a=1600, poles=3, aic_ka=65, device="52")
            .down()
            .at(tap)
            .length(16)
            .main()
        )
        d += Line().toy(sw.south[1] + 40).main()
        d += (ats := TransferSwitch(f"ATS-{side}", w_mm=16, amps_a=1200, poles=4)).anchor("normal")
        d.route(gen_tap, ats.alternate, main=True)
        d += (
            Breaker(trip_a=1200, frame_a=1200, poles=3, device="52")
            .down()
            .at(ats.load)
            .length(14)
            .main()
        )
        d += (
            ups := UPS(
                f"UPS-{side}", kw=750, redundancy="4 × 250 kW, N+1", id=f"ups-{side.lower()}"
            )
        )
        d += Label(f"Path {side}", align="end").at(ups.west, -6, 1)
        d += Breaker(trip_a=800, frame_a=800, poles=3, device="52").length(14).main()
        d += (
            Transformer(f"PDU-{side}", kva=300, primary=480, secondary="208Y/120").length(16).main()
        )
        d += Line().length(4).main()
        d += (
            rpp := Panelboard(
                f"RPP-{side}",
                taps=len(CABINETS),
                w_mm=84,
                volts="208Y/120 V",
                bus_a=400,
                sccr_ka=22,
            )
        )
        rpps[side] = rpp
    # Dual-corded cabinets: a rack PDU on each path, each on a branch circuit of its own.
    top = rpps["A"].south[1] + 10
    for i, cab in enumerate(CABINETS):
        x = sw.center[0] + (i - 1.5) * 44
        y = top + 42
        d += (pa := RackPDU(f"PDU-{cab}-A")).down().at((x - 9, y)).anchor("north")
        d += (pb := RackPDU(f"PDU-{cab}-B")).down().at((x + 9, y)).anchor("north")
        d += Cabinet(f"Cabinet {cab}", w_mm=34).down().at((x, pa.south[1] + 5)).anchor("north")
        for side, pdu, level in (("A", pa, top + 4 + 3 * (3 - i)), ("B", pb, top + 20 + 3 * i)):
            d += Breaker().down().at(rpps[side].anchors[f"tap{i + 1}"]).length(10)
            d += Line().toy(level)
            d += Line().right().tox(pdu.north)
            d += Line().down().toy(pdu.north)
    d += Label("Branch circuits\n30 A 2P, 208 V", align="end").at((sw.center[0] - 96, top + 18))
    d.legend()
    d.notes(
        [
            "Drawn to BICSI 002 Class 3 (F3): N+1 components and two distribution paths.",
            "Every cabinet is fed from both paths; either path carries the whole load.",
            "Ratings are for illustration; size every device from the load study.",
            "Heavy lines are the main path to each RPP; branch circuits are light (ISO 128).",
        ]
    )
    return d


def telecom() -> Schematic:
    """Two access providers on diverse pathways into the entrance room, a trunk from each
    demarc to the main distribution area's two cores, and each horizontal distribution area's
    pair of leaf switches fed from both cores, on to dual-homed equipment cabinets."""
    d = Schematic("Data hall 2 telecom single line: BICSI Class C3")
    rows = {}
    for n, y in ((1, 0.0), (2, 60.0)):
        d += (c := Carrier(f"Access provider {'AB'[n - 1]}", id=f"ap-{n}")).right().at((0, y))
        d += Link("smf-os2").length(34).label(f"OSP pathway {n}, MH-{n}\n144f")
        d += (sc := SpliceClosure(f"SC-0{n}"))
        d += Link("smf-os2").length(14)
        d += (dm := Demarc(f"DEMARC {n}"))
        d += Link("smf-os2").length(36).label(f"Trunk {n}, OS2 48f")
        d += (fp := PatchPanel(f"FP-MDA-0{n}", ports=48, media="fiber",
                               ident=f"1MDA.A0{n}-42"))  # fmt: skip
        d += Link("smf-os2").length(12)
        d += (core := Switch(f"Core-{n}", ports=32, id=f"core-{n}"))
        rows[n] = (c, sc, dm, fp, core)
    d += Label("Pathways 1 and 2 are at least 20 m apart", align="start").at(rows[2][0].sw, 0, 10)
    c1, c2 = rows[1][4], rows[2][4]
    d += Link("smf-os2", count=2).down().at(c1.south).toy(c2.north).label("ISL 2 × 400G")
    sc1, sc2, dm1 = rows[1][1], rows[2][1], rows[1][2]
    d += (
        Room("ER-1", dm1.east[0] - sc1.west[0] + 14, sc2.south[1] - sc1.north[1] + 26,
             kind="entrance-room", ident="1ER")
        .anchor("nw").at((sc1.west[0] - 7, sc1.north[1] - 13))
    )  # fmt: skip
    fp1, fp2 = rows[1][3], rows[2][3]
    d += (
        Room("MDA", c1.east[0] - fp1.west[0] + 14, fp2.south[1] - fp1.north[1] + 26,
             kind="mda", ident="1MDA")
        .anchor("nw").at((fp1.west[0] - 7, fp1.north[1] - 13))
    )  # fmt: skip
    # Each HDA has a leaf switch on each core. Backbone A (Core-1) and backbone B (Core-2) run
    # on separate pathways, so either can be cut without isolating an HDA.
    x = c1.east[0] + 64
    leaves: dict[tuple[int, str], Switch] = {}
    for h, y in ((1, -16.0), (2, 52.0)):
        pair = []
        for side, dy in (("A", 0.0), ("B", 24.0)):
            d += (leaf := Switch(f"Leaf-{h}{side}", ports=48, uplinks=4)).right().at((x, y + dy))
            leaves[h, side] = leaf
            pair.append(leaf)
        d += (
            Room(f"HDA-{h}", pair[0].east[0] - pair[0].west[0] + 14,
                 pair[1].south[1] - pair[0].north[1] + 26, kind="hda", ident=f"1HDA{h}")
            .anchor("nw").at((pair[0].west[0] - 7, pair[0].north[1] - 13))
        )  # fmt: skip
        # Dual-homed equipment cabinets: a link from each leaf to each cabinet.
        cabs = []
        for i, leaf in enumerate(pair):
            at = (leaf.east[0] + 40, leaf.center[1])
            cab = f"B0{2 * h - 1 + i}"
            d += (eda := Cabinet(f"EDA {cab}", w_mm=22, h_mm=14, ident=f"1DC.{cab}").right()
                  .at(at).anchor("west"))  # fmt: skip
            cabs.append(eda)
        for leaf in pair:
            for eda in cabs:
                d += Link("mmf-om4").at(leaf.east).to(eda.west)
    for core, side, gap, label in ((c1, "A", 14, "Backbone A"),
                                   (c2, "B", 30, "Backbone B")):  # fmt: skip
        d += Link("smf-os2").right().at(core.east).tox(core.east[0] + gap)
        d += (hub := Dot())
        for h in (1, 2):
            leaf = leaves[h, side]
            go = Link("smf-os2").at(hub.center)
            d += (go.down() if leaf.west[1] > hub.center[1] else go.up()).toy(leaf.west)
            d += Link("smf-os2").right().tox(leaf.west)
        d += Label(label, align="start").at((hub.center[0] + 2, leaves[1, side].west[1] - 2.5))
    # Bonding (TIA-607): the PBB in the entrance room, an SBB in each other room, joined by
    # the TBB, and the TBC from the PBB to the electrical service's grounding electrode.
    rooms = [e for e in d.elements if isinstance(e, Room)]
    y = max(r.south[1] for r in rooms) + 16
    bars = []
    x = -1e9
    for room in sorted(rooms, key=lambda r: (r.center[0], r.center[1])):
        role = "PBB" if room.space_kind == "entrance-room" else "SBB"
        x = max(room.center[0], x + 60)  # HDAs one above the other: side by side here
        bar = Busbar(f"{role} {room.text}", role=role, taps=1, w_mm=20)
        d += bar.right().at((x, y)).anchor("center")
        bars.append(bar)
    for a, b in itertools.pairwise(bars):
        d += Bond("TBB", size="#3/0 AWG").right().at(a.east).tox(b.west)
    d += Bond("TBC", size="#3/0 AWG").down().at(bars[0].tap1).length(12)
    d += Ground()
    d.legend()
    d.notes(
        [
            "Drawn to BICSI 002 Class 3 (C3): diverse entrances and redundant core and backbone.",
            "Outside plant pathways 1 and 2 are at least 20 m apart over their whole length.",
            "Backbones A and B run in separate pathways; no single pathway carries both.",
            "Identifiers follow ANSI/TIA-606; bonding follows ANSI/TIA-607.",
        ]
    )
    return d


def hide(d: Drawing, *names: str) -> Drawing:
    """A copy of ``d`` with the named layers hidden: still in the file, switched off."""
    layers = dict(d.layers)
    for n in names:
        layers[n] = replace(d.layer(n), visible=False)
    return replace(d, layers=layers)


def drawings() -> dict[str, Drawing]:
    telecom_ = telecom().drawing()
    return {
        "class3-power.svg": power().drawing(),
        "class3-telecom.svg": telecom_,
        # What a cabling crew needs: bonding, labels on spaces and the notes switched off.
        "class3-telecom-cabling.svg": hide(telecom_, "power", "notes"),
    }


def pdf() -> bytes:
    """Both single lines in one PDF, a page each at full size, sharing one set of layer
    switches; needs ``ictdesigntools[pdf]``."""
    from ictdesigntools.draw.pdf import pdf_pages

    pages = [power().drawing(), telecom().drawing()]
    return pdf_pages(pages, title="Data hall · BICSI Class 3 single lines")


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, sch in (("class3-power", power()), ("class3-telecom", telecom())):
        for ext in (".svg", ".pdf", ".dxf"):
            try:
                print(f"Wrote {sch.save(out / (name + ext), ncs=True)}")
            except ImportError as e:
                print(f"{ext[1:].upper()} output needs an extra: {e}")
    cabling = out / "class3-telecom-cabling.svg"
    cabling.write_bytes(svg_file(drawings()[cabling.name]))
    print(f"Wrote {cabling}")
    try:
        both = out / "class3-single-lines.pdf"
        both.write_bytes(pdf())
        print(f"Wrote {both}")
    except ImportError as e:
        print(f"PDF output needs an extra: {e}")
