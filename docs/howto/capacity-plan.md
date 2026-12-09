# Keep a building's capacity plan in one file

A building's capacity numbers (the IT load of each hall and row, rack density and weight,
power and cooling capacity, redundancy, PUE, fibers per rack, floor loading) are decided once
and then copied into every discipline's documents: the basis of design, the electrical load
letter, the mechanical heat load, the structural memo, the telecom design, the rack schedule.
The copies drift. This recipe keeps them in one TOML file, read by
[`spaces.capacity`](../reference/spaces/capacity.md), and gives each discipline its own
figures from it, checked, with the parameters each came from. The whole script is
[`examples/capacity/plan.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/capacity/plan.py),
with two revisions of an example plan beside it. The design is discussed in
[#193](https://github.com/eronlloyd/ictdesigntools/issues/193).

## Write the plan

Every number is a *parameter*. A bare value is `assumed` and owned by the field's default
discipline; a table gives its `owner`, `status` (`assumed`, `proposed` or `confirmed`) and
`source`:

```pycon
>>> from ictdesigntools.spaces.capacity import CapacityPlan, diff, register, report, view
>>> text = """
... schema = "ictdesigntools.capacity/1"
... name = "DC-1"
... revision = "A"
...
... [basis]
... utility_kw = { value = 6000, status = "confirmed", source = "Will-serve letter, 2026-10-02" }
... pue = 1.25
... power_redundancy = "2N"
... ups_module_kw = 1250
... air_delta_t_k = 11
... liquid_delta_t_k = 10
...
... [[profiles]]
... slug = "ai"
... it_kw = 132
... liquid_fraction = 0.85
... weight_kg = 1360
... fibers = 144
...
... [[floors]]
... level = 1
... area_m2 = 2000
... load_kn_m2 = 12
...
... [[spaces]]
... name = "DH-1"
... floor = 1
... area_m2 = 1200
... power_kw = 2500
... air_cooling_kw = 400
... liquid_cooling_kw = 2000
...
... [[spaces.rows]]
... name = "A"
... profile = "ai"
... racks = 8
...
... [[spaces.rows]]
... name = "B"
... profile = "ai"
... racks = 8
... phase = 2
...
... [[spaces]]
... name = "TR-1"
... kind = "telecommunications-room"
... floor = 1
... """
>>> plan = CapacityPlan.loads(text)

```

Read a file with `CapacityPlan.load(path)`. A key the plan does not know is refused, by name,
so a typo cannot silently drop a number.

## Work out the loads and check them

`report` works out the loads by row, space and building, up to a phase, and checks them:

```pycon
>>> r = report(plan)
>>> r.it_kw, r.facility_kw, r.ups_modules
(2112.0, 2640.0, 4)
>>> for p in r.problems:
...     print(p.kind, p.message)
structure A ai rack in row A of DH-1 puts 18.5 kN/m² on its footprint; the floor carries 12 kN/m².
structure A ai rack in row B of DH-1 puts 18.5 kN/m² on its footprint; the floor carries 12 kN/m².
>>> report(plan, phase=1).it_kw
1056.0

```

## Give each discipline its figures

`view` gives one discipline's figures, each with the parameter paths it came from, ready for
a table in that discipline's documents:

```pycon
>>> for line in view(r, "mechanical")[:4]:
...     print(line)
Heat to air: 316.8 kW
Heat to liquid: 1,795.2 kW
Airflow at ΔT 11 K: 23.9 m³/s
Airflow at ΔT 11 K: 50,549.8 CFM
>>> view(r, "mechanical")[2].basis[-1]
'basis.air_delta_t_k'

```

## See what is still assumed, and what changed

`register` lists the parameters by owner and status, so each discipline can see the numbers
it still has to confirm. `diff` compares two revisions, so a revision is issued with its
change log:

```pycon
>>> [path for path, p in register(plan, "structural", "assumed")]
['floors.1.load_kn_m2']
>>> b = CapacityPlan.loads(
...     text.replace(
...         "load_kn_m2 = 12",
...         "load_kn_m2 = { value = 24, status = 'confirmed', source = 'Memo S-002' }",
...     )
... )
>>> [str(c) for c in diff(plan, b)]
['floors.1.load_kn_m2: 12 → 24 (confirmed)']
>>> report(b).problems
()

```

The values here are planning values. Where a check uses a rule from a standard, the rule is
in [`data/capacity.toml`](../reference/data/capacity.md) with its source; the telecommunications
room rule still needs checking against TIA-569
([#84](https://github.com/eronlloyd/ictdesigntools/issues/84)).
