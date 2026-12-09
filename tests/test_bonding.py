"""TIA-607 bonding: conductor sizes, the building check and the riser drawn from it."""

import pytest

from ictdesigntools.schematic import BondingGrid, BuildingSteel, Schematic
from ictdesigntools.schematic.models import from_bonding
from ictdesigntools.schematic.telecom import Bond
from ictdesigntools.spaces.bonding import (
    Backbone,
    BondedRoom,
    Building,
    area_kcmil,
    check,
    conductor_size,
    minimum_size,
    tbb_size,
)


def tower(floors=4, sides="AB", length_m=14.0, **kw) -> Building:
    b = Building("T", **kw)
    b.rooms.append(BondedRoom("ER", 1, kind="entrance-room", busbar="PBB"))
    for f in range(2, floors + 1):
        for s in sides:
            b.rooms.append(BondedRoom(f"TR-{f}{s}", f))
    for s in sides:
        rooms = ("ER", *(f"TR-{f}{s}" for f in range(2, floors + 1)))
        b.backbones.append(Backbone(f"TBB-{s}", rooms, length_m=length_m))
    return b


def kinds(b: Building) -> list[str]:
    return [p.kind for p in check(b).problems]


def test_sizes():
    assert conductor_size("#3/0 AWG") == conductor_size("3/0") == "3/0 AWG"
    with pytest.raises(ValueError, match="No conductor size"):
        conductor_size("7 AWG")
    assert area_kcmil("1/0") > area_kcmil("1") > area_kcmil("6")
    # The table's steps, in feet as published, and its open last row.
    assert [tbb_size(m) for m in (3.9, 4.1, 12.4, 15.8, 20.0, 50.0)] == [
        "6 AWG", "4 AWG", "1 AWG", "1/0 AWG", "2/0 AWG", "3/0 AWG"]  # fmt: skip
    assert minimum_size("rbc") == "6 AWG"
    with pytest.raises(ValueError):
        minimum_size("nothing")


def test_a_sound_building_has_no_problems():
    b = tower(bbc_floors=(2, 4))
    r = check(b)
    assert r.problems == ()
    assert r.tbb_sizes == {"TBB-A": "1/0 AWG", "TBB-B": "1/0 AWG"}
    assert r.tbc_size == r.bbc_size == "1/0 AWG"
    assert r.bbc_floors == (4,)


def test_busbars():
    b = tower(floors=2, sides="A")
    b.rooms[0].busbar = "SBB"
    assert "busbar" in kinds(b)  # no PBB
    b.rooms[0].busbar = "PBB"
    b.rooms.append(BondedRoom("ER-2", 1, busbar="PBB"))
    assert any("2 PBBs" in p.message for p in check(b).problems)
    b = tower(floors=2, sides="A")
    b.rooms.append(BondedRoom("TR-X", 2, busbar=""))
    b.rooms.append(BondedRoom("TR-Y", 2))
    found = {p.concerns: p.kind for p in check(b).problems}
    assert found == {"TR-X": "busbar", "TR-Y": "tbb"}
    with pytest.raises(ValueError):
        BondedRoom("Z", 1, busbar="TMGB")


def test_conductors_smaller_than_needed():
    b = tower(floors=2, sides="A", tbc_size="6 AWG")
    b.backbones[0].size = "4 AWG"
    found = {p.concerns: p.kind for p in check(b).problems}
    assert found == {"TBB-A": "tbb", "TBC": "tbc"}
    # A TBB larger than its table size raises the TBC it needs.
    b = tower(floors=2, sides="A")
    b.backbones[0].size = "3/0 AWG"
    assert check(b).tbc_size == "3/0 AWG"
    # A TBB that does not start at the PBB.
    b = tower(floors=3, sides="A")
    b.backbones[0].rooms = b.backbones[0].rooms[1:]
    assert "tbb" in kinds(b)
    b.backbones[0].rooms = ("ER", "TR-9")
    with pytest.raises(KeyError, match="TR-9"):
        check(b)


def test_bbcs():
    assert "bbc" in kinds(tower(floors=4))  # two TBBs, no BBC
    assert "bbc" in kinds(tower(floors=4, bbc_floors=(2,)))  # not on the top floor
    assert "bbc" not in kinds(tower(floors=4, bbc_floors=(4,)))  # 1 to 4 is three floors
    assert "bbc" in kinds(tower(floors=6, bbc_floors=(6,)))  # 1 to 6 is five
    assert check(tower(floors=8)).bbc_floors == (2, 5, 8)
    assert "bbc" not in kinds(tower(floors=8, bbc_floors=(2, 5, 8)))
    small = tower(floors=4, bbc_floors=(4,), bbc_size="6 AWG")
    assert [p.concerns for p in check(small).problems] == ["BBC"]
    assert check(tower(floors=4, sides="A")).bbc_floors == ()  # one TBB needs none


def test_room_bonds():
    b = tower(floors=2, sides="A")
    room = b.room("TR-2A")
    room.panel, room.panel_bonded = True, False
    room.steel, room.steel_bonded = True, False
    room.pathways_bonded = False
    room.racks, room.racks_bonded = 3, 1
    report = check(b)
    assert [p.kind for p in report.about("TR-2A")] == ["bond", "bond", "bond", "rack"]
    assert "2 of 3 racks" in report.about("TR-2A")[-1].message


def test_riser():
    b = tower(floors=4, bbc_floors=(4,), tbc_size="2 AWG")
    room = b.room("TR-3A")
    room.panel, room.steel, room.racks, room.grid = True, True, 2, True
    room.panel_bonded = False
    d = from_bonding(b)
    els = d.elements
    bonds = [e for e in els if isinstance(e, Bond)]
    by = {c: [e for e in bonds if e.conductor == c] for c in ("TBB", "BBC", "TBC", "RBC", "")}
    assert len(by["TBB"]) == 6  # three floors up, two TBBs
    assert len(by["BBC"]) == 1 and len(by["TBC"]) == 1 and len(by["RBC"]) == 1
    assert len(by[""]) == 2  # steel and grid; the panelboard is left unbonded
    assert by["TBC"][0].size == "2 AWG"
    assert any(isinstance(e, BuildingSteel) for e in els)
    assert any(isinstance(e, BondingGrid) for e in els)
    flags = [e for e in els if e.layer_name == "checks"]
    assert any("TBC is 2 AWG" in f.text for f in flags)
    assert any("ACEG" in f.text for f in flags)
    # Each TBB's run is labeled once with the size it needs, not on every floor.
    assert sum(e.rating_text() != "" for e in by["TBB"]) == 0
    assert d.drawing().layer_tree()


def test_bonding_elements():
    d = Schematic()
    d += (steel := BuildingSteel())
    d += (grid := BondingGrid().at((20, 0)))
    d += Bond("RBC", size="#6").down().at(steel.south).length(5)
    assert steel.south[1] - steel.north[1] == 5.0 and grid.kind == "grid"
    assert Bond("TBB", size="#3/0", rated=False).rating_text() == ""
    d.legend()
    texts = [e.text for e in d.elements if getattr(e, "text", "")]
    assert "Building steel" in texts and "Rack bonding conductor (RBC)" in texts
