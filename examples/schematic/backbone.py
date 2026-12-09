"""A four-story building's backbone cabling, checked and drawn as a riser.

    python examples/schematic/backbone.py [out_dir]

Writes ``backbone-riser.svg``, and a PDF of it when ``ictdesigntools[pdf]`` is installed.

The main cross-connect is in the entrance room on the ground floor. A telecommunications room
on each floor above takes two singlemode backbones, A and B, up separate riser sleeves, so
that either can be cut without isolating the room (``diverse=True``), and a copper backbone
for voice. ``spaces.backbone.check`` finds three things to fix, which the riser numbers in
red.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.schematic.models import from_backbone
from ictdesigntools.spaces.backbone import (
    BackboneCable,
    BackboneSpace,
    BuildingBackbone,
    RiserPathway,
    check,
)

OS2_24F_MM = 10.5  # a typical 24-fiber indoor/outdoor singlemode cable
CAT3_100PR_MM = 24.0  # a typical 100-pair Category 3 riser cable


def building() -> BuildingBackbone:
    b = BuildingBackbone("Building 1", diverse=True)
    b.spaces.append(BackboneSpace("ER-1", 1, kind="entrance-room"))
    b.spaces += [BackboneSpace(f"TR-{f}", f) for f in (2, 3, 4)]
    b.pathways += [RiserPathway("SLV-A", "emt", 103), RiserPathway("SLV-B", "emt", 103),
                   RiserPathway("SLV-V", "emt", 53)]  # fmt: skip
    for f in (2, 3, 4):
        rise_m = 15 + 4.5 * (f - 1)
        # TR-4's B backbone was pulled up the A sleeve: one of the three things to find.
        b_sleeve = "SLV-A" if f == 4 else "SLV-B"
        b.cables += [
            BackboneCable(f"BB-{f}A", "ER-1", f"TR-{f}", "smf-os2", 24, rise_m,
                          pathways=("SLV-A",), od_mm=OS2_24F_MM, path="A"),
            BackboneCable(f"BB-{f}B", "ER-1", f"TR-{f}", "smf-os2", 24, rise_m + 12,
                          pathways=(b_sleeve,), od_mm=OS2_24F_MM, path="B"),
            # Three 100-pair riser cables are too many for one 53 (2") conduit.
            BackboneCable(f"BB-{f}V", "ER-1", f"TR-{f}", "cat3", 100, rise_m,
                          pathways=("SLV-V",), od_mm=CAT3_100PR_MM, voice=True),
        ]  # fmt: skip
    # A Category 6A data backbone too long for a permanent link.
    b.cables.append(BackboneCable("BB-4D", "ER-1", "TR-4", "cat6a", 4, 96))
    return b


def riser():
    d = from_backbone(building())
    d.legend()
    d.notes([
        "Backbone cabling to ANSI/TIA-568 and pathways to TIA-569; distances from TIA-568 as "
        "published summaries give them; check against the standard.",
        "Backbones A and B run in separate risers so either can be cut without isolating a "
        "room (TIA-942, BICSI 002 Class 3).",
        "Leave each sleeve at most 40% full, and keep a spare sleeve in each riser.",
    ])  # fmt: skip
    return d


def drawings() -> dict[str, Drawing]:
    return {"backbone-riser.svg": riser().drawing()}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for p in check(building()).problems:
        print(f"{p.kind}: {p.message}")
    d = riser()
    for ext in (".svg", ".pdf"):
        try:
            print(f"Wrote {d.save(out / ('backbone-riser' + ext))}")
        except ImportError as e:
            print(f"{ext[1:].upper()} output needs an extra: {e}")
