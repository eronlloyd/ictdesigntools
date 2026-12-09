"""Size a data hall from a compute requirement with the planning modules (#197, #199).

A GB200 NVL72 cluster of 4,608 GPUs, composed at availability classes F2, F3 and F4 into a
capacity plan, then reported, checked and listed by discipline, with the open assumptions
each discipline has to confirm.

    uv run python examples/planning/size_hall.py
"""

from collections import Counter

from ictdesigntools.planning import Hall, Requirement, compose
from ictdesigntools.spaces.capacity import register, report, view

for klass in ("F2", "F3", "F4"):
    need = Requirement(f"GB200 4,608 GPUs, {klass}", system="dgx-gb200", gpus=4608,
                       availability=klass, utility_kw=20000, phases=2)  # fmt: skip
    plan = compose(need, [Hall(racks_per_row=16)])
    r = report(plan)
    floor = plan.floors[0].area_m2.value
    print(
        f"{plan.name}: {r.racks} racks, {r.it_kw:,.0f} kW IT, {r.facility_kw:,.0f} kW "
        f"facility, {r.ups_modules} UPS modules, {r.cdu_modules} CDUs, {floor:,.0f} m²"
    )
    for p in r.problems:
        print(f"  {p.severity}: {p.message}")

print()
print("F3, electrical:")
for line in view(r := report(compose(Requirement("F3", gpus=4608, utility_kw=20000))),
                 "electrical"):  # fmt: skip
    print(" ", line)
print()
print("Open assumptions by owner:", dict(Counter(p.owner for _, p in register(r.plan))))
