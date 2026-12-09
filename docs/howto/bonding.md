# Design a building's telecom bonding

Bonding gets less attention than cabling, but it is what keeps a fault or a surge from
finding its way through the equipment. ANSI/TIA-607 bonds every telecommunications space to one point,
which is bonded to the electrical service's ground. This recipe models a four-story building's
bonding with [`spaces.bonding`](../reference/spaces/bonding.md), lets `check` size the
conductors and find what is missing, and draws the result as a riser with
[`schematic.models.from_bonding`](../reference/schematic/models.md). The whole script is
[`examples/schematic/bonding.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/bonding.py).

![A four-story bonding riser: the entrance room's PBB bonded to the main switchboard by a 3/0 AWG TBC, two TBBs rising through the telecommunications rooms on floors 2 to 4, each room's SBB bonding its panelboard, building steel and racks, a BBC on the top floor, and three problems numbered in red](images/bonding-riser.svg)

## The parts of TIA-607

| Part | What it is |
|---|---|
| PBB | The primary bonding busbar (once the TMGB): the one point the whole system bonds to, usually in the entrance room. |
| TBC | The telecommunications bonding conductor (once the BCT): from the PBB to the electrical service's grounding electrode system. |
| SBB | A secondary bonding busbar (once a TGB): one in each other telecommunications room. |
| TBB | A telecommunications bonding backbone: from the PBB up through the SBBs, sized by its length. |
| BBC | A backbone bonding conductor (once the GE): joins two or more TBBs on the top floor and at least every third floor. |
| RBC | A rack bonding conductor: each rack or cabinet to its room's busbar. |
| SBG | A mesh bonding network or supplementary bonding grid under a data hall. |

Besides its racks, each room's busbar bonds the panelboard's equipment ground bus (ACEG), accessible building steel, and the
cable trays and conduits that enter the room.

## Model the rooms and backbones

A `Building` holds `BondedRoom`s, each with its floor, its busbar and what is in it, and
`Backbone`s, each with the rooms it joins from the PBB up and its whole length:

```pycon
>>> from ictdesigntools.spaces.bonding import Backbone, BondedRoom, Building, check
>>> b = Building("Building 1", service="Main switchboard MSB", bbc_floors=(4,))
>>> b.rooms.append(
...     BondedRoom(
...         "ER-1", 1, kind="entrance-room", busbar="PBB", panel=True, steel=True, racks=6, grid=True
...     )
... )
>>> for floor in (2, 3, 4):
...     for side in "AB":
...         b.rooms.append(BondedRoom(f"TR-{floor}{side}", floor, steel=True, racks=2))
>>> b.backbones += [
...     Backbone("TBB-A", ("ER-1", "TR-2A", "TR-3A", "TR-4A"), length_m=14),
...     Backbone("TBB-B", ("ER-1", "TR-2B", "TR-3B", "TR-4B"), length_m=16),
... ]
```

## Size and check it

`check` sizes each TBB from its length with TIA-607's table, and the TBC and BBC to match the
largest TBB, because a bonding conductor never gets smaller on its way to earth:

```pycon
>>> report = check(b)
>>> report.tbb_sizes
{'TBB-A': '1/0 AWG', 'TBB-B': '2/0 AWG'}
>>> report.tbc_size, report.bbc_size, report.bbc_floors
('2/0 AWG', '2/0 AWG', (4,))
>>> report.problems
()
```

Give a size and `check` compares it with what is needed. A room without a busbar, a second
PBB, an SBB on no backbone, missing BBCs, and a panelboard, building steel, rack or pathway
left unbonded are all reported too:

```pycon
>>> b.backbones[1].size = "2 AWG"
>>> b.room("TR-3A").panel, b.room("TR-3A").panel_bonded = True, False
>>> for p in check(b).problems:
...     print(p.kind, p.message)
tbb TBB-B is 2 AWG; 16 m needs 2/0 AWG.
bond TR-3A: bond the panelboard's ACEG bus to the busbar (6 AWG min).
```

## Draw the riser

`from_bonding` draws each floor's rooms with the busbar along the bottom and what it bonds
above it, each TBB rising from the PBB with the size it needs, the BBCs between the busbars
and the TBC down to the service. What `check` found is numbered in red at what it concerns
and listed below:

```pycon
>>> from ictdesigntools.schematic.models import from_bonding
>>> d = from_bonding(b)
>>> d.legend().kind
'frame'
>>> d.save("bonding-riser.svg")  # doctest: +SKIP
```

The sizes come from [`data/bonding.toml`](https://github.com/eronlloyd/ictdesigntools/blob/main/src/ictdesigntools/data/bonding.toml).
TIA-607 is a paid standard, so the TBB table and the minimum sizes are as published
specifications reproduce them, and each row is flagged to be checked against the standard
([#178](https://github.com/eronlloyd/ictdesigntools/issues/178)).
[Schematics](../topics/schematics.md#identifiers-and-bonding) covers the bonding symbols.
