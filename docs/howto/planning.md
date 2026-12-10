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

## Sweep the settings

[`planning.sweep`](../reference/planning/sweep.md) composes the requirement over every
combination of a few settings and scores each option. A setting is a field of the
requirement, or a module's setting written as `Module.setting`. Every score is a number to
make smaller: the floor's area, UPS modules, power provided but not used (stranded), and
more in `OBJECTIVES`:

```pycon
>>> from ictdesigntools.planning import pareto, rank, search, sweep
>>> options = sweep(need, {"availability": ["F2", "F3", "F4"], "Power.block_kw": [1250, 2500]})
>>> for o in options:
...     s = o.scores
...     print(
...         f"{o.label():38} {s['floor_m2']:6,.0f} m² {s['ups_modules']:3.0f} UPS "
...         f"{s['stranded_power_kw']:6,.0f} kW stranded"
...     )
availability=F2, Power.block_kw=1250    2,779 m²   8 UPS  1,080 kW stranded
availability=F2, Power.block_kw=2500    2,779 m²   8 UPS  2,330 kW stranded
availability=F3, Power.block_kw=1250    2,779 m²   8 UPS  1,080 kW stranded
availability=F3, Power.block_kw=2500    2,779 m²   8 UPS  2,330 kW stranded
availability=F4, Power.block_kw=1250    4,441 m²  14 UPS  1,080 kW stranded
availability=F4, Power.block_kw=2500    4,441 m²  14 UPS  2,330 kW stranded

```

F2 and F3 come out the same size here because both are N+1. The planning modules don't yet
price the second distribution path that F3 adds, beyond splitting the rooms in two. The
options that no other option beats on both area and stranded power are the Pareto front.
`rank` orders the feasible options by weighted scores, each scaled from the best option to
the worst:

```pycon
>>> [o.label() for o in pareto(options, ["floor_m2", "stranded_power_kw"])]
['availability=F3, Power.block_kw=1250']
>>> [o.label() for o in rank(options, {"floor_m2": 2, "stranded_power_kw": 1})][:2]
['availability=F3, Power.block_kw=1250', 'availability=F2, Power.block_kw=1250']

```

An option with an error, such as a facility load over the utility or spaces larger than the
floor, is infeasible, and its problems say why. `table` and `csv` lay the options out to
compare in a spreadsheet or a pandas DataFrame.

## Find the edge of what fits

`search` finds the smallest value of one setting that is feasible, or with `largest` the
largest, by bisection. How many GB200 scalable units fit a site with 10 MW from the utility
and 3,000 m² of floor?

```pycon
>>> site = Requirement(
...     "Site A", system="dgx-gb200", sus=1, availability="F3", utility_kw=10000, floor_area_m2=3000
... )
>>> best = search(site, "sus", range(1, 17), largest=True)
>>> best.settings, best.report.racks, round(best.report.it_kw)
({'sus': 7}, 114, 7648)

```

## Test fit the plan

Numbers that fit on paper can still fail to fit in the room.
[`planning.fit`](../reference/planning/fit.md) lays the plan out on a floor, as a
[`spaces.floor`](../reference/spaces/floor.md) layout, and checks it with the same checks as a
layout drawn by hand:

- Rooms with rows (the computer rooms and the MDA) get hot and cold aisle pairs, each row's
  front on a tile edge.
- The entrance, telecommunications and support rooms sit in a column beside them.
- Path A's electrical and mechanical rooms go to the north and path B's to the south, so the
  two paths are kept apart.

```pycon
>>> from ictdesigntools.planning import fit_layout
>>> fit = fit_layout(plan)
>>> len(fit.layout.racks), round(fit.floor_m2), fit.passes
(129, 2291, True)
>>> p = fit.layout.racks[0]
>>> p.facility_id, p.facing, p.group.name, p.tags
('DH-1.A01', 'south', 'DH-1 row A', ('phase-1',))
>>> for p in fit.problems[-2:]:
...     print(p.severity, p.kind, p.message)
warning drift ER-1 takes 32 m² laid out, more than the 30 m² the plan gives it.
warning drift TR-1 takes 22 m² laid out, more than the 12 m² the plan gives it.

```

![The GB200 plan's test fit: the computer room and MDA in rows of hot and cold aisles,
path A's electrical and mechanical rooms to the north, path B's to the south, and the
entrance, telecommunications and support rooms beside the halls](images/planning-test-fit.svg)

`drift` compares the layout with the plan:

- Racks placed in each row against the racks planned.
- Each room's laid-out area against the plan's area for it. A larger room is a warning: the
  plan's assumption needs updating.
- The fitted floor against the plan's floor. This is an error where the floor's area is the
  site's limit, and a warning where it is only assumed.

A row shorter than the row across its aisle leaves room for racks to come. That makes it a
warning here, not an error. Pass `fit=True` to `sweep`, `evaluate` or `search` to test fit
every option. The layout's problems then count toward each option's feasibility, and
`fit_floor_m2` scores the floor the option needs:

```pycon
>>> best = search(site, "sus", range(1, 17), largest=True, fit=True)
>>> best.settings, round(best.fit.floor_m2)
({'sus': 7}, 2078)

```

## Draw the review set

[`planning.review`](../reference/planning/review.md) draws everything a design team reviews
from one plan and its test fit: the floor plan (with section and elevation marks), a section
through the hall, a row elevation, the power single line, the cooling and network schematics,
and the capacity stack. `review_set` returns them by file name, and `review_pdf` puts them on
the pages of one PDF:

```pycon
>>> from ictdesigntools.planning import review_set
>>> sorted(review_set(plan, fit))
['capacity-stack.svg', 'cooling.svg', 'elevation.svg', 'network.svg', 'plan.svg', 'power-single-line.svg', 'section.svg']

```

The single line reads its paths, UPS modules and redundancy from the plan, so a change of
class redraws it:

![The GB200 plan's power single line: utility, transformer and switchgear, then for each of
paths A and B a transfer switch with its generator, the UPS modules and a distribution board
feeding the hall and the MDA](images/planning-single-line.svg)

## Check the plan as graphs

Drawings show whether an option fits; [`planning.graphs`](../reference/planning/graphs.md)
shows whether it works. `power_graph` turns the plan into utility, transformer, switchgear,
each path's transfer switch and generator, its UPS modules and distribution board, and the
spaces they feed. `single_points_of_failure` finds the nodes whose loss alone cuts a space
off, and `n_minus_1` fails each node in turn and checks the UPS capacity still connected
against the load:

```pycon
>>> from ictdesigntools.planning import n_minus_1, power_graph, single_points_of_failure
>>> g = power_graph(plan)
>>> single_points_of_failure(g, ["utility", "gen:A", "gen:B"], ["space:DH-1"])
[]
>>> for f in n_minus_1(plan):
...     for p in f.problems:
...         print(p.message)
ats:A out: 5,000 kW of UPS left for 8,720 kW of IT load.
dist:A out: 5,000 kW of UPS left for 8,720 kW of IT load.
ats:B out: 5,000 kW of UPS left for 8,720 kW of IT load.
dist:B out: 5,000 kW of UPS left for 8,720 kW of IT load.

```

Every space has two paths, but the report counts one N+1 set of UPS modules for the whole
load, and the graph splits that set over the paths, so a whole path out leaves too little UPS.
The F3 row reads "two distribution paths, each N+1": if that means each path carries the
load alone, the plan needs an N+1 set on each path, or 2N as F4 has. Which reading holds waits
on the standard itself ([#198](https://github.com/eronlloyd/ictdesigntools/issues/198)), and
the graph is how the question shows up.

`cooling_graph`, `network_graph` and `space_graph` (the rooms, rows and racks of the test fit,
with the rooms that share a wall) work the same way. Every graph exports as JSON
(`to_json`), to NetworkX (`to_networkx`) or as cells for Topologic (`topologic_cells`, and
`to_topologic` where TopologicPy is installed; it is not a dependency).

## Run a study from a case file

A study is easier to review, repeat and hand on as a file than as code.
[`planning.case`](../reference/planning/case.md) reads a TOML case file: the requirement,
the modules' settings, the ranges to sweep and how to choose. The example case,
[`dc2.case.toml`](../blog/files/dc2.case.toml) (also `examples/planning/dc2.case.toml` in the
repository), sweeps the GB200 study over two classes, two power blocks
and three row lengths, test fitting every option:

```toml
[requirement]
name = "DC-2 study"
system = "dgx-gb200"
gpus = 4608
availability = "F3"
utility_kw = 20000
phases = 2

[modules.Hall]
racks_per_row = 16

[sweep]
availability = ["F3", "F4"]
"Power.block_kw" = [1250, 2500]
"Hall.racks_per_row" = [12, 16, 18]

[study]
objectives = ["fit_floor_m2", "ups_modules", "stranded_power_kw"]
weights = { fit_floor_m2 = 2, ups_modules = 1, stranded_power_kw = 1 }
fit = true
```

`run` sweeps it, keeps the Pareto front on the objectives, ranks the front by the weights and
checks the chosen option for N−1:

```pycon
>>> from ictdesigntools.planning import case
>>> study = case.run(case.load("dc2.case.toml"))
>>> len(study.options), [o.label() for o in study.front]
(12, ['availability=F3, Power.block_kw=1250, Hall.racks_per_row=16'])
>>> len(study.failures)
4

```

`case.write(study, folder)` writes what the team reviews: the option table (`options.csv`),
the chosen plan as a capacity plan file (`plan.toml`, which `CapacityPlan.load` reads back),
`summary.md`, the review set's drawings, `review.pdf` with `pdf=True`, and the power graph
(`power-graph.json`). The [command line](command-line.md) does it all in one step:

```sh
ictutils plan dc2.case.toml -o build/dc2 --pdf
```

It prints the option table, reports each N−1 failure on standard error, and exits 1 when no
option is feasible, so a case can run in CI each time its file changes.

## What's next

The availability classes wait to be checked against ANSI/BICSI 002 itself
([#198](https://github.com/eronlloyd/ictdesigntools/issues/198)), and with them the
redundancy each path carries.
