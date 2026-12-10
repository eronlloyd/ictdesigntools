"""Size a data hall from a compute requirement with the planning modules (#197).

A GB200 NVL72 cluster of 4,608 GPUs, composed at availability classes F2, F3 and F4 into a
capacity plan, then reported, checked and listed by discipline, with the open assumptions
each discipline has to confirm (#199); swept over class and power block, and searched for
the most scalable units a site holds (#200); and test fit on a floor, checked and drawn
(#201); drawn as a review set (#202) and checked for N-1 on its power graph (#203).

    uv run python examples/planning/size_hall.py [output folder]

prints the study and writes the test fit and single line as SVG.
"""

import sys
from collections import Counter
from pathlib import Path

from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.planning import (
    Hall,
    Requirement,
    compose,
    fit_layout,
    pareto,
    search,
    sweep,
)
from ictdesigntools.planning.graphs import n_minus_1
from ictdesigntools.planning.review import power_single_line
from ictdesigntools.planning.sweep import csv
from ictdesigntools.spaces.capacity import register, report, view
from ictdesigntools.spaces.floor import floor_plan

GB200 = Requirement("GB200 4,608 GPUs, F3", system="dgx-gb200", gpus=4608, availability="F3",
                    utility_kw=20000, phases=2)  # fmt: skip


def drawings() -> dict[str, Drawing]:
    """The GB200 plan's test fit and its power single line, drawn."""
    plan = compose(GB200)
    fit = fit_layout(plan)
    title = f"{GB200.name}: test fit, {fit.floor_m2:,.0f} m²"
    return {"planning-test-fit.svg": floor_plan(fit.layout, title=title),
            "planning-single-line.svg": power_single_line(plan).drawing()}  # fmt: skip


def main(out: Path) -> None:
    for klass in ("F2", "F3", "F4"):
        need = Requirement(f"GB200 4,608 GPUs, {klass}", system="dgx-gb200", gpus=4608,
                           availability=klass, utility_kw=20000, phases=2)  # fmt: skip
        plan = compose(need, [Hall(racks_per_row=16)])
        r = report(plan)
        floor = plan.floors[0].area_m2.value
        print(f"{plan.name}: {r.racks} racks, {r.it_kw:,.0f} kW IT, {r.facility_kw:,.0f} kW "
              f"facility, {r.ups_modules} UPS modules, {r.cdu_modules} CDUs, "
              f"{floor:,.0f} m²")  # fmt: skip
        for p in r.problems:
            print(f"  {p.severity}: {p.message}")

    print()
    print("F3, electrical:")
    r = report(compose(GB200))
    for line in view(r, "electrical"):
        print(" ", line)
    print()
    print("Open assumptions by owner:", dict(Counter(p.owner for _, p in register(r.plan))))

    print()
    print("Sweep: class and power block, Pareto front on floor area and stranded power")
    need = Requirement("DC-2", gpus=4608, utility_kw=20000, phases=2)
    options = sweep(need, {"availability": ["F2", "F3", "F4"], "Power.block_kw": [1250, 2500]})
    print(csv(options, ["floor_m2", "ups_modules", "stranded_power_kw"]))
    print("Front:", [o.label() for o in pareto(options, ["floor_m2", "stranded_power_kw"])])
    site = Requirement("Site A", sus=1, utility_kw=10000, floor_area_m2=3000)
    best = search(site, "sus", range(1, 17), largest=True, fit=True)
    print(f"Most GB200 SUs on 10 MW and 3,000 m², test fit: {best.settings['sus']} "
          f"({best.report.racks} racks, {best.fit.floor_m2:,.0f} m² fitted)")  # fmt: skip

    print()
    fit = fit_layout(compose(GB200))
    print(f"Test fit of {GB200.name}: {len(fit.layout.racks)} racks on {fit.floor_m2:,.0f} m², "
          f"{'passes' if fit.passes else 'fails'}")  # fmt: skip
    for p in fit.problems:
        print(f"  {p.severity}: {p.message}")
    print()
    print("N-1 on the power graph, the failures the plan can't carry:")
    for f in n_minus_1(compose(GB200)):
        for p in f.problems:
            print(f"  {p.message}")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print("wrote", out / name)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
