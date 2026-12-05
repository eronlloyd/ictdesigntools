"""Cable pulling tension through a conduit run.

A run is a list of sections from end A to end B: straight horizontal lengths, bends, and
vertical rises. It is written in a URL as one path segment, e.g. ``run:f0.35:s100:b90:s40:u10``
(friction 0.35; 100 ft straight; a 90° bend; 40 ft straight; 10 ft up).

The tension is built up section by section with the usual cable-pulling equations (as in IEEE
1185 and cable manufacturers' guides):

* straight horizontal: ``T_out = T_in + f · w · W · L``
* vertical up: ``T_out = T_in + W · L``; vertical down: ``T_out = T_in − W · L`` (not below 0)
* bend: ``T_out = T_in · e^(f · w · θ)`` (the capstan equation, θ in radians)

where ``W`` is the weight of everything pulled (lb/ft), ``f`` the coefficient of friction and
``w`` the weight correction factor (1 except for three equal cables, which are taken in the
cradled position, the more conservative case). The pull is worked out both ways, because the
same run gives a lower tension when the bends are near the end the cables are fed in from.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..cabling.cables import CableLine, FillError

RUN_KEYWORD = "run"
DEFAULT_FRICTION = 0.35  # with pulling lubricant
MIN_FRICTION, MAX_FRICTION = 0.05, 1.0
MAX_SECTIONS = 20
MAX_LENGTH = 5000.0  # ft, one section
MAX_BEND = 180.0  # degrees, one bend
NEC_MAX_BENDS = 360.0  # degrees between pull points (NEC 358.26 and the like)
BICSI_MAX_BENDS = 180.0  # degrees between pull points (BICSI, for communications conduit)
BICSI_MAX_LENGTH = 100.0  # ft between pull points (BICSI)
GROUP_DERATING = 0.8  # more than three cables do not share the tension evenly

KINDS = {"s": "Straight", "b": "Bend", "u": "Vertical up", "d": "Vertical down"}
UNITS = {"s": "ft", "b": "°", "u": "ft", "d": "ft"}


@dataclass(frozen=True, slots=True)
class Section:
    kind: str  # a key of KINDS
    value: float  # ft, or degrees for a bend

    @property
    def token(self) -> str:
        return f"{self.kind}{self.value:g}"

    @property
    def label(self) -> str:
        if self.kind == "b":
            return f"{self.value:g}° bend"
        return f"{self.value:g} ft {KINDS[self.kind].lower()}"

    def reversed(self) -> Section:
        return Section({"u": "d", "d": "u"}.get(self.kind, self.kind), self.value)


@dataclass(frozen=True, slots=True)
class Run:
    sections: tuple[Section, ...]
    friction: float = DEFAULT_FRICTION
    friction_set: bool = False  # given in the URL, not the default

    @property
    def segment(self) -> str:
        parts = [RUN_KEYWORD]
        if self.friction_set:
            parts.append(f"f{self.friction:g}")
        parts += [s.token for s in self.sections]
        return ":".join(parts)

    @property
    def length(self) -> float:
        return sum(s.value for s in self.sections if s.kind != "b")

    @property
    def bends(self) -> float:
        return sum(s.value for s in self.sections if s.kind == "b")

    def form_values(self) -> dict:
        return {
            "friction": f"{self.friction:g}" if self.friction_set else "",
            "sections": [{"kind": s.kind, "value": f"{s.value:g}"} for s in self.sections],
        }


def _number(text: str, what: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise FillError(f"“{text}” is not a valid {what}.") from None
    if not math.isfinite(value):
        raise FillError(f"“{text}” is not a valid {what}.")
    return value


def parse_run(parts: Sequence[str]) -> Run:
    """Read the parts after ``run:``, e.g. ("f0.35", "s100", "b90")."""
    friction, friction_set = DEFAULT_FRICTION, False
    sections = []
    for part in (p.strip().lower() for p in parts):
        if not part:
            continue
        kind, text = part[0], part[1:]
        if kind == "f":
            friction, friction_set = _number(text, "coefficient of friction"), True
            if not MIN_FRICTION <= friction <= MAX_FRICTION:
                raise FillError(
                    f"The coefficient of friction must be between {MIN_FRICTION:g} and "
                    f"{MAX_FRICTION:g}."
                )
            continue
        if kind not in KINDS:
            raise FillError(
                f"“{part}” is not a run section; use s (straight, ft), b (bend, degrees), "
                "u (up, ft) or d (down, ft), e.g. s100."
            )
        value = _number(text, f"{KINDS[kind].lower()} {'angle' if kind == 'b' else 'length'}")
        limit = MAX_BEND if kind == "b" else MAX_LENGTH
        if not 0 < value <= limit:
            raise FillError(
                f"A bend must be more than 0 and at most {MAX_BEND:g} degrees."
                if kind == "b"
                else f"A run section must be more than 0 and at most {MAX_LENGTH:g} ft long."
            )
        sections.append(Section(kind, value))
    if not sections:
        raise FillError("Add at least one section to the conduit run, e.g. run:s100.")
    if len(sections) > MAX_SECTIONS:
        raise FillError(f"Use at most {MAX_SECTIONS} run sections.")
    return Run(tuple(sections), friction, friction_set)


def run_segment(friction: str, kinds: Sequence[str], values: Sequence[str]) -> str:
    """Path segment for the submitted run fields; empty when no section has a value."""
    parts = [f"{k.strip().lower()}{v.strip()}" for k, v in zip(kinds, values, strict=False)
             if v.strip()]  # fmt: skip
    if not parts:
        return ""
    if friction.strip():
        parts.insert(0, f"f{friction.strip()}")
    return ":".join([RUN_KEYWORD, *parts])


@dataclass(frozen=True, slots=True)
class Step:
    section: Section
    tension: float  # lbf after this section


@dataclass(frozen=True, slots=True)
class PullResult:
    """One pull: the cables that go through the run together (loose, or one subduct)."""

    label: str
    count: int
    weight: float | None  # lb/ft of everything pulled; None when a cable has no weight
    correction: float  # weight correction factor
    jam_ratio: float | None  # conduit ID / cable OD, for three equal cables
    forward: list[Step]  # fed in at A, pulled out at B
    backward: list[Step]  # fed in at B, pulled out at A
    allowable: float | None  # lbf; None when a cable has no pulling limit
    derated: bool

    @property
    def computed(self) -> bool:
        return self.weight is not None

    @property
    def forward_tension(self) -> float:
        return self.forward[-1].tension if self.forward else 0.0

    @property
    def backward_tension(self) -> float:
        return self.backward[-1].tension if self.backward else 0.0

    @property
    def best_is_forward(self) -> bool:
        return self.forward_tension <= self.backward_tension + 1e-9

    @property
    def tension(self) -> float:
        """Tension of the better direction."""
        return min(self.forward_tension, self.backward_tension)

    @property
    def direction(self) -> str:
        return "feed at A, pull out at B" if self.best_is_forward else "feed at B, pull out at A"

    @property
    def steps(self) -> list[Step]:
        return self.forward if self.best_is_forward else self.backward

    @property
    def pct(self) -> float | None:
        if not self.computed or not self.allowable:
            return None
        return self.tension / self.allowable * 100

    @property
    def passes(self) -> bool | None:
        pct = self.pct
        return None if pct is None else pct <= 100 + 1e-7

    @property
    def jam_risk(self) -> bool:
        return self.jam_ratio is not None and 2.8 <= self.jam_ratio <= 3.2


def correction_factor(lines: Sequence[CableLine], inner: float) -> tuple[float, float | None]:
    """Weight correction factor and jam ratio. Only three equal cables get a factor above 1
    (cradled configuration: 1 + 4/3 · (d / (D − d))²)."""
    if sum(line.count for line in lines) != 3 or len({line.od for line in lines}) != 1:
        return 1.0, None
    d = lines[0].od
    if inner <= d:
        return 1.0, inner / d
    return 1 + 4 / 3 * (d / (inner - d)) ** 2, inner / d


def tensions(sections: Sequence[Section], weight: float, friction: float, w: float) -> list[Step]:
    t = 0.0
    steps = []
    for s in sections:
        if s.kind == "s":
            t += friction * w * weight * s.value
        elif s.kind == "u":
            t += weight * s.value
        elif s.kind == "d":
            t = max(t - weight * s.value, 0.0)
        else:
            t *= math.exp(friction * w * math.radians(s.value))
        steps.append(Step(s, t))
    return steps


def pull(label: str, lines: Sequence[CableLine], inner: float, run: Run) -> PullResult:
    """The pull of ``lines`` through ``run`` in a bore of ``inner`` inches inside diameter."""
    count = sum(line.count for line in lines)
    weighted = all(line.weight is not None for line in lines)
    weight = sum(line.weight_total for line in lines) if weighted else None  # type: ignore[misc]
    w, jam = correction_factor(lines, inner)
    limited = all(line.max_tension is not None for line in lines)
    allowable = None
    derated = count > 3
    if limited and lines:
        allowable = sum(line.max_tension * line.count for line in lines)  # type: ignore[operator]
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
        return self.run.bends <= NEC_MAX_BENDS + 1e-9

    @property
    def within_bicsi(self) -> bool:
        return (
            self.run.bends <= BICSI_MAX_BENDS + 1e-9 and self.run.length <= BICSI_MAX_LENGTH + 1e-9
        )
