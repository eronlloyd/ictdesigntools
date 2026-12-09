"""Comparisons for the visual diff feature post: two revisions of the data hall of
examples/floor/data_hall.py, and two of the campus network of examples/schematic/network.py,
the old in blue and the new in red.

    python examples/blog/visual_diff.py [out_dir]

Writes ``compare-hall.svg``, ``compare-campus-overlay.svg`` (every moved shape a change, as
an overlay tool shows it), ``compare-campus.svg`` (with the moves told apart) and, with
``ictdesigntools[pdf]``, ``compare-hall.pdf`` and ``compare-campus.pdf``, whose layer panels
switch each change on and off. Open the SVGs in Inkscape to see the same layers there.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.draw.diff import DrawingDiff, compare
from ictdesigntools.network.topology import Device, NetLink, Topology
from ictdesigntools.spaces.floor import floor_plan

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "floor"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "schematic"))
import data_hall
import network


def hall() -> DrawingDiff:
    """Revision A of the hall's layout against revision B, the hall with a mistake for each
    check: a busway, a perforated tile in a hot aisle, a battery cabinet in the MDA row, a
    zone distribution area and a cabinet moved off the tile lines."""
    rev_a, rev_b = data_hall.layout(), data_hall.mistakes()
    rev_b.name = rev_a.name
    return compare(floor_plan(rev_a), floor_plan(rev_b))


def campus_rev_b() -> Topology:
    """The campus with its three problems fixed and a switch added: ACC-B3 dual-homed at 10G,
    ACC-A2's trunk carrying the voice VLAN, and ACC-A3 in building A."""
    t = network.campus()
    t.links = [k for k in t.links if k.name != "ACC-B3-DIST-B2"]
    t.links += [NetLink("ACC-B3", d, 10, media="mmf-om4", vlans=(30, 99))
                for d in ("DIST-B1", "DIST-B2")]  # fmt: skip
    next(k for k in t.links if k.name == "ACC-A2-DIST-A2").vlans = (10, 20, 99)
    t.devices.append(Device("ACC-A3", "access", access_ports=48, vlans=(10, 20, 99)))
    t.links += [NetLink("ACC-A3", d, 10, media="mmf-om4", vlans=(10, 20, 99))
                for d in ("DIST-A1", "DIST-A2")]  # fmt: skip
    return t


def campus(moves: bool = True) -> DrawingDiff:
    """The campus diagram, revision A against B. Its layout moves every switch after the new
    one, so ``moves`` tells what only moved from what changed."""
    rev_a, rev_b = network.diagram(network.campus()), network.diagram(campus_rev_b())
    return compare(rev_a, rev_b, moves=moves)


def drawings() -> dict[str, Drawing]:
    return {
        "compare-hall.svg": hall().drawing(),
        "compare-campus-overlay.svg": campus(moves=False).drawing(),
        "compare-campus.svg": campus().drawing(),
    }


def pdfs() -> dict[str, bytes]:
    """Each comparison as a PDF on a tabloid sheet, every change a layer to switch."""
    from ictdesigntools.draw.pdf import pdf_file

    tabloid = (1224.0, 792.0)
    return {"compare-hall.pdf": pdf_file(hall().drawing(), page=tabloid),
            "compare-campus.pdf": pdf_file(campus().drawing(), page=tabloid)}  # fmt: skip


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    print(campus().summary())
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
    try:
        for name, data in pdfs().items():
            (out / name).write_bytes(data)
            print(f"Wrote {out / name}")
    except ImportError:
        print("PDF output needs ictdesigntools[pdf]")
