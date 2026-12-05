"""Cable pulling tension through a conduit run.

A run is a list of sections from end A to end B: straight horizontal lengths, bends, and
vertical rises or drops. Lengths are in metres, tensions in newtons and cable weights in kg/m.

The tension is built up section by section with the usual cable-pulling equations (as in IEEE
1185 and cable manufacturers' guides):

* straight horizontal: ``T_out = T_in + f · w · W · L``
* vertical up: ``T_out = T_in + W · L``; vertical down: ``T_out = T_in − W · L`` (not below 0)
* bend: ``T_out = T_in · e^(f · w · θ)`` (the capstan equation, θ in radians)

where ``W`` is the weight of everything pulled (N/m: kg/m times standard gravity), ``f`` the
coefficient of friction and ``w`` the weight correction factor (1 except for three equal
cables, which are taken in the cradled position, the more conservative case). The pull is
worked out both ways, because the same run gives a lower tension when the bends are near the
end the cables are fed in from.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..cabling.cables import CableLine, FillError
from ..units import STANDARD_GRAVITY, ft_to_m

DEFAULT_FRICTION = 0.35  # with pulling lubricant
MIN_FRICTION, MAX_FRICTION = 0.05, 1.0
MAX_SECTIONS = 20
MAX_LENGTH_M = ft_to_m(5000.0)  # one section
MAX_BEND_DEG = 180.0  # one bend
NEC_MAX_BENDS_DEG = 360.0  # between pull points (NEC 358.26 and the like)
BICSI_MAX_BENDS_DEG = 180.0  # between pull points (BICSI, for communications conduit)
BICSI_MAX_LENGTH_M = ft_to_m(100.0)  # between pull points (BICSI publishes 100 ft)
GROUP_DERATING = 0.8  # more than three cables do not share the tension evenly

STRAIGHT, BEND, UP, DOWN = "straight", "bend", "up", "down"
KINDS = {STRAIGHT: "Straight", BEND: "Bend", UP: "Vertical up", DOWN: "Vertical down"}


@dataclass(frozen=True, slots=True)
class Section:
    """A straight, up or down section of ``length_m``, or a bend of ``angle_deg``."""

    kind: str  # a key of KINDS
    length_m: float = 0.0
    angle_deg: float = 0.0

    def __post_init__(self):
        if self.kind not in KINDS:
            raise FillError(f"“{self.kind}” is not a run section; use {', '.join(KINDS)}.")
        if self.kind == BEND:
            if not (math.isfinite(self.angle_deg) and 0 < self.angle_deg <= MAX_BEND_DEG):
                raise FillError(f"A bend must be more than 0 and at most {MAX_BEND_DEG:g} degrees.")
        elif not (math.isfinite(self.length_m) and 0 < self.length_m <= MAX_LENGTH_M + 1e-9):
            raise FillError(
                f"A run section must be more than 0 and at most {MAX_LENGTH_M:g} m long."
            )

    @classmethod
    def straight(cls, length_m: float) -> Section:
        return cls(STRAIGHT, length_m=length_m)

    @classmethod
    def bend(cls, angle_deg: float) -> Section:
        return cls(BEND, angle_deg=angle_deg)

    @classmethod
    def up(cls, length_m: float) -> Section:
        return cls(UP, length_m=length_m)

    @classmethod
    def down(cls, length_m: float) -> Section:
        return cls(DOWN, length_m=length_m)

    def reversed(self) -> Section:
        return Section({UP: DOWN, DOWN: UP}.get(self.kind, self.kind), self.length_m,
                       self.angle_deg)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Run:
    sections: tuple[Section, ...]
    friction: float = DEFAULT_FRICTION

    def __post_init__(self):
        if not (math.isfinite(self.friction) and MIN_FRICTION <= self.friction <= MAX_FRICTION):
            raise FillError(
                f"The coefficient of friction must be between {MIN_FRICTION:g} and "
                f"{MAX_FRICTION:g}."
            )
        if not self.sections:
            raise FillError("Add at least one section to the conduit run.")
        if len(self.sections) > MAX_SECTIONS:
            raise FillError(f"Use at most {MAX_SECTIONS} run sections.")

    @property
    def length_m(self) -> float:
        return sum(s.length_m for s in self.sections if s.kind != BEND)

    @property
    def bends_deg(self) -> float:
        return sum(s.angle_deg for s in self.sections if s.kind == BEND)


@dataclass(frozen=True, slots=True)
class Step:
    section: Section
    tension_n: float  # after this section


@dataclass(frozen=True, slots=True)
class PullResult:
    """One pull: the cables that go through the run together (loose, or one subduct)."""

    label: str
    count: int
    weight_kg_per_m: float | None  # everything pulled; None when a cable has no weight
    correction: float  # weight correction factor
    jam_ratio: float | None  # conduit ID / cable OD, for three equal cables
    forward: list[Step]  # fed in at A, pulled out at B
    backward: list[Step]  # fed in at B, pulled out at A
    allowable_n: float | None  # None when a cable has no pulling limit
    derated: bool

    @property
    def computed(self) -> bool:
        return self.weight_kg_per_m is not None

    @property
    def forward_tension_n(self) -> float:
        return self.forward[-1].tension_n if self.forward else 0.0

    @property
    def backward_tension_n(self) -> float:
        return self.backward[-1].tension_n if self.backward else 0.0

    @property
    def best_is_forward(self) -> bool:
        return self.forward_tension_n <= self.backward_tension_n + 1e-9

    @property
    def tension_n(self) -> float:
        """Tension of the better direction."""
        return min(self.forward_tension_n, self.backward_tension_n)

    @property
    def direction(self) -> str:
        return "feed at A, pull out at B" if self.best_is_forward else "feed at B, pull out at A"

    @property
    def steps(self) -> list[Step]:
        return self.forward if self.best_is_forward else self.backward

    @property
    def pct(self) -> float | None:
        if not self.computed or not self.allowable_n:
            return None
        return self.tension_n / self.allowable_n * 100

    @property
    def passes(self) -> bool | None:
        pct = self.pct
        return None if pct is None else pct <= 100 + 1e-7

    @property
    def jam_risk(self) -> bool:
        return self.jam_ratio is not None and 2.8 <= self.jam_ratio <= 3.2


def correction_factor(lines: Sequence[CableLine], inner_mm: float) -> tuple[float, float | None]:
    """Weight correction factor and jam ratio. Only three equal cables get a factor above 1
    (cradled configuration: 1 + 4/3 · (d / (D − d))²)."""
    if sum(line.count for line in lines) != 3 or len({line.od_mm for line in lines}) != 1:
        return 1.0, None
    d = lines[0].od_mm
    if inner_mm <= d:
        return 1.0, inner_mm / d
    return 1 + 4 / 3 * (d / (inner_mm - d)) ** 2, inner_mm / d


def tensions(sections: Sequence[Section], weight_kg_per_m: float, friction: float,
             w: float) -> list[Step]:  # fmt: skip
    weight = weight_kg_per_m * STANDARD_GRAVITY  # N/m
    t = 0.0
    steps = []
    for s in sections:
        if s.kind == STRAIGHT:
            t += friction * w * weight * s.length_m
        elif s.kind == UP:
            t += weight * s.length_m
        elif s.kind == DOWN:
            t = max(t - weight * s.length_m, 0.0)
        else:
            t *= math.exp(friction * w * math.radians(s.angle_deg))
        steps.append(Step(s, t))
    return steps


def pull(label: str, lines: Sequence[CableLine], inner_mm: float, run: Run) -> PullResult:
    """The pull of ``lines`` through ``run`` in a bore of ``inner_mm`` inside diameter."""
    count = sum(line.count for line in lines)
    weighted = all(line.weight_kg_per_m is not None for line in lines)
    weight = sum(line.weight_total_kg_per_m for line in lines) if weighted else None  # type: ignore[misc]
    w, jam = correction_factor(lines, inner_mm)
    limited = all(line.max_tension_n is not None for line in lines)
    allowable = None
    derated = count > 3
    if limited and lines:
        allowable = sum(line.max_tension_n * line.count for line in lines)  # type: ignore[operator]
        if derated:
            allowable *= GROUP_DERATING
    forward = backward = []
    if weight is not None:
        forward = tensions(run.sections, weight, run.friction, w)
        backward = tensions([s.reversed() for s in reversed(run.sections)], weight,
                            run.friction, w)  # fmt: skip
    return PullResult(label, count, weight, w, jam, forward, backward, allowable, derated)


@dataclass(frozen=True, slots=True)
class PullSummary:
    run: Run
    pulls: list[PullResult]

    @property
    def passes(self) -> bool:
        return all(p.passes is not False for p in self.pulls)

    @property
    def checked(self) -> bool:
        """At least one pull has a limit to compare with."""
        return any(p.passes is not None for p in self.pulls)

    @property
    def within_nec_bends(self) -> bool:
        return self.run.bends_deg <= NEC_MAX_BENDS_DEG + 1e-9

    @property
    def within_bicsi(self) -> bool:
        return (self.run.bends_deg <= BICSI_MAX_BENDS_DEG + 1e-9
                and self.run.length_m <= BICSI_MAX_LENGTH_M + 1e-9)  # fmt: skip
