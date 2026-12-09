# Plan a building's backbone riser

The backbone joins the main cross-connect, in the entrance or equipment room, to the
horizontal cross-connect in each telecommunications room, up risers of sleeves or conduits
between floors. This recipe models a four-story building's backbone with
[`spaces.backbone`](../reference/spaces/backbone.md). `check` tests each cable's length, the
fill of each riser and whether each room has diverse paths. The result is drawn as a riser
with [`schematic.models.from_backbone`](../reference/schematic/models.md). The whole script is
[`examples/schematic/backbone.py`](https://github.com/eronlloyd/ictdesigntools/blob/main/examples/schematic/backbone.py).
Its companion is the [bonding riser](bonding.md): the same building, bonded.

![A four-story backbone riser: the main cross-connect in the entrance room and a horizontal cross-connect on each floor above, singlemode backbones A and B up separate sleeves, Category 3 voice backbones up a third, a schedule of the cables and each sleeve's fill, and three problems numbered in red](images/backbone-riser.svg)

## Model the spaces, risers and cables

A `BuildingBackbone` holds the `BackboneSpace`s floor by floor, the `RiserPathway`s (a
conduit type and metric size from [`pathways.conduit`](../reference/pathways/conduit.md)), and the
`BackboneCable`s. Each cable has its media as a NetBox cable type, its strand or pair count,
its length, the pathways it runs in, its outside diameter for the fill, and the redundant path
it is on:

```pycon
>>> from ictdesigntools.spaces.backbone import (
...     BackboneCable,
...     BackboneSpace,
...     BuildingBackbone,
...     RiserPathway,
...     check,
... )
>>> b = BuildingBackbone("Building 1", diverse=True)
>>> b.spaces += [BackboneSpace("ER-1", 1, kind="entrance-room"), BackboneSpace("TR-2", 2)]
>>> b.pathways += [RiserPathway("SLV-A", "emt", 103), RiserPathway("SLV-B", "emt", 103)]
>>> b.cables += [
...     BackboneCable("BB-2A", "ER-1", "TR-2", "smf-os2", 24, 19.5, ("SLV-A",), 10.5, path="A"),
...     BackboneCable("BB-2B", "ER-1", "TR-2", "smf-os2", 24, 31.5, ("SLV-B",), 10.5, path="B"),
... ]
>>> check(b).problems
()
```

## What the check finds

- **Length:** a cable longer than ANSI/TIA-568 lets a backbone of its media run. That is 3000 m
  of singlemode, 2000 m of multimode, 800 m of copper for voice and 90 m of copper for data. An
  application may need less, so check high-speed multimode links with the optical models too.
- **Fill:** a riser filled past the NEC Chapter 9 limit (40% for three cables or more),
  worked out by `pathways.conduit`.
- **Connection:** a space with no backbone, or a building with no main cross-connect.
- **Diversity:** with `diverse=True`, as TIA-942 and BICSI 002 ask from Class 3 up, each room
  needs cables on two paths that share no pathway:

```pycon
>>> b.cables[1].pathways = ("SLV-A",)
>>> [p.message for p in check(b).problems]
["TR-2's paths share SLV-A."]
```

## Draw the riser

`from_backbone` draws each floor's spaces with their cross-connects, and each riser as a shaft
beside them, with a lane for each of its cables. Each cable is drawn in its media's color,
from the main cross-connect up its riser to the room it serves. Below the riser go a schedule
of the cables and each riser's fill. Problems are numbered in red where they are, as in the
bonding riser:

```pycon
>>> from ictdesigntools.schematic.models import from_backbone
>>> d = from_backbone(b)
>>> d.save("backbone-riser.svg")  # doctest: +SKIP
```

The distances come from [`data/backbone.toml`](https://github.com/eronlloyd/ictdesigntools/blob/main/src/ictdesigntools/data/backbone.toml),
which takes TIA-568's figures as published summaries give them. Each row is flagged to be
checked against the standard ([#179](https://github.com/eronlloyd/ictdesigntools/issues/179)).
