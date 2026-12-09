# Size a data hall from a compute requirement

Sizing a data hall usually starts in a spreadsheet: so many GPUs make so many racks, so many
kilowatts, so many UPS modules and so many square meters, and a CAD test fit follows to see
whether it works. Every change means doing both again. This recipe states the requirement and
the design rules once, as building blocks in code, with
[`planning`](../reference/planning/index.md), and composes them into a
[capacity plan](capacity-plan.md) that every discipline reads from. The whole script is
[`examples/planning/size_hall.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/planning/size_hall.py).
The roadmap for the planning tool is
[#197](https://github.com/eronlloyd/ictdesigntools/issues/197).

## State the requirement

A `Requirement` names a compute system from
[`superpods.toml`](../reference/data/superpods.md) and how much of it (GPUs, nodes or
scalable units), a BICSI 002 availability class, the phases it is built in, and the site's
limits. The classes come from [`planning.toml`](../reference/data/planning.md):

```pycon
>>> from ictdesigntools.planning import Hall, Power, Requirement, availability_class, compose
>>> c = availability_class("F3")
>>> c.name, c.ups_redundancy, c.cooling_redundancy, c.paths, c.fuel_hours
('Class F3: concurrently maintainable', 'N+1', 'N+1', 2, 72)
>>> c.verified
False

```

Every class is marked unverified: the rows follow a restatement of the standard's class
tables, and wait to be checked against ANSI/BICSI 002 itself
([#198](https://github.com/eronlloyd/ictdesigntools/issues/198)).

## Compose a plan

`compose` runs the modules in order: `Compute` and `Network` (ICT), `Hall` (architectural),
`Power` (electrical), `Cooling` (mechanical) and `Support` (architectural). The result is an
ordinary [`CapacityPlan`](../reference/spaces/capacity.md), so its report and checks work as
on a plan written by hand:

```pycon
>>> from ictdesigntools.spaces.capacity import register, report, view
>>> need = Requirement(
...     "DC-2 study", system="dgx-gb200", gpus=4608, availability="F3", utility_kw=20000, phases=2
... )
>>> plan = compose(need)
>>> r = report(plan)
>>> r.racks, round(r.it_kw), round(r.facility_kw), r.ups_modules, r.cdu_modules
(129, 8720, 11336, 8, 8)
>>> r.problems
()
>>> for s in plan.spaces:
...     print(f"{s.name:8} {s.kind:24} {s.area_m2.value:7,.1f} m²")
DH-1     computer-room              167.7 m²
MDA-1    mda                        297.0 m²
ELEC-A   electrical-room            597.9 m²
ELEC-B   electrical-room            597.9 m²
MECH-A   mechanical-room            276.1 m²
MECH-B   mechanical-room            276.1 m²
ER-1     entrance-room               30.0 m²
SUPPORT  other                      150.0 m²
TR-1     telecommunications-room     12.0 m²
TR-2     telecommunications-room     12.0 m²

```

The 1,152 GB200 compute trays make 64 NVL72 racks; the fabric that
[`network.rail`](../reference/network/rail.md) builds for them is 520 switches, eight to a
network rack in the MDA; class F3 gives two electrical and two mechanical rooms, one per
path. Building in two phases puts the first half of the compute racks, and the whole
fabric, in phase 1:

```pycon
>>> r1 = report(plan, phase=1)
>>> r1.racks, round(r1.it_kw)
(97, 4880)

```

Each discipline gets its figures from the same plan:

```pycon
>>> for line in view(r, "mechanical")[:6]:
...     print(line)
Heat to air: 2,192.0 kW
Heat to liquid: 6,528.0 kW
Airflow at ΔT 11 K: 165.1 m³/s
Airflow at ΔT 11 K: 349,763.9 CFM
Liquid flow (water) at ΔT 10 K: 9,398.5 L/min
CDUs of 1000 kW (N+1): 8

```

## See where each number came from

Every number a module sets is an *assumed* parameter whose source says which module set it
and from what: a row of the reference data, or a planning default that says it is one. The
requirement's own numbers are *proposed*. The plan's register is then the list each
discipline has to confirm:

```pycon
>>> [path for path, p in register(plan, "electrical", "assumed")][:4]
['basis.power_redundancy', 'basis.ups_module_kw', 'profiles.dgx-gb200.feeds', 'profiles.network.feeds']
>>> plan.basis.utility_kw.status
'proposed'
>>> plan.spaces[0].rows[0].racks.source[:44]
'Hall: rows of up to 18 (data/planning.toml d'

```

## Change a module's settings

Give a module to change its settings; the others keep their defaults. Rows of 12 in halls
of up to 40 racks, with power in blocks of 1,250 kW:

```pycon
>>> p2 = compose(need, [Hall(racks_per_row=12, racks_per_hall=40), Power(block_kw=1250)])
>>> [
...     (s.name, sum(row.racks.value for row in s.rows), s.power_kw.value)
...     for s in p2.spaces
...     if s.kind == "computer-room"
... ]
[('DH-1', 40, 5000), ('DH-2', 24, 3750)]

```

A system without rack data in `planning.toml`, such as GB300, takes its rack's load from
`Compute(it_kw=...)`.

## What's next

Sweeping these settings to find the right size
([#200](https://github.com/eronlloyd/ictdesigntools/issues/200)), a test fit generated from
the plan ([#201](https://github.com/eronlloyd/ictdesigntools/issues/201)), review drawings
([#202](https://github.com/eronlloyd/ictdesigntools/issues/202)) and graphs for analysis
([#203](https://github.com/eronlloyd/ictdesigntools/issues/203)).
