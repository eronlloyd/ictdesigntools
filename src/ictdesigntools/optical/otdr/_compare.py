"""Accepting an installed link from its OTDR traces: measured events against the design.

``compare()`` pairs each event ``optical.testing.otdr_events()`` expects with the nearest
measured event within a position tolerance, then reports what does not hold: an event that
loses or reflects more than its limit, an event the design does not have, a designed event
the trace does not show, a section that attenuates more than its fiber may, and a fiber that
ends early or late. With the trace from the other end (``b_to_a``) each event's loss is the
mean of the two directions (``bidirectional_loss_db()``), which cancels the gainers and
exaggerated losses a change of fiber causes. With a trace at a second wavelength (``other``) an
extra non-reflective event that loses clearly more at the longer wavelength is named a bend.

Problems follow the shape proposed in #128: a ``kind``, a ``message``, ``refs`` (the expected
event's index in the design, or the measured event's index in its trace) and a ``severity``.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ._decode import SPEED_OF_LIGHT_M_PER_S
from ._model import Event, OtdrError, Trace

END_KIND = "end of fiber"


@dataclass(frozen=True, slots=True)
class Problem:
    """Something an acceptance found: ``kind`` is one of ``loss``, ``reflectance``,
    ``extra-splice``, ``bend``, ``extra-event``, ``extra-reflection``, ``missing``,
    ``attenuation``, ``short-fiber``, ``long-fiber``, ``no-end`` or ``wavelength``."""

    kind: str
    message: str
    position_m: float | None = None
    refs: tuple[int, ...] = ()
    severity: str = "error"  # or "warning", which does not fail the link


@dataclass(frozen=True, slots=True)
class Match:
    """A designed event and what the trace (and the trace from the other end) shows for it."""

    expected: object  # optical.testing.Event
    measured: Event | None
    measured_b_to_a: Event | None = None
    loss_db: float | None = None  # the mean of both directions when both are measured


@dataclass(frozen=True, slots=True)
class Comparison:
    """The outcome of ``compare()``."""

    wavelength_nm: float
    matches: tuple[Match, ...]
    extra: tuple[Event, ...]
    problems: tuple[Problem, ...]
    length_m: float | None
    design_length_m: float

    @property
    def passes(self) -> bool:
        return not any(p.severity == "error" for p in self.problems)

    def lines(self) -> list[str]:
        """The result as lines for a test report or a drawing note."""
        head = "PASS" if self.passes else "FAIL"
        length = "no end of fiber" if self.length_m is None else f"{self.length_m:,.1f} m"
        out = [f"OTDR acceptance at {self.wavelength_nm:g} nm: {head} "
               f"(fiber {length}, design {self.design_length_m:,.1f} m)"]  # fmt: skip
        for m in self.matches:
            e = m.expected
            got = f"{m.loss_db:.2f} dB" if m.loss_db is not None else (
                "not seen" if m.measured is None and m.measured_b_to_a is None
                else "seen, loss not measured")  # fmt: skip
            out.append(f"  {e.kind} at {e.position_m:g} m ({e.name}): {got}, "
                       f"limit {e.loss_db:.2f} dB")  # fmt: skip
        out += [f"  {p.severity}: {p.message}" for p in self.problems]
        return out

    def to_dict(self) -> dict:
        """JSON-safe values, for ``ictutils otdr --json`` and pipelines."""
        return {
            "wavelength_nm": self.wavelength_nm,
            "passes": self.passes,
            "length_m": self.length_m,
            "design_length_m": self.design_length_m,
            "matches": [
                {"kind": m.expected.kind, "name": m.expected.name,
                 "position_m": m.expected.position_m, "limit_db": m.expected.loss_db,
                 "loss_db": m.loss_db,
                 "measured_index": m.measured.index if m.measured else None,
                 "b_to_a_index": m.measured_b_to_a.index if m.measured_b_to_a else None}
                for m in self.matches
            ],
            "extra": [e.index for e in self.extra],
            "problems": [
                {"kind": p.kind, "message": p.message, "position_m": p.position_m,
                 "refs": list(p.refs), "severity": p.severity}
                for p in self.problems
            ],
        }  # fmt: skip


def compare(
    trace: Trace,
    channel,
    *,
    b_to_a: Trace | None = None,
    other: Trace | None = None,
    grade: str = "",
    rl_grade: str = "",
    position_tol_m: float | None = None,
    length_tol_m: float | None = None,
    bend_margin_db: float = 0.1,
) -> Comparison:
    """Compare an A-to-B ``trace`` with the designed ``channel``.

    Parameters
    ----------
    trace
        The trace shot from the channel's A end.
    channel
        The designed ``cabling.channels.Channel``.
    b_to_a
        The trace shot from the B end at the same wavelength, for bidirectional losses.
    other
        The A-to-B trace at a second wavelength, to tell bends from splices.
    grade, rl_grade
        The connection attenuation and return loss grades the limits come from
        (``optical.components``); the ANSI/TIA-568.3 maxima and no reflectance limit by default.
    position_tol_m
        How far a measured event may sit from its designed place: by default 5 m or the pulse's
        length in the fiber, if longer, plus two sample spacings.
    length_tol_m
        How far the end of the fiber may be from the designed length: the position tolerance
        by default.
    bend_margin_db
        How much more an extra event must lose at the longer wavelength to be called a bend.

    Raises
    ------
    OtdrError
        The trace has no wavelength, or ``b_to_a`` or ``other`` don't suit it.
    """
    from ..testing import bidirectional_loss_db, otdr_events

    if trace.wavelength_nm is None:
        raise OtdrError("the trace gives no wavelength to compare at")
    nm = trace.wavelength_nm
    if b_to_a is not None and b_to_a.wavelength_nm != nm:
        raise OtdrError(f"b_to_a is at {b_to_a.wavelength_nm} nm, not {nm:g} nm")
    if other is not None and other.wavelength_nm in (None, nm):
        raise OtdrError("other must be a trace at a second wavelength")
    expected = otdr_events(channel, round(nm), grade, rl_grade)
    sections = _design_sections(channel, nm)
    design_m = sum(length for length, _ in sections)
    tol = position_tol_m if position_tol_m is not None else _tolerance(trace)
    length_tol = length_tol_m if length_tol_m is not None else tol
    problems: list[Problem] = []

    end_m = _end_m(trace)
    if end_m is None:
        problems.append(Problem("no-end", "the trace shows no end of fiber", severity="warning"))
    elif end_m < design_m - length_tol:
        problems.append(Problem("short-fiber", f"the fiber ends at {end_m:,.1f} m, "
                                f"{design_m - end_m:,.1f} m short of the design's "
                                f"{design_m:,.1f} m: a break or a short cable", end_m))  # fmt: skip
    elif end_m > design_m + length_tol:
        problems.append(Problem("long-fiber", f"the fiber ends at {end_m:,.1f} m, "
                                f"{end_m - design_m:,.1f} m past the design's "
                                f"{design_m:,.1f} m", end_m))  # fmt: skip
    seen_to = end_m if end_m is not None else float("inf")

    a_events = _candidates(trace, tol)
    a_match = _pair(expected, a_events, tol)
    b_match: dict[int, Event] = {}
    b_events: list[tuple[float, Event]] = []
    if b_to_a is not None:
        b_end = _end_m(b_to_a)
        if b_end is None:
            raise OtdrError("b_to_a shows no end of fiber, so its positions can't be mirrored")
        b_events = [(b_end - x, e) for x, e in _candidates(b_to_a, tol)]
        b_match = _pair(expected, b_events, tol)

    matches = []
    for i, e in enumerate(expected):
        a, b = a_match.get(i), b_match.get(i)
        if a is not None and b is not None:
            loss = bidirectional_loss_db(a.loss_db or 0.0, b.loss_db or 0.0)
        elif a is not None or b is not None:
            loss = (a or b).loss_db
        else:
            loss = None
        matches.append(Match(e, a, b, loss))
        where = f"{e.kind} at {e.position_m:g} m ({e.name})"
        if loss is None and (a is not None or b is not None):
            continue  # seen, but too close to another event for its own loss
        if loss is None:
            if e.position_m < seen_to - tol:
                # A splice can be too good to show; a connection always reflects.
                sev = "warning" if e.kind == "splice" else "error"
                problems.append(Problem("missing", f"{where}: not in the trace", e.position_m,
                                        (i,), sev))  # fmt: skip
            continue
        if loss > e.loss_db + 1e-9:
            problems.append(Problem("loss", f"{where}: loses {loss:.2f} dB, over its "
                                    f"{e.loss_db:.2f} dB limit", e.position_m, (i,)))  # fmt: skip
        refl = max(
            (
                x.reflectance_db
                for x in (a, b)
                if x is not None and x.is_reflective and x.reflectance_db
            ),
            default=None,
        )
        if e.reflectance_db is not None and refl is not None and refl > e.reflectance_db:
            problems.append(
                Problem(
                    "reflectance",
                    f"{where}: reflects {refl:.1f} dB, over its {e.reflectance_db:g} dB limit",
                    e.position_m,
                    (i,),
                )
            )

    used = {id(m) for m in a_match.values()}
    extra = [e for x, e in a_events if id(e) not in used]
    for e in extra:
        problems.append(_extra(e, e.position_m, nm, other, tol, bend_margin_db))
    used_b = {id(m) for m in b_match.values()}
    for x, e in b_events:
        if id(e) in used_b or any(abs(x - a.position_m) <= tol for a in extra):
            continue
        problems.append(_extra(e, x, nm, None, tol, bend_margin_db, " (seen from the B end)"))

    for e in trace.events:
        limit = _design_db_per_km(sections, e.position_m)
        if e.slope_db_per_km and limit is not None and e.slope_db_per_km > limit + 1e-9:
            problems.append(Problem("attenuation", f"the fiber before {e.position_m:,.1f} m "
                                    f"loses {e.slope_db_per_km:.3f} dB/km, over its "
                                    f"{limit:.3f} dB/km", e.position_m, (e.index,)))  # fmt: skip

    problems.sort(key=lambda p: (p.position_m is None, p.position_m or 0.0))
    return Comparison(nm, tuple(matches), tuple(extra), tuple(problems), end_m, design_m)


# --- pieces ------------------------------------------------------------------------------------


def _tolerance(trace: Trace) -> float:
    pulse_m = 0.0
    if trace.pulse_width_ns and trace.group_index:
        pulse_m = SPEED_OF_LIGHT_M_PER_S * trace.pulse_width_ns * 1e-9 / trace.group_index / 2
    return max(5.0, pulse_m) + 2 * (trace.sample_spacing_m or 0.0)


def _end_m(trace: Trace) -> float | None:
    ends = [e.position_m for e in trace.events if END_KIND in e.kinds and e.position_m is not None]
    return ends[0] if ends else None


def _candidates(trace: Trace, tol: float) -> list[tuple[float, Event]]:
    """The trace's events that can stand for designed ones: not the end of the fiber, and not
    the front panel's reflection at the start."""
    out = []
    for e in trace.events:
        if e.position_m is None or END_KIND in e.kinds:
            continue
        if e.position_m < min(tol, 2.0) and e.index == 1:
            continue  # the launch: the instrument's own connector
        out.append((e.position_m, e))
    return out


def _pair(expected, measured: list[tuple[float, Event]], tol: float) -> dict[int, Event]:
    """Each expected event's nearest measured one within ``tol``, each used once, closest
    pairs first."""
    pairs = sorted((abs(x - e.position_m), i, j)
                   for i, e in enumerate(expected) for j, (x, _) in enumerate(measured)
                   if abs(x - e.position_m) <= tol)  # fmt: skip
    out: dict[int, Event] = {}
    taken: set[int] = set()
    for _, i, j in pairs:
        if i in out or j in taken:
            continue
        out[i] = measured[j][1]
        taken.add(j)
    return out


def _extra(e: Event, x: float, nm: float, other: Trace | None, tol: float, margin: float,
           note: str = "") -> Problem:  # fmt: skip
    """Name an event the design does not have: a reflection, a bend (it loses clearly more at
    the longer of two wavelengths), a splice (it doesn't), or, at one wavelength, either."""
    loss = e.loss_db or 0.0
    if e.is_reflective:
        return Problem("extra-reflection", f"a reflective event at {x:,.1f} m the design does "
                       f"not have ({loss:.2f} dB){note}", x, (e.index,))  # fmt: skip
    if other is not None:
        near = [o for o in other.events
                if o.position_m is not None and abs(o.position_m - x) <= tol]  # fmt: skip
        twin = min(near, key=lambda o: abs(o.position_m - x), default=None)
        twin_db = (twin.loss_db or 0.0) if twin is not None else 0.0
        long_db, short_db = (twin_db, loss) if other.wavelength_nm > nm else (loss, twin_db)
        if long_db - short_db > margin:
            return Problem(
                "bend",
                f"a bend at {x:,.1f} m: {long_db:.2f} dB at the longer "
                f"wavelength against {short_db:.2f} dB{note}",
                x,
                (e.index,),
            )
        return Problem("extra-splice", f"a splice at {x:,.1f} m the design does not have "
                       f"({loss:.2f} dB){note}", x, (e.index,))  # fmt: skip
    return Problem("extra-event", f"a non-reflective event at {x:,.1f} m the design does not "
                   f"have ({loss:.2f} dB): a splice, or a bend if it loses more at 1550 nm"
                   f"{note}", x, (e.index,))  # fmt: skip


def _design_sections(channel, nm: float) -> list[tuple[float, float]]:
    """The channel's fiber as (length_m, maximum dB/km) sections from the A end."""
    from ...cabling import channels as chn
    from .. import media

    out = []
    for it in channel.items:
        t = getattr(it, "type", "")
        if not isinstance(it, chn.Assembly | chn.Bulk) or not t.startswith(("smf", "mmf")):
            continue
        family = "mmf" if t.startswith("mmf") else "smf"
        if family == "smf" and isinstance(it, chn.Bulk) and it.outside_plant:
            family = "smf-osp"
        out.append((it.length_m, media.cabling_attenuation_db_per_km(family, nm)))
    if not out:
        raise OtdrError("the channel has no optical fiber to compare with")
    return out


def _design_db_per_km(sections: Sequence[tuple[float, float]], x: float) -> float | None:
    """The most the fiber just before ``x`` may lose per km: the worst section it crosses in
    the last kilometer, as an instrument's lead-in slope spans one."""
    at, worst = 0.0, None
    for length, per_km in sections:
        start, stop = at, at + length
        if stop > x - 1000 and start < x:
            worst = per_km if worst is None else max(worst, per_km)
        at = stop
    return worst
