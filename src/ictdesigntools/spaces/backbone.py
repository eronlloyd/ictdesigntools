"""A building's backbone cabling: its telecommunications spaces floor by floor, the backbone
cables between them and the pathways they run in, checked.

The backbone joins the main cross-connect (in the entrance or equipment room) to each
telecommunications room's horizontal cross-connect, through risers: sleeves or conduits
between floors. ``check`` finds:

* a cable longer than ANSI/TIA-568 lets a backbone of its media run (``data/backbone.toml``);
* a pathway filled past the NEC Chapter 9 limit, by ``pathways.conduit``;
* a space with no backbone, or one reached by a single path where the building asks for
  diverse ones (``diverse=True``, as TIA-942 and BICSI 002 ask from Class 3): its cables'
  paths (``path="A"``, ``"B"``) must differ and share no pathway.

>>> b = BuildingBackbone("HQ")
>>> b.spaces += [BackboneSpace("ER-1", 1, kind="entrance-room"), BackboneSpace("TR-2", 2)]
>>> b.pathways.append(RiserPathway("SLV-1", "emt", 103))
>>> b.cables.append(BackboneCable("BB-2", "ER-1", "TR-2", "smf-os2", 24, length_m=40,
...                               pathways=("SLV-1",), od_mm=12.0))
>>> report = check(b)
>>> report.problems, round(report.fills["SLV-1"].fill_pct, 1)
((), 1.2)
"""

import itertools
from dataclasses import dataclass, field

from ..cabling.cables import CableLine
from ..pathways import conduit

__all__ = ["BackboneSpace", "RiserPathway", "BackboneCable", "BuildingBackbone", "Problem",
           "BackboneReport", "media_family", "max_length_m", "check"]  # fmt: skip


@dataclass
class BackboneSpace:
    """A telecommunications space: its name, floor (1 for the ground floor) and kind, from
    ``spaces.floor.SPACE_KINDS``. The space with the main cross-connect is ``main=True``, or
    else the first of kind entrance room, equipment room or MDA."""

    name: str
    floor: int
    kind: str = "telecommunications-room"
    main: bool = False


@dataclass
class RiserPathway:
    """A pathway backbones run in: a conduit or sleeve of a ``conduit`` type
    (``pathways.conduit.CONDUIT_TYPES``) and metric ``size``, from ``floors[0]`` to
    ``floors[1]`` if given."""

    name: str
    conduit: str = "emt"
    size: int = 103
    floors: tuple[int, int] | None = None


@dataclass
class BackboneCable:
    """A backbone cable from space ``a`` to space ``b``: its ``media`` as a NetBox cable type
    (``"smf-os2"``, ``"mmf-om4"``, ``"cat6a"``, ``"cat3"``), its strand or pair ``count``, its
    ``length_m``, the ``pathways`` it runs in, its outside diameter (``od_mm``, to fill them),
    whether it carries only voice (``voice``), and the redundant ``path`` it is on (``"A"``,
    ``"B"``)."""

    name: str
    a: str
    b: str
    media: str
    count: int
    length_m: float
    pathways: tuple[str, ...] = ()
    od_mm: float | None = None
    voice: bool = False
    path: str = ""

    @property
    def family(self) -> str:
        return media_family(self.media, voice=self.voice)


@dataclass
class BuildingBackbone:
    """A building's backbone: its spaces, pathways and cables. ``diverse=True`` asks for
    every space other than the main one to be reached on two paths, in separate pathways."""

    name: str
    spaces: list[BackboneSpace] = field(default_factory=list)
    pathways: list[RiserPathway] = field(default_factory=list)
    cables: list[BackboneCable] = field(default_factory=list)
    diverse: bool = False

    def space(self, name: str) -> BackboneSpace:
        """The space called ``name``."""
        for s in self.spaces:
            if s.name == name:
                return s
        raise KeyError(f"No space {name!r} in {self.name}.")

    @property
    def main_space(self) -> BackboneSpace | None:
        """The space with the main cross-connect."""
        marked = [s for s in self.spaces if s.main]
        if marked:
            return marked[0]
        main_kinds = ("entrance-room", "equipment-room", "mda")
        return next((s for s in self.spaces if s.kind in main_kinds), None)


@dataclass(frozen=True, slots=True)
class Problem:
    """Something wrong: its ``kind`` ("length", "fill", "pathway", "connect" or
    "diversity"), a ``message``, and the cable, pathway or space it ``concerns``."""

    kind: str
    message: str
    concerns: str = ""


@dataclass(frozen=True, slots=True)
class BackboneReport:
    """What ``check`` finds: each pathway's fill, and the problems."""

    fills: dict[str, conduit.ConduitFillResult]
    problems: tuple[Problem, ...]

    def about(self, name: str) -> list[Problem]:
        """The problems that concern a cable, pathway or space."""
        return [p for p in self.problems if p.concerns == name]


def media_family(media: str, *, voice: bool = False) -> str:
    """The family a NetBox cable type's backbone limit is set by: ``"smf"``, ``"mmf"``,
    ``"copper"``, ``"copper-voice"`` or ``""`` (none, for coax and others).

    >>> media_family("mmf-om4"), media_family("cat3", voice=True)
    ('mmf', 'copper-voice')
    """
    if media.startswith("smf"):
        return "smf"
    if media.startswith("mmf"):
        return "mmf"
    if media.startswith("cat"):
        return "copper-voice" if voice else "copper"
    return ""


def max_length_m(family: str) -> float | None:
    """The longest backbone of a media family, or None if there is no limit for it."""
    from ..data import rows

    return next((row["max_length_m"] for row in rows("backbone", "limit")
                 if row["family"] == family), None)  # fmt: skip


def check(building: BuildingBackbone) -> BackboneReport:
    """Check each cable's length, each pathway's fill, and that every space is connected,
    on diverse paths where the building asks for them."""
    problems: list[Problem] = []
    names = {s.name for s in building.spaces}
    pathways = {p.name: p for p in building.pathways}
    for c in building.cables:
        missing = [n for n in (c.a, c.b) if n not in names]
        if missing:
            raise KeyError(f"{c.name} ends at spaces not in the building: {', '.join(missing)}.")
        limit = max_length_m(c.family)
        if limit is not None and c.length_m > limit:
            problems.append(Problem("length", f"{c.name} is {c.length_m:g} m; a {c.family} "
                                    f"backbone runs at most {limit:g} m.", c.name))  # fmt: skip
        unknown = [p for p in c.pathways if p not in pathways]
        if unknown:
            problems.append(Problem("pathway", f"{c.name} runs in pathways not in the "
                                    f"building: {', '.join(unknown)}.", c.name))  # fmt: skip

    fills = {}
    for p in building.pathways:
        lines = [CableLine.custom(c.od_mm, 1, label=c.name) for c in building.cables
                 if p.name in c.pathways and c.od_mm]  # fmt: skip
        if not lines:
            continue
        fill = conduit.calculate(p.conduit, p.size, lines)
        fills[p.name] = fill
        if not fill.passes:
            message = (f"{p.name} is {fill.fill_pct:.0f}% full; NEC Chapter 9 allows "
                       f"{fill.limit_pct:.0f}%.")  # fmt: skip
            problems.append(Problem("fill", message, p.name))

    main = building.main_space
    if main is None:
        problems.append(Problem("connect", f"{building.name} has no main cross-connect space.",
                                building.name))  # fmt: skip
    for s in building.spaces:
        if s is main:
            continue
        reaching = [c for c in building.cables if s.name in (c.a, c.b)]
        if not reaching:
            problems.append(Problem("connect", f"{s.name} has no backbone.", s.name))
            continue
        if not building.diverse:
            continue
        paths = {c.path for c in reaching if c.path}
        if len(paths) < 2:
            problems.append(Problem("diversity", f"{s.name} is reached on one path; diverse "
                                    "backbones need two.", s.name))  # fmt: skip
            continue
        by_path: dict[str, set[str]] = {}
        for c in reaching:
            by_path.setdefault(c.path, set()).update(c.pathways)
        groups = [v for k, v in by_path.items() if k]
        shared = {p for a, b in itertools.combinations(groups, 2) for p in a & b}
        if shared:
            problems.append(Problem("diversity", f"{s.name}'s paths share "
                                    f"{', '.join(sorted(shared))}.", s.name))  # fmt: skip
    return BackboneReport(fills, tuple(problems))
