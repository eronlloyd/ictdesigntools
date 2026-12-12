"""Cable pulling tension through a conduit run.

A run is a list of sections from end A to end B: straight horizontal lengths, bends, and
vertical rises or drops. Lengths are in meters, tensions in newtons and cable weights in kg/m.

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

A bend given its radius ``R`` is also checked for sidewall bearing pressure, the force per
unit of bend radius the cables press against the inside of the bend with, from the tension
leaving it (IEEE 1185; Polywater and cable makers' guides):

* one cable: ``SWBP = T_out / R``; two cables: ``w/2 · T_out / R``
* three equal cables, cradled: ``(3w − 2)/3 · T_out / R``
* any other group: ``T_out / R``, as if one cable bore it all (conservative)

and against the least bend radius the cables may be pulled around. The result names the limit
that governs: the pulling tension, the sidewall pressure or the bend radius.

Cable tray pulls (Polywater Pull-Planner guidance) use the same engine:

* a straight on support rollers is a straight with its own coefficient of friction, 0.15 to
  start with (``Section.rollers``), since rollers turn rather than slide;
* a bend through free-turning sheaves or rollers does not multiply the tension: it adds a
  fixed amount, the force to turn them (``Section.sheave``; Polywater quotes 75–200 lb for
  heavy power cable, far less for light communications cable), and its radius is the sheave's
  for the sidewall pressure check;
* cables lie side by side in a tray, so the weight correction factor is 1 (``inner_mm`` None).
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
MIN_RADIUS_M, MAX_RADIUS_M = 0.01, 50.0  # a bend's radius
ROLLER_FRICTION = 0.15  # a starting value for straights on tray rollers (Polywater)
MAX_SHEAVE_ADD_N = 10_000.0  # one sheave bend
NEC_MAX_BENDS_DEG = 360.0  # between pull points (NEC 358.26 and the like)
BICSI_MAX_BENDS_DEG = 180.0  # between pull points (BICSI, for communications conduit)
BICSI_MAX_LENGTH_M = ft_to_m(100.0)  # between pull points (BICSI publishes 100 ft)
GROUP_DERATING = 0.8  # more than three cables do not share the tension evenly

STRAIGHT, BEND, UP, DOWN, SHEAVE = "straight", "bend", "up", "down", "sheave"
KINDS = {STRAIGHT: "Straight", BEND: "Bend", UP: "Vertical up", DOWN: "Vertical down",
         SHEAVE: "Sheave bend"}  # fmt: skip
TURNS = (BEND, SHEAVE)  # sections with an angle rather than a length


@dataclass(frozen=True, slots=True)
class Section:
    """A straight, up or down section of ``length_m``, or a bend of ``angle_deg``, with its
    centerline radius ``radius_m`` when known (for the sidewall pressure check)."""

    kind: str  # a key of KINDS
    length_m: float = 0.0
    angle_deg: float = 0.0
    radius_m: float | None = None  # bends and sheave bends only
    friction: float | None = None  # straights only: replaces the run's, e.g. on rollers
    add_n: float = 0.0  # sheave bends only: tension added by turning the sheaves

    def __post_init__(self):
        if self.kind not in KINDS:
            raise FillError(f"“{self.kind}” is not a run section; use {', '.join(KINDS)}.")
        if self.radius_m is not None:
            r = self.radius_m
            if self.kind not in TURNS:
                raise FillError("Only a bend has a radius.")
            if not (math.isfinite(r) and MIN_RADIUS_M <= r <= MAX_RADIUS_M):
                raise FillError(
                    f"A bend radius must be between {MIN_RADIUS_M:g} and {MAX_RADIUS_M:g} m."
                )
        if self.friction is not None:
            if self.kind != STRAIGHT:
                raise FillError("Only a straight section has its own coefficient of friction.")
            if not (math.isfinite(self.friction) and 0 < self.friction <= MAX_FRICTION):
                raise FillError(
                    f"A section’s coefficient of friction must be more than 0 and at most "
                    f"{MAX_FRICTION:g}."
                )
        if self.add_n:
            if self.kind != SHEAVE:
                raise FillError("Only a sheave bend adds a fixed tension.")
            if not (math.isfinite(self.add_n) and 0 <= self.add_n <= MAX_SHEAVE_ADD_N):
                raise FillError(
                    f"A sheave bend adds between 0 and {MAX_SHEAVE_ADD_N:g} N of tension."
                )
        if self.kind in TURNS:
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
    def bend(cls, angle_deg: float, radius_m: float | None = None) -> Section:
        return cls(BEND, angle_deg=angle_deg, radius_m=radius_m)

    @classmethod
    def rollers(cls, length_m: float, friction: float = ROLLER_FRICTION) -> Section:
        """A straight on support rollers (cable tray)."""
        return cls(STRAIGHT, length_m=length_m, friction=friction)

    @classmethod
    def sheave(cls, angle_deg: float, radius_m: float | None = None,
               add_n: float = 0.0) -> Section:  # fmt: skip
        """A bend through free-turning sheaves or rollers (cable tray): adds ``add_n``."""
        return cls(SHEAVE, angle_deg=angle_deg, radius_m=radius_m, add_n=add_n)

    @classmethod
    def up(cls, length_m: float) -> Section:
        return cls(UP, length_m=length_m)

    @classmethod
    def down(cls, length_m: float) -> Section:
        return cls(DOWN, length_m=length_m)

    def reversed(self) -> Section:
        return Section({UP: DOWN, DOWN: UP}.get(self.kind, self.kind), self.length_m,
                       self.angle_deg, self.radius_m, self.friction, self.add_n)  # fmt: skip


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
        return sum(s.length_m for s in self.sections if s.kind not in TURNS)

    @property
    def bends_deg(self) -> float:
        """Conduit bends between pull points (sheave bends are tray, not conduit)."""
        return sum(s.angle_deg for s in self.sections if s.kind == BEND)


@dataclass(frozen=True, slots=True)
class Step:
    section: Section
    tension_n: float  # after this section


@dataclass(frozen=True, slots=True)
class BendCheck:
    """A bend with a radius, in one pulling direction."""

    section: Section
    tension_n: float  # leaving the bend
    swbp_n_per_m: float  # sidewall bearing pressure
    swbp_limit_n_per_m: float | None
    min_radius_mm: float | None  # least the cables may be pulled around

    @property
    def swbp_pct(self) -> float | None:
        if not self.swbp_limit_n_per_m:
            return None
        return self.swbp_n_per_m / self.swbp_limit_n_per_m * 100

    @property
    def radius_pct(self) -> float | None:
        """Least radius as a percentage of the bend's radius: over 100 is too tight."""
        if self.min_radius_mm is None:
            return None
        return self.min_radius_mm / (self.section.radius_m * 1000) * 100  # type: ignore[operator]

    @property
    def passes(self) -> bool | None:
        checks = [p for p in (self.swbp_pct, self.radius_pct) if p is not None]
        return None if not checks else all(p <= 100 + 1e-7 for p in checks)


def swbp_factor(lines: Sequence[CableLine], w: float) -> float:
    """Multiplier on ``T_out / R`` for the cables' arrangement in the bend."""
    count = sum(line.count for line in lines)
    if count == 2:
        return w / 2
    if count == 3 and len({line.od_mm for line in lines}) == 1:
        return (3 * w - 2) / 3
    return 1.0


def sidewall_pressure(tension_n: float, radius_m: float, factor: float = 1.0) -> float:
    """Sidewall bearing pressure, N per meter of bend radius."""
    return factor * tension_n / radius_m


PULLING_TENSION = "pulling tension"
SIDEWALL_PRESSURE = "sidewall pressure"
BEND_RADIUS = "bend radius"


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
    swbp_factor: float = 1.0
    swbp_limit_n_per_m: float | None = None  # the lowest of the cables' limits, if any
    min_radius_mm: float | None = None  # the largest of the cables' least radii, if any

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

    def bend_checks(self, forward: bool | None = None) -> list[BendCheck]:
        """The bends with a radius, in the better direction (or the one asked for)."""
        steps = self.steps if forward is None else (self.forward if forward else self.backward)
        return [
            BendCheck(
                st.section,
                st.tension_n,
                sidewall_pressure(st.tension_n, st.section.radius_m, self.swbp_factor),
                self.swbp_limit_n_per_m,
                self.min_radius_mm,
            )  # fmt: skip
            for st in steps
            if st.section.kind in TURNS and st.section.radius_m is not None
        ]

    @property
    def utilization(self) -> dict[str, float]:
        """Each checked limit, as a percentage of what it allows, in the better direction."""
        out = {}
        if self.pct is not None:
            out[PULLING_TENSION] = self.pct
        bends = self.bend_checks()
        swbp = [b.swbp_pct for b in bends if b.swbp_pct is not None]
        if swbp:
            out[SIDEWALL_PRESSURE] = max(swbp)
        radius = [b.radius_pct for b in bends if b.radius_pct is not None]
        if radius:
            out[BEND_RADIUS] = max(radius)
        return out

    @property
    def governing(self) -> str | None:
        """The limit closest to (or furthest past) its maximum, or None when none is checked."""
        u = self.utilization
        return max(u, key=u.get) if u else None  # type: ignore[arg-type]

    @property
    def passes_all(self) -> bool | None:
        """Tension, sidewall pressure and bend radius all within their limits."""
        u = self.utilization
        return None if not u else all(p <= 100 + 1e-7 for p in u.values())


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
            t += (friction if s.friction is None else s.friction) * w * weight * s.length_m
        elif s.kind == SHEAVE:
            t += s.add_n
        elif s.kind == UP:
            t += weight * s.length_m
        elif s.kind == DOWN:
            t = max(t - weight * s.length_m, 0.0)
        else:
            t *= math.exp(friction * w * math.radians(s.angle_deg))
        steps.append(Step(s, t))
    return steps


def pull(label: str, lines: Sequence[CableLine], inner_mm: float | None,
         run: Run) -> PullResult:  # fmt: skip
    """The pull of ``lines`` through ``run`` in a bore of ``inner_mm`` inside diameter, or in
    an open tray when ``inner_mm`` is None (no weight correction or jam ratio)."""
    count = sum(line.count for line in lines)
    weighted = all(line.weight_kg_per_m is not None for line in lines)
    weight = sum(line.weight_total_kg_per_m for line in lines) if weighted else None  # type: ignore[misc]
    w, jam = (1.0, None) if inner_mm is None else correction_factor(lines, inner_mm)
    limits = [line.max_tension_n for line in lines]
    allowable: float | None = None
    derated = count > 3
    if lines and all(t is not None for t in limits):
        allowable = sum(t * line.count for t, line in zip(limits, lines, strict=True) if t)
        if derated:
            allowable *= GROUP_DERATING
    forward = backward = []
    if weight is not None:
        forward = tensions(run.sections, weight, run.friction, w)
        backward = tensions([s.reversed() for s in reversed(run.sections)], weight,
                            run.friction, w)  # fmt: skip
    limits = [line.max_swbp_n_per_m for line in lines if line.max_swbp_n_per_m is not None]
    radii = [line.min_bend_radius_mm for line in lines if line.min_bend_radius_mm is not None]
    return PullResult(label, count, weight, w, jam, forward, backward, allowable, derated,
                      swbp_factor(lines, w), min(limits) if limits else None,
                      max(radii) if radii else None)  # fmt: skip


@dataclass(frozen=True, slots=True)
class PullSummary:
    run: Run
    pulls: list[PullResult]

    @property
    def passes(self) -> bool:
        """Every pull within its tension, sidewall pressure and bend radius limits."""
        return all(p.passes_all is not False for p in self.pulls)

    @property
    def checked(self) -> bool:
        """At least one pull has a limit to compare with."""
        return any(p.passes_all is not None for p in self.pulls)

    @property
    def within_nec_bends(self) -> bool:
        return self.run.bends_deg <= NEC_MAX_BENDS_DEG + 1e-9

    @property
    def within_bicsi(self) -> bool:
        return (self.run.bends_deg <= BICSI_MAX_BENDS_DEG + 1e-9
                and self.run.length_m <= BICSI_MAX_LENGTH_M + 1e-9)  # fmt: skip
