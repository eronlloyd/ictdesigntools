"""A four-story building's telecommunications bonding to ANSI/TIA-607, checked and drawn as a
riser.

    python examples/schematic/bonding.py [out_dir]

Writes ``bonding-riser.svg``, and a PDF of it when ``ictdesigntools[pdf]`` is installed.
``pdf()`` puts this riser and the same building's backbone riser
(``examples/schematic/backbone.py``) on two pages of one PDF, sharing a switch per layer.

The entrance room on the ground floor holds the primary bonding busbar (PBB), bonded to the
electrical service by the TBC, with the room's panelboard, building steel, racks and the
supplementary bonding grid under them. Two telecommunications rooms on each floor above have
a secondary bonding busbar (SBB) each, on one of two bonding backbones (TBBs), A and B, joined
by a backbone bonding conductor (BBC) on the top floor. ``spaces.bonding.check`` sizes each
conductor and finds three things to fix, which the riser numbers in red.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.schematic.models import from_bonding
from ictdesigntools.spaces.bonding import Backbone, BondedRoom, Building, check


def building() -> Building:
    b = Building("Building 1", service="Main switchboard MSB", tbc_size="3/0 AWG",
                 bbc_floors=(4,), bbc_size="3/0 AWG")  # fmt: skip
    b.rooms.append(BondedRoom("ER-1", 1, kind="entrance-room", busbar="PBB", panel=True,
                              steel=True, racks=6, grid=True))  # fmt: skip
    for floor in (2, 3, 4):
        for side in "AB":
            b.rooms.append(BondedRoom(
                f"TR-{floor}{side}", floor, panel=side == "A", steel=True, racks=2,
                # Three things to find: an unbonded panelboard, a rack without its RBC …
                panel_bonded=(floor, side) != (3, "A"),
                racks_bonded=1 if (floor, side) == (2, "B") else None,
            ))  # fmt: skip
    b.backbones += [
        Backbone("TBB-A", ("ER-1", "TR-2A", "TR-3A", "TR-4A"), length_m=14),
        # … and a backbone installed too small for its length.
        Backbone("TBB-B", ("ER-1", "TR-2B", "TR-3B", "TR-4B"), length_m=16, size="2 AWG"),
    ]
    return b


def riser():
    d = from_bonding(building())
    d.legend()
    d.notes([
        "Bonding to ANSI/TIA-607. Sizes from its tables as specifications reproduce them; "
        "check against the standard.",
        "Bonding conductors are insulated copper, green or marked green, and run without "
        "splices where practicable.",
        "Bond each panelboard's ACEG bus and accessible building steel to the room's busbar.",
    ])  # fmt: skip
    return d


def drawings() -> dict[str, Drawing]:
    return {"bonding-riser.svg": riser().drawing()}


def pdf() -> bytes:
    """The bonding riser and the backbone riser of the same building, a page each, at full
    size; needs ``ictdesigntools[pdf]``."""
    from ictdesigntools.draw.pdf import pdf_pages

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import backbone

    pages = [riser().drawing(), backbone.riser().drawing()]
    return pdf_pages(pages, title="Building 1 · telecommunications bonding and backbone")


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for p in check(building()).problems:
        print(f"{p.kind}: {p.message}")
    d = riser()
    for ext in (".svg", ".pdf"):
        try:
            print(f"Wrote {d.save(out / ('bonding-riser' + ext))}")
        except ImportError as e:
            print(f"{ext[1:].upper()} output needs an extra: {e}")
