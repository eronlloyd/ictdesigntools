"""The data hall of data_hall.py in height, with ictdesigntools.spaces.hall: overhead
pathways in tiers (fibre under copper) over each row and a busway over the hot aisle; lights
and sprinkler heads as overhead keepouts; cold aisle containment; ICT pathway coordination
zones, those over the entrance room and the MDA taken from the spaces themselves; and the
height checks. A copy of the hall has a mistake for each height check.

    python examples/floor/hall_views.py [output folder]

writes hall-plan.svg (the plan with its zones and section lines), row-b-front.svg,
row-b-rear.svg, section-a.svg, section-b.svg, hall-checks.svg (the plan with the mistakes),
section-checks.svg, hall-checks.txt and, with ictdesigntools[pdf], hall-views.pdf at 1:50.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.spaces.floor import Keepout, Layout, Pathway, floor_plan, rect
from ictdesigntools.spaces.hall import (
    Containment,
    CoordinationZone,
    ElevationMark,
    Heights,
    SectionLine,
    row_elevation,
    section,
    tiers,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_hall  # noqa: E402  (the hall, its rows and its pathways)

ROWS = [("A", 2530), ("B", 4800), ("C", 7330), ("D", 9600)]
A = SectionLine("A", (9900, 0), (9900, 13200), sheet="A-301")  # north to south, looking east
B = SectionLine("B", (0, 7865), (19200, 7865), sheet="A-302")  # along row C, looking north
ELEVATIONS = [ElevationMark("1", "row-b", "front", "A-401"), ElevationMark("2", "row-b", "rear",
                                                                           "A-401")]  # fmt: skip


def hall() -> Layout:
    lay = data_hall.layout()
    lay.name = "Data hall 1 · coordination"
    # each row's ladder becomes two tiers: fibre at 2700 and copper at 2900, 100 mm deep
    lay.pathways = [w for w in lay.pathways if not w.name.endswith("ladder")]
    for n, y in ROWS:
        pts = ((4500, y + 535), (17400, y + 535))
        lay.pathways += tiers(f"Row {n}", pts, ("fibre", 2700, 300, 100),
                              ("copper", 2900, 450, 100))  # fmt: skip
    lay.pathways.append(Pathway("Busway B/C", ((5400, 6600), (17400, 6600)), 200, 2400,
                                service="power", depth_mm=150))  # fmt: skip
    fl = lay.floor
    for x in range(6000, 17400, 2400):  # lights over the aisles, sprinklers on a 3 m grid
        for y in (4200, 6600, 9000):
            fl.keepouts.append(Keepout(f"Light {x // 100}-{y // 100}", rect(x, y - 150, 1200, 300),
                                       "lighting", 3300, 3400))  # fmt: skip
    for x in range(6300, 17400, 3000):
        for y in (1500, 4500, 7500, 10500, 12300):
            head = rect(x - 50, y - 50, 100, 100)
            fl.keepouts.append(Keepout(f"Sprinkler {x // 100}-{y // 100}", head, "sprinkler",
                                       3500, 3600))  # fmt: skip
    lay.containment = [Containment("row-a", "row-b", "cold"), Containment("row-c", "row-d", "cold")]
    er, mda, _ = lay.spaces
    lay.zones = [
        CoordinationZone.over(er, 2650, 3050),
        CoordinationZone.over(mda, 2650, 3050),
        CoordinationZone("Spine ICT zone", "ict-pathway", 2650, 3050,
                         rect(4100, 1200, 800, 9400)),  # fmt: skip
        *(CoordinationZone(f"Row {n} ICT zone", "ict-pathway", 2650, 3050,
                           rect(4900, y + 135, 12800, 800)) for n, y in ROWS),
    ]  # fmt: skip
    lay.heights = Heights(between_tiers_mm=100)
    return lay


def mistakes() -> Layout:
    """The hall with a light dropped into Row B's tiers, a busway over Row C inside its ICT
    zone, Row D's copper tier too close to its fibre, containment lower than the racks, and
    the MDA moved so its tray no longer lies in the zone that follows it."""
    lay = hall()
    lay.name = "Data hall 1 · height checks"
    lay.floor.keepouts.append(Keepout("Light over row B", rect(9000, 5185, 1200, 300),
                                      "lighting", 2850, 2950))  # fmt: skip
    lay.pathways.append(Pathway("Busway C", ((5400, 7865), (17400, 7865)), 200, 2750,
                                service="power", depth_mm=150))  # fmt: skip
    lay.pathways = [
        Pathway(w.name, w.points, w.width_mm, 2850, w.kind, w.service, w.depth_mm)
        if w.name == "Row D · tier 2 copper" else w
        for w in lay.pathways
    ]  # fmt: skip
    lay.containment[1] = Containment("row-c", "row-d", "cold", height_mm=1900)
    mda = lay.spaces[1]
    mda.outline = rect(0, 4200, 4800, 7200)  # the zone over it follows
    return lay


def drawings() -> dict[str, Drawing]:
    lay = hall()
    bad = mistakes()
    return {
        "hall-plan.svg": floor_plan(
            lay, clearances=False, sections=[A, B], elevations=ELEVATIONS, labels="identifier"
        ),
        "row-b-front.svg": row_elevation(lay, "row-b", "front"),
        "row-b-rear.svg": row_elevation(lay, "row-b", "rear"),
        "section-a.svg": section(lay, A),
        "section-b.svg": section(lay, B),
        "hall-checks.svg": floor_plan(bad, clearances=False, sections=[A]),
        "section-checks.svg": section(bad, A, title="Section A–A · height checks"),
    }


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    text = []
    for lay in (hall(), mistakes()):
        text.append(f"# {lay.name}")
        text += [f"{'warning' if p.warning else 'problem'} ({p.kind}): {p.message}"
                 for p in lay.check() if p.kind in ("height", "zone", "separation")]  # fmt: skip
        text.append("")
    (out / "hall-checks.txt").write_text("\n".join(text))
    print("\n".join(text))
    found = drawings()
    for name, d in found.items():
        (out / name).write_bytes(svg_file(d))
    try:
        from ictdesigntools.draw.pdf import pdf_pages
    except ImportError:
        return
    pages = [data_hall._scaled(d, 50) for d in found.values()]
    (out / "hall-views.pdf").write_bytes(pdf_pages(pages, title="Data hall 1 · coordination"))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "hall-views"))
