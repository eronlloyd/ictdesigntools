"""A building's telecommunications bonding, after ANSI/TIA-607: its rooms and their busbars,
the bonding backbones between them, and the bonds in each room, checked and sized.

TIA-607 bonds every telecommunications space to one point: the primary bonding busbar (PBB,
once the TMGB), joined to the electrical service's ground by the telecommunications bonding
conductor (TBC). Each other room has a secondary bonding busbar (SBB, once a TGB), on a
telecommunications bonding backbone (TBB) that runs from the PBB through the rooms above it.
Where a building has two or more TBBs, backbone bonding conductors (BBCs) join them on the top
floor and at least every third floor. In each room the busbar takes the bonds of what is
there: the panelboard's equipment ground (ACEG), accessible building steel, racks and
cabinets (each by a rack bonding conductor, RBC), cable trays and conduits, and the mesh or
supplementary bonding grid under a data hall.

``check`` sizes each TBB from its length, the TBC and BBCs from the largest TBB (a conductor
never gets smaller on its way to earth), and reports what is missing.

The sizes come from ``data/bonding.toml``: TIA-607's TBB table as specifications reproduce
it, flagged to be checked against the standard (#178).

>>> b = Building("HQ")
>>> b.rooms += [BondedRoom("ER-1", 1, kind="entrance-room", busbar="PBB", panel=True),
...             BondedRoom("TR-2", 2), BondedRoom("TR-3", 3)]
>>> b.backbones.append(Backbone("TBB-1", ("ER-1", "TR-2", "TR-3"), length_m=11))
>>> report = check(b)
>>> report.tbb_sizes, report.tbc_size
({'TBB-1': '1 AWG'}, '1 AWG')
>>> [p.kind for p in report.problems]
[]
"""

import itertools
import re
from dataclasses import dataclass, field

from ..units import m_to_ft

__all__ = [
    "BondedRoom", "Backbone", "Building", "Problem", "BondingReport",
    "conductor_size", "area_kcmil", "tbb_size", "minimum_size", "check",
]  # fmt: skip

BUSBAR_ROLES = ("PBB", "SBB", "")


@dataclass
class BondedRoom:
    """A telecommunications space and what its busbar bonds.

    Parameters
    ----------
    name : str
        Its name ("ER-1", "TR-2").
    floor : int
        The floor it is on, 1 for the ground floor.
    kind : str
        A kind from ``spaces.floor.SPACE_KINDS``.
    busbar : str
        ``"PBB"``, ``"SBB"`` or ``""`` for none.
    panel, steel : bool
        Whether a panelboard serving the room, or accessible building steel, is in it;
        ``panel_bonded`` and ``steel_bonded`` say whether each is bonded to the busbar.
    racks : int
        Racks and cabinets in the room, of which ``racks_bonded`` (all, if None) have an RBC.
    pathways_bonded : bool
        Whether its cable trays, runways and conduits are bonded to the busbar.
    grid : bool
        Whether a mesh bonding network or supplementary bonding grid (SBG) is under it,
        bonded to its busbar.
    """

    name: str
    floor: int
    kind: str = "telecommunications-room"
    busbar: str = "SBB"
    panel: bool = False
    panel_bonded: bool = True
    steel: bool = False
    steel_bonded: bool = True
    racks: int = 0
    racks_bonded: int | None = None
    pathways_bonded: bool = True
    grid: bool = False

    def __post_init__(self):
        if self.busbar not in BUSBAR_ROLES:
            raise ValueError(f"busbar is PBB, SBB or empty, not {self.busbar!r}.")


@dataclass
class Backbone:
    """A telecommunications bonding backbone (TBB): the rooms it joins, from the PBB's on,
    its whole length and, if chosen, its size (``"3/0 AWG"``); left empty, ``check`` sizes
    it."""

    name: str
    rooms: tuple[str, ...]
    length_m: float
    size: str = ""


@dataclass
class Building:
    """A building's bonding: its rooms, its TBBs, the TBC from the PBB to the electrical
    ``service`` (its size, if chosen, in ``tbc_size``), and the floors with a BBC between
    TBBs (``bbc_floors``, of size ``bbc_size``)."""

    name: str
    rooms: list[BondedRoom] = field(default_factory=list)
    backbones: list[Backbone] = field(default_factory=list)
    service: str = "Electrical service"
    tbc_size: str = ""
    bbc_floors: tuple[int, ...] = ()
    bbc_size: str = ""

    def room(self, name: str) -> BondedRoom:
        """The room called ``name``."""
        for r in self.rooms:
            if r.name == name:
                return r
        raise KeyError(f"No room {name!r} in {self.name}.")

    @property
    def pbb_room(self) -> BondedRoom | None:
        """The room with the PBB, if exactly one has it."""
        found = [r for r in self.rooms if r.busbar == "PBB"]
        return found[0] if len(found) == 1 else None


@dataclass(frozen=True, slots=True)
class Problem:
    """Something missing or undersized: its ``kind`` ("busbar", "tbb", "tbc", "bbc",
    "bond" or "rack"), a ``message``, and the room or conductor it ``concerns``."""

    kind: str
    message: str
    concerns: str = ""


@dataclass(frozen=True, slots=True)
class BondingReport:
    """What ``check`` finds: the size each TBB needs, the TBC's and the BBCs', the floors
    that need a BBC, and the problems."""

    tbb_sizes: dict[str, str]
    tbc_size: str
    bbc_size: str
    bbc_floors: tuple[int, ...]
    problems: tuple[Problem, ...]

    def about(self, name: str) -> list[Problem]:
        """The problems that concern a room or conductor."""
        return [p for p in self.problems if p.concerns == name]


# --- sizes ------------------------------------------------------------------------------------


def _table(name: str) -> list[dict]:
    from ..data import rows

    return rows("bonding", name)


def conductor_size(size: str) -> str:
    """A conductor size in the form the tables use: ``"#3/0 AWG"``, ``"3/0"`` and
    ``"3/0 awg"`` are all ``"3/0 AWG"``.

    >>> conductor_size("#6")
    '6 AWG'
    """
    key = re.sub(r"(?i)\s*awg\s*$", "", size.strip().lstrip("#")).strip()
    known = {row["size"].removesuffix(" AWG"): row["size"] for row in _table("conductor")}
    if key not in known:
        raise ValueError(f"No conductor size {size!r}; use one of {', '.join(known.values())}.")
    return known[key]


def area_kcmil(size: str) -> float:
    """A conductor's area in kcmil, to compare sizes.

    >>> area_kcmil("1/0 AWG") > area_kcmil("1 AWG")
    True
    """
    size = conductor_size(size)
    return next(row["area_kcmil"] for row in _table("conductor") if row["size"] == size)


def tbb_size(length_m: float) -> str:
    """The size a TBB of ``length_m`` takes, from TIA-607's table (``data/bonding.toml``).

    >>> tbb_size(3.5), tbb_size(30)
    ('6 AWG', '3/0 AWG')
    """
    length_ft = m_to_ft(length_m)
    for row in _table("tbb_size"):
        if "max_length_ft" not in row or length_ft <= row["max_length_ft"]:
            return row["size"]
    raise AssertionError("the TBB table's last row has no limit")


def minimum_size(bond: str) -> str:
    """The smallest conductor for a bond: ``"tbb"``, ``"panel"``, ``"steel"``, ``"rbc"`` or
    ``"pathway"``."""
    for row in _table("minimum"):
        if row["slug"] == bond:
            return row["size"]
    raise ValueError(f"No minimum for {bond!r}.")


def _largest(*sizes: str) -> str:
    sizes = tuple(s for s in sizes if s)
    return max(sizes, key=area_kcmil) if sizes else ""


def _bbc_floors(lowest: int, top: int, every: int) -> tuple[int, ...]:
    """The floors a BBC goes on: the top, then every ``every`` floors down, above ``lowest``."""
    return tuple(range(top, lowest, -every))[::-1]


# --- the check --------------------------------------------------------------------------------


def check(building: Building) -> BondingReport:
    """Size the building's bonding conductors and find what is missing or too small.

    Each TBB is sized by its length; the TBC and BBCs are at least as large as the largest
    TBB. Problems: a room with no busbar, or not on a TBB; no PBB, or more than one; a TBB,
    TBC or BBC smaller than it needs; BBCs missing where two or more TBBs reach the same
    floors; and a panelboard, building steel, rack or pathway in a room left unbonded.
    """
    problems: list[Problem] = []
    names = {r.name for r in building.rooms}
    pbbs = [r for r in building.rooms if r.busbar == "PBB"]
    if not pbbs:
        problems.append(Problem("busbar", f"{building.name} has no PBB.", building.name))
    elif len(pbbs) > 1:
        problems.append(Problem("busbar", f"{building.name} has {len(pbbs)} PBBs ("
                                f"{', '.join(r.name for r in pbbs)}); TIA-607 has one.",
                                building.name))  # fmt: skip
    pbb = building.pbb_room

    sizes: dict[str, str] = {}
    on_tbb: set[str] = set()
    for tbb in building.backbones:
        unknown = [n for n in tbb.rooms if n not in names]
        if unknown:
            raise KeyError(f"{tbb.name} joins rooms that are not in the building: "
                           f"{', '.join(unknown)}.")  # fmt: skip
        on_tbb.update(tbb.rooms)
        need = _largest(tbb_size(tbb.length_m), minimum_size("tbb"))
        sizes[tbb.name] = need
        if pbb and tbb.rooms[0] != pbb.name:
            problems.append(Problem("tbb", f"{tbb.name} starts at {tbb.rooms[0]}, not at the "
                                    f"PBB in {pbb.name}.", tbb.name))  # fmt: skip
        if tbb.size and area_kcmil(tbb.size) < area_kcmil(need):
            problems.append(Problem("tbb", f"{tbb.name} is {conductor_size(tbb.size)}; "
                                    f"{tbb.length_m:g} m needs {need}.", tbb.name))  # fmt: skip

    for r in building.rooms:
        if not r.busbar:
            problems.append(Problem("busbar", f"{r.name} has no busbar.", r.name))
        elif r.busbar == "SBB" and r.name not in on_tbb:
            problems.append(Problem("tbb", f"{r.name}'s SBB is on no TBB.", r.name))
        if r.panel and not r.panel_bonded:
            problems.append(Problem("bond", f"{r.name}: bond the panelboard's ACEG bus to the "
                                    f"busbar ({minimum_size('panel')} min).", r.name))  # fmt: skip
        if r.steel and not r.steel_bonded:
            problems.append(Problem("bond", f"{r.name}: bond the building steel to the busbar "
                                    f"({minimum_size('steel')} min).", r.name))  # fmt: skip
        if not r.pathways_bonded:
            problems.append(Problem("bond", f"{r.name}: bond the cable trays and conduits to "
                                    f"the busbar ({minimum_size('pathway')} min).",
                                    r.name))  # fmt: skip
        bonded = r.racks if r.racks_bonded is None else r.racks_bonded
        if bonded < r.racks:
            problems.append(Problem("rack", f"{r.name}: {r.racks - bonded} of {r.racks} racks "
                                    f"have no RBC ({minimum_size('rbc')} min).",
                                    r.name))  # fmt: skip

    largest = _largest(*sizes.values(), *(t.size and conductor_size(t.size)
                                          for t in building.backbones))  # fmt: skip
    tbc = largest or minimum_size("tbb")
    if building.tbc_size and area_kcmil(building.tbc_size) < area_kcmil(tbc):
        problems.append(Problem("tbc", f"The TBC is {conductor_size(building.tbc_size)}; it must "
                                f"be no smaller than the largest TBB, {tbc}.", "TBC"))  # fmt: skip

    floors: tuple[int, ...] = ()
    if len(building.backbones) > 1 and pbb:
        reach = [{building.room(n).floor for n in t.rooms} for t in building.backbones]
        shared = sorted(f for f in set().union(*reach) if sum(f in s for s in reach) > 1)
        shared = [f for f in shared if f > pbb.floor]
        if shared:
            every = next(row["floors"] for row in _table("rule") if row["slug"] == "bbc-floors")
            top = shared[-1]
            floors = _bbc_floors(pbb.floor, top, every)
            have = sorted(f for f in building.bbc_floors if pbb.floor < f <= top)
            stops = [pbb.floor, *have]
            if top not in have or any(b - a > every for a, b in itertools.pairwise(stops)):
                problems.append(Problem("bbc", f"{len(building.backbones)} TBBs need a BBC on "
                                        f"the top floor and at least every {every} floors: "
                                        f"floors {', '.join(map(str, floors))}.",
                                        "BBC"))  # fmt: skip
            if building.bbc_size and area_kcmil(building.bbc_size) < area_kcmil(tbc):
                problems.append(Problem("bbc", f"The BBC is {conductor_size(building.bbc_size)}"
                                        f"; it must be the size of the largest TBB, {tbc}.",
                                        "BBC"))  # fmt: skip
    return BondingReport(sizes, tbc, tbc if floors else "", floors, tuple(problems))
