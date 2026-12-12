"""Draw an OTDR trace: the curve, its events, the event table, a second trace over it, and
pass or fail against limits.

``trace_drawing()`` gives one ``Drawing`` in mm, so ``draw.to_svg``, ``draw.pdf.pdf_file`` and
``draw.dxf.to_dxf`` write it as SVG, PDF or DXF, and ``draw.png.png_file`` as PNG. ``check()`` gives
the same pass or fail as values, for a script that needs the answer without the picture.
``plot()`` draws the same curves, events and results on a matplotlib ``Axes``, for pan and
zoom in a notebook or a PNG; it needs ``ictdesigntools[plot]``.

Only the public ``Trace`` and ``Event`` are read: the samples in dB, their distances, the
events and the header values, never the field table or the raw blocks.

>>> from array import array
>>> from ictdesigntools.draw import to_svg
>>> from ictdesigntools.optical.otdr import Event, Trace
>>> from ictdesigntools.optical.otdr.draw import Limits, check, trace_drawing
>>> t = Trace(1, wavelength_nm=1310.0, sample_spacing_m=10.0, sample_scale_db=0.01,
...           samples=array("H", range(100)),
...           events=(Event(1, 300.0, "splice", loss_db=0.42), Event(2, 990.0, "end")))
>>> [c.passed for c in check(t, Limits(event_loss_db=0.3))]
[False, None]
>>> to_svg(trace_drawing(t, limits=Limits(event_loss_db=0.3))).startswith("<svg")
True
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median
from typing import TYPE_CHECKING

from ...draw import INK, MUTED, Circle, Drawing, Line, Meta, Polygon, Polyline, Rect, Style, Text
from ...errors import ICTDesignError
from ._model import Event, Trace

if TYPE_CHECKING:
    from .. import testing

__all__ = ["trace_drawing", "plot", "Limits", "EventCheck", "check", "OtdrDrawError"]

PRIMARY, SECONDARY, FAIL, PASS = "#1f6feb", "#c2410c", "#b91c1c", "#15803d"
GRID = "#d8d6cf"
_CHART_H = 90.0  # mm
_LEFT = 14.0  # room for the dB labels, mm
_ROW = 4.2  # event table row, mm
_DASH = "–"  # shown for a value the trace does not give


class OtdrDrawError(ICTDesignError):
    """A trace or a set of limits that can't be drawn or checked as given."""


@dataclass(frozen=True, slots=True)
class Limits:
    """The most an event or the whole trace may show. A limit left at None is not checked.

    ``event_loss_db`` applies to non-reflective events (splices, bends),
    ``reflective_loss_db`` to reflective ones (connections), and ``reflectance_db`` (negative,
    such as -35.0) is the highest reflectance a reflective event may show.
    """

    event_loss_db: float | None = None
    reflective_loss_db: float | None = None
    reflectance_db: float | None = None
    total_loss_db: float | None = None

    def __post_init__(self):
        for name in ("event_loss_db", "reflective_loss_db", "total_loss_db"):
            v = getattr(self, name)
            if v is not None and not v >= 0:
                raise OtdrDrawError(f"{name} must be 0 or more, not {v}.")
        if self.reflectance_db is not None and not self.reflectance_db <= 0:
            raise OtdrDrawError(
                f"reflectance_db is a negative dB value (such as -35.0), not {self.reflectance_db}."
            )


@dataclass(frozen=True, slots=True)
class EventCheck:
    """One event against the limits: ``passed`` is None when no limit applies to it (or it is
    the end of the fiber), and ``reasons`` says what failed."""

    event: Event
    passed: bool | None
    reasons: tuple[str, ...] = ()


def check(trace: Trace, limits: Limits, *, end_event: bool = True) -> tuple[EventCheck, ...]:
    """Check each of the trace's events against ``limits``.

    Parameters
    ----------
    trace
        The trace, as ``otdr.read()`` gives it.
    limits
        The limits to check against.
    end_event
        True (the default) takes the last event as the end of the fiber, which is not checked.

    Returns
    -------
    tuple of EventCheck
        One per event, in the trace's order.

    Examples
    --------
    >>> from ictdesigntools.optical.otdr import Event, Trace
    >>> t = Trace(1, events=(Event(1, 500.0, "connection", loss_db=0.5, reflectance_db=-30.0),
    ...                      Event(2, 900.0, "end")))
    >>> check(t, Limits(reflective_loss_db=0.75, reflectance_db=-35.0))[0].reasons
    ('reflectance -30.00 dB is over -35.00 dB',)
    """
    out = []
    last = len(trace.events) - 1
    for i, e in enumerate(trace.events):
        if end_event and i == last:
            out.append(EventCheck(e, None))
            continue
        reasons: list[str] = []
        checked = False
        loss_limit = limits.reflective_loss_db if e.is_reflective else limits.event_loss_db
        if loss_limit is not None and e.loss_db is not None and math.isfinite(e.loss_db):
            checked = True
            if e.loss_db > loss_limit:
                reasons.append(f"loss {e.loss_db:.2f} dB is over {loss_limit:.2f} dB")
        if limits.reflectance_db is not None and e.is_reflective:
            checked = True
            if e.reflectance_db > limits.reflectance_db:
                reasons.append(f"reflectance {e.reflectance_db:.2f} dB is over "
                               f"{limits.reflectance_db:.2f} dB")  # fmt: skip
        out.append(EventCheck(e, (not reasons) if checked else None, tuple(reasons)))
    return tuple(out)


def trace_drawing(trace: Trace, *, overlay: Trace | None = None, reverse_overlay: bool = False,
                  labels: tuple[str, str] | None = None, limits: Limits | None = None,
                  expected: Sequence[testing.Event] | None = None,
                  window_m: tuple[float, float] | None = None, descending: bool | None = None,
                  width_mm: float = 240.0, table: bool = True, end_event: bool = True,
                  title: str = "") -> Drawing:  # fmt: skip
    """The trace as a chart of dB against distance, with its events marked and listed.

    Parameters
    ----------
    trace
        The trace to draw, as ``otdr.read()`` gives it.
    overlay
        A second trace drawn over the first in another color: the other direction, or the
        same fiber before and after work.
    reverse_overlay
        True for a B-to-A overlay: its distances are mirrored about its last event (the end of
        the fiber) so both directions line up from the A end.
    labels
        The legend names of the trace and the overlay; ("A to B", "B to A") when the overlay is
        reversed, ("Trace", "Overlay") otherwise.
    limits
        Pass or fail limits: events over them are drawn and listed in red, with a summary.
    expected
        The designed events, as ``optical.testing.otdr_events()`` gives them, marked in a row
        above the chart.
    window_m
        The stretch of fiber to show, (from, to) in meters, to zoom in on part of the trace; the
        whole trace by default. The event table still lists every event.
    descending
        True if the samples fall along the fiber as the file holds them, False if they rise
        (and are negated to draw). None guesses from the samples.
    width_mm
        The chart's width; the drawing is a little wider for its labels.
    table
        False to leave out the event table.
    end_event
        True takes each trace's last event as the end of the fiber, which is not checked.
    title
        The heading; by default the wavelength and pulse width.

    Returns
    -------
    Drawing
        In mm. Each event carries a ``Meta`` (id ``event-<index>``, or ``overlay-event-<index>``)
        for ``to_svg(interactive=True)``.

    Raises
    ------
    OtdrDrawError
        ``width_mm`` is not positive, ``window_m`` is empty, or neither trace has samples or
        events to place.
    """
    if not width_mm > 0:
        raise OtdrDrawError(f"width_mm must be more than 0, not {width_mm}.")
    if labels is None:
        labels = ("A to B", "B to A") if reverse_overlay else ("Trace", "Overlay")
    series = [_series(trace, descending, False, second=False)]
    if overlay is not None:
        series.append(_series(overlay, descending, reverse_overlay, second=True))
    span_m = max((s.span_m for s in series), default=0.0)
    if expected:
        span_m = max(span_m, max(e.position_m for e in expected))
    if span_m <= 0:
        raise OtdrDrawError("The trace has no samples, sample spacing or event positions to draw: "
                            "read it with samples=True, or give it events.")  # fmt: skip
    checks = [check(trace, limits, end_event=end_event) if limits else None]
    if overlay is not None:
        checks.append(check(overlay, limits, end_event=end_event) if limits else None)

    styles = {
        "label": Style(color=INK),
        "muted": Style(color=MUTED),
        "fail": Style(color=FAIL),
        "pass": Style(color=PASS),
        "grid": Style(stroke=GRID, width=0.15),
        "frame": Style(stroke=MUTED, width=0.25),
        "trace": Style(stroke=PRIMARY, width=0.3),
        "overlay": Style(stroke=SECONDARY, width=0.3),
        "marker": Style(stroke=PRIMARY, width=0.15, dash=True),
        "overlay-marker": Style(stroke=SECONDARY, width=0.15, dash=True),
        "fail-marker": Style(stroke=FAIL, width=0.25, dash=True),
        "expected": Style(fill="#ffffff", stroke=MUTED, width=0.25),
    }
    head = title or _heading(trace)
    summary = _summary(trace)
    d = Drawing(units="mm", stroke=0.3, font=2.4, title=head,
                desc=", ".join(summary) + "." if summary else "", styles=styles)  # fmt: skip
    d.add(Text(_LEFT, 0.0, head, 3.2, anchor="start", style="label"))
    if summary:
        d.add(Text(_LEFT, 4.5, " · ".join(summary), 2.4, anchor="start", style="muted"))

    top = 12.0
    if overlay is not None:  # the legend
        x = _LEFT + width_mm
        for label, style in reversed(list(zip(labels, ("trace", "overlay"), strict=True))):
            x -= _text_w(label, 2.4) + 2.0
            d.add(Text(x, top - 2.0, label, 2.4, anchor="start", style="muted"))
            d.add(Line(x - 7.0, top - 2.0, x - 1.5, top - 2.0, style=style))
            x -= 10.0
    if expected:
        top += 6.0
    if window_m is not None:
        x0_km, x1_km = window_m[0] / 1000.0, window_m[1] / 1000.0
        if not x1_km > x0_km:
            raise OtdrDrawError(f"window_m must run from a shorter to a longer distance, not "
                                f"{window_m}.")  # fmt: skip
        km_step = _step(x1_km - x0_km, max(2, int(width_mm / 25)))
    else:
        km_step = _step(span_m / 1000.0, max(2, int(width_mm / 25)))
        x0_km, x1_km = 0.0, math.ceil(span_m / 1000.0 / km_step - 1e-9) * km_step

    def x_at(m: float) -> float:
        return _LEFT + (m / 1000.0 - x0_km) / (x1_km - x0_km) * width_mm

    def shown(m: float) -> bool:
        return x0_km - 1e-9 <= m / 1000.0 <= x1_km + 1e-9

    # The dB scale, from the curves in the window.
    curves = [_thin(_clip(s.points, x0_km * 1000, x1_km * 1000)) for s in series]
    values = [y for c in curves for _, y in c]
    lo, hi = (min(values), max(values)) if values else (-1.0, 0.0)
    if hi - lo < 1.0:
        lo, hi = lo - 0.5, hi + 0.5
    db_step = _step(hi - lo, 6)
    lo, hi = math.floor(lo / db_step) * db_step, math.ceil(hi / db_step) * db_step
    bottom = top + _CHART_H

    def y_at(db: float) -> float:
        return top + (hi - db) / (hi - lo) * _CHART_H

    # Grid, axes and their labels.
    v = lo
    while v <= hi + db_step / 2:
        d.add(Line(_LEFT, y_at(v), _LEFT + width_mm, y_at(v), style="grid"))
        d.add(Text(_LEFT - 1.5, y_at(v), _num(v, db_step), 2.2, anchor="end", style="muted"))
        v += db_step
    km = math.ceil(x0_km / km_step - 1e-9) * km_step
    while km <= x1_km + km_step / 2:
        x = x_at(km * 1000.0)
        d.add(Line(x, top, x, bottom, style="grid"))
        d.add(Text(x, bottom + 3.0, _num(km, km_step), 2.2, style="muted"))
        km += km_step
    d.add(Rect(_LEFT, top, width_mm, _CHART_H, style="frame"))
    d.add(Text(_LEFT + width_mm, bottom + 6.5, "km", 2.2, anchor="end", style="muted"))
    d.add(Text(_LEFT - 1.5, top - 3.0, "dB", 2.2, anchor="end", style="muted"))

    if expected:
        y = top - 3.5
        d.add(Text(_LEFT + width_mm + 1.5, y, "design", 2.0, anchor="start", style="muted"))
        for i, e in enumerate(expected):
            if not shown(e.position_m):
                continue
            d.add(Circle(x_at(e.position_m), y, 1.1, style="expected",
                         title=f"Expected {e.kind}: {e.name}, {e.position_m:g} m, "
                               f"up to {e.loss_db:.2f} dB",
                         meta=Meta.of(f"expected-{i}", "otdr-expected", event_kind=e.kind,
                                      position_m=e.position_m, loss_db=e.loss_db)))  # fmt: skip

    # The curves, then the event markers over them.
    for s, curve, style in zip(series, curves, ("trace", "overlay"), strict=False):
        pts = tuple((x_at(m), y_at(db)) for m, db in curve)
        if len(pts) > 1:
            d.add(Polyline(pts, style=style, title=f"{s.label(labels)} trace"))
    for k, (s, checks_k) in enumerate(zip(series, checks, strict=True)):
        prefix = "overlay-event" if k else "event"
        for j, e in enumerate(s.trace.events):
            pos = s.position(e)
            if pos is None or not shown(pos):
                continue
            ck = checks_k[j] if checks_k else None
            failed = ck is not None and ck.passed is False
            x = x_at(pos)
            marker = "fail-marker" if failed else ("overlay-marker" if k else "marker")
            meta = Meta.of(f"{prefix}-{e.index}", "otdr-event", event_kind=e.kind, position_m=pos,
                           loss_db=_opt(e.loss_db), reflectance_db=_opt(e.reflectance_db),
                           result=_result(ck))  # fmt: skip
            d.add(Line(x, top, x, bottom, style=marker, meta=meta))
            mark_y = top + 2.0 if k == 0 else bottom - 2.0
            color = FAIL if failed else (SECONDARY if k else PRIMARY)
            tip = f"{s.label(labels)} event {e.index}: {e.kind}, {pos / 1000:.3f} km"
            if e.is_reflective:
                d.add(Polygon(((x - 1.1, mark_y - 1.0), (x + 1.1, mark_y - 1.0), (x, mark_y + 1.0)),
                              fill=color, stroke=color, width=0.15, title=tip))  # fmt: skip
            else:
                d.add(Circle(x, mark_y, 0.9, fill="#ffffff", stroke=color, width=0.3, title=tip))
            label_y = mark_y + 3.0 if k == 0 else mark_y - 3.0
            d.add(Text(x + 1.0, label_y, str(e.index), 2.0, anchor="start",
                       style="fail" if failed else "label"))  # fmt: skip

    y = bottom + 10.0
    if limits:
        line, ok = _verdict(trace, overlay, checks, limits, labels)
        d.add(Text(_LEFT, y, line, 2.6, anchor="start", style="pass" if ok else "fail"))
        y += 6.0
    if table:
        for s, checks_k in zip(series, checks, strict=True):
            caption = f"{s.label(labels)} events" if overlay is not None else "Events"
            y = _table(d, s, checks_k, caption, y, width_mm) + 4.0
    return d.fit(4)


def plot(trace: Trace, ax=None, *, overlay: Trace | None = None, reverse_overlay: bool = False,
         labels: tuple[str, str] | None = None, limits: Limits | None = None,
         expected: Sequence[testing.Event] | None = None,
         window_m: tuple[float, float] | None = None, descending: bool | None = None,
         end_event: bool = True):  # fmt: skip
    """Draw the trace on a matplotlib ``Axes``: the same curves, events, expected events and
    pass or fail as ``trace_drawing()``, without the event table.

    Parameters
    ----------
    trace
        The trace to draw, as ``otdr.read()`` gives it.
    ax
        The ``Axes`` to draw on; a new figure's by default.
    overlay, reverse_overlay, labels, limits, expected, window_m, descending, end_event
        As for ``trace_drawing()``.

    Returns
    -------
    matplotlib.axes.Axes
        The axes drawn on, so ``ax.figure.savefig("trace.png")`` writes a PNG.

    Raises
    ------
    ImportError
        matplotlib is not installed: ``pip install ictdesigntools[plot]``.
    """
    try:
        import matplotlib.pyplot as plt
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("plot() needs matplotlib: pip install ictdesigntools[plot]") from e

    if labels is None:
        labels = ("A to B", "B to A") if reverse_overlay else ("Trace", "Overlay")
    if ax is None:
        _, ax = plt.subplots(figsize=(10, 4.5))
    series = [_series(trace, descending, False, second=False)]
    if overlay is not None:
        series.append(_series(overlay, descending, reverse_overlay, second=True))
    lo_m, hi_m = window_m if window_m is not None else (0.0, math.inf)
    for k, (s, color) in enumerate(zip(series, (PRIMARY, SECONDARY), strict=False)):
        curve = _thin(_clip(s.points, lo_m, hi_m), columns=4000)
        if curve:
            ax.plot([m / 1000 for m, _ in curve], [v for _, v in curve], color=color,
                    linewidth=0.8, label=labels[k])  # fmt: skip
        cks = check(s.trace, limits, end_event=end_event) if limits else None
        for j, e in enumerate(s.trace.events):
            pos = s.position(e)
            if pos is None or not lo_m <= pos <= hi_m:
                continue
            failed = cks is not None and cks[j].passed is False
            c = FAIL if failed else color
            ax.axvline(pos / 1000, color=c, linewidth=0.6, linestyle="--", alpha=0.7)
            ax.annotate(str(e.index), (pos / 1000, 1.0 if k == 0 else 0.0),
                        xycoords=("data", "axes fraction"), xytext=(3, -10 if k == 0 else 4),
                        textcoords="offset points", color=c, fontsize=8)  # fmt: skip
    for e in expected or ():
        if lo_m <= e.position_m <= hi_m:
            ax.plot([e.position_m / 1000], [1.0], marker="o", markerfacecolor="white",
                    markeredgecolor=MUTED, transform=ax.get_xaxis_transform(),
                    clip_on=False)  # fmt: skip
    if window_m is not None:
        ax.set_xlim(lo_m / 1000, hi_m / 1000)
    ax.set_xlabel("km")
    ax.set_ylabel("dB")
    ax.set_title(_heading(trace), loc="left", fontsize=10)
    ax.grid(True, color=GRID, linewidth=0.5)
    if overlay is not None:
        ax.legend(loc="upper right", fontsize=8)
    if limits:
        checks = [check(s.trace, limits, end_event=end_event) for s in series]
        line, ok = _verdict(trace, overlay, checks, limits, labels)
        ax.text(0.0, -0.2, line, transform=ax.transAxes, color=PASS if ok else FAIL, fontsize=8)
    return ax


# --- the series drawn -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Series:
    trace: Trace
    points: list[tuple[float, float]]  # (m, dB), every sample, in distance order
    reverse: bool
    end_m: float  # the distance mirrored about, when reversed
    span_m: float
    second: bool

    def position(self, e: Event) -> float | None:
        if e.position_m is None or not math.isfinite(e.position_m):
            return None
        return self.end_m - e.position_m if self.reverse else e.position_m

    def label(self, labels: tuple[str, str]) -> str:
        return labels[1] if self.second else labels[0]


def _series(t: Trace, descending: bool | None, reverse: bool, *, second: bool) -> _Series:
    db, dist = t.samples_db, t.distances_m
    n = min(len(db), len(dist))
    positions = [e.position_m for e in t.events if e.position_m is not None
                 and math.isfinite(e.position_m)]  # fmt: skip
    length_m = dist[n - 1] if n else 0.0
    end_m = positions[-1] if positions else length_m
    if n and _falls(db, n, end_m, dist, descending) is False:
        db = [-v for v in db]
    pts = [(dist[i], db[i]) for i in range(n)]
    if reverse:
        pts = [(end_m - m, v) for m, v in reversed(pts) if m <= end_m]
    span_m = max([length_m if not reverse else end_m, *positions], default=0.0)
    return _Series(t, pts, reverse, end_m, span_m, second)


def _falls(db, n: int, end_m: float, dist, descending: bool | None) -> bool:
    """Whether the level falls along the fiber: given, or guessed from the backscatter between
    the launch and the end (5 to 15 percent of the way, against 75 to 85 percent)."""
    if descending is not None:
        return descending
    stop = n
    if end_m > 0:
        stop = max(2, min(n, sum(1 for i in range(n) if dist[i] <= end_m)))
    a = [db[i] for i in range(int(stop * 0.05), max(int(stop * 0.15), int(stop * 0.05) + 1))]
    b = [db[i] for i in range(int(stop * 0.75), max(int(stop * 0.85), int(stop * 0.75) + 1))]
    if not a or not b:
        return True
    return median(b) <= median(a)


def _clip(points, lo_m: float, hi_m: float) -> list[tuple[float, float]]:
    """The points in [lo_m, hi_m], with the curve cut where it crosses either edge."""
    out: list[tuple[float, float]] = []
    prev = None
    for p in points:
        inside = lo_m <= p[0] <= hi_m
        if prev is not None and inside != (lo_m <= prev[0] <= hi_m) and p[0] != prev[0]:
            edge = lo_m if min(p[0], prev[0]) < lo_m else hi_m
            t = (edge - prev[0]) / (p[0] - prev[0])
            out.append((edge, prev[1] + t * (p[1] - prev[1])))
        if inside:
            out.append(p)
        prev = p
    return out


def _thin(points: list[tuple[float, float]], columns: int = 1200) -> list[tuple[float, float]]:
    """At most two points per column, the lowest and the highest in the order they come, so
    reflections and dead zones survive."""
    n = len(points)
    if n <= 2 * columns:
        return points
    out: list[tuple[float, float]] = []
    for c in range(columns):
        i0, i1 = c * n // columns, (c + 1) * n // columns
        lo_i = hi_i = i0
        for i in range(i0, i1):
            if points[i][1] < points[lo_i][1]:
                lo_i = i
            elif points[i][1] > points[hi_i][1]:
                hi_i = i
        out.extend(points[i] for i in sorted({lo_i, hi_i}))
    return out


# --- text ----------------------------------------------------------------------------------------


def _heading(t: Trace) -> str:
    parts = ["OTDR trace"]
    if t.wavelength_nm is not None:
        parts.append(f"{t.wavelength_nm:g} nm")
    if t.pulse_width_ns is not None:
        parts.append(f"{t.pulse_width_ns:g} ns pulse")
    return ", ".join(parts)


def _summary(t: Trace) -> list[str]:
    out = []
    if t.span_m is not None:
        out.append(f"span {t.span_m / 1000:.3f} km")
    if t.total_loss_db is not None:
        out.append(f"total loss {t.total_loss_db:.2f} dB")
    if t.orl_db is not None:
        out.append(f"ORL {t.orl_db:.1f} dB")
    if t.group_index is not None:
        out.append(f"IOR {t.group_index:.4f}")
    inst = " ".join(p for p in (t.instrument.maker, t.instrument.model) if p)
    if inst:
        out.append(inst)
    return out


def _verdict(trace, overlay, checks, limits: Limits, labels) -> tuple[str, bool]:
    parts, ok = [], True
    for k, (t, cks) in enumerate(zip((trace, overlay), checks, strict=False)):
        if t is None:
            continue
        checked = [c for c in cks if c.passed is not None]
        failed = [c for c in checked if not c.passed]
        ok = ok and not failed
        who = f"{labels[k]}: " if overlay is not None else ""
        text = (f"{len(failed)} of {len(checked)} events fail" if failed
                else f"{len(checked)} events pass")  # fmt: skip
        if limits.total_loss_db is not None and t.total_loss_db is not None:
            passes = t.total_loss_db <= limits.total_loss_db
            ok = ok and passes
            verb = "passes" if passes else "fails"
            text += f"; total loss {t.total_loss_db:.2f} dB {verb} ({limits.total_loss_db:.2f} dB)"
        parts.append(who + text)
    return ("PASS" if ok else "FAIL") + ": " + ". ".join(parts) + ".", ok


_COLUMNS = (  # heading, x as a share of the width, anchor
    ("#", 0.0, "start"), ("km", 0.12, "end"), ("Kind", 0.16, "start"), ("Loss dB", 0.42, "end"),
    ("Refl. dB", 0.54, "end"), ("dB/km", 0.66, "end"), ("Result", 0.70, "start"),
)  # fmt: skip


def _table(d: Drawing, s: _Series, cks, caption: str, y: float, width_mm: float) -> float:
    d.add(Text(_LEFT, y, caption, 2.6, anchor="start", style="label"))
    y += _ROW
    for head, share, anchor in _COLUMNS:
        if head == "Result" and cks is None:
            continue
        d.add(Text(_LEFT + share * width_mm, y, head, 2.2, anchor=anchor, style="muted"))
    d.add(Line(_LEFT, y + 1.8, _LEFT + width_mm, y + 1.8, style="grid"))
    if not s.trace.events:
        y += _ROW
        d.add(Text(_LEFT, y, "The trace has no events.", 2.2, anchor="start", style="muted"))
    for j, e in enumerate(s.trace.events):
        y += _ROW
        ck = cks[j] if cks else None
        pos = s.position(e)
        cells = [
            str(e.index),
            _DASH if pos is None else f"{pos / 1000:.3f}",
            e.kind,
            _fmt(e.loss_db, 2),
            _fmt(e.reflectance_db, 1),
            _fmt(e.slope_db_per_km, 3),
        ]
        if cks is not None:
            cells.append(_result(ck) + (f": {'; '.join(ck.reasons)}" if ck and ck.reasons else ""))
        style = "fail" if ck is not None and ck.passed is False else "label"
        for (_, share, anchor), cell in zip(_COLUMNS, cells, strict=False):
            d.add(Text(_LEFT + share * width_mm, y, cell, 2.2, anchor=anchor, style=style))
    return y


def _result(ck: EventCheck | None) -> str:
    if ck is None or ck.passed is None:
        return _DASH
    return "pass" if ck.passed else "fail"


def _fmt(v: float | None, places: int) -> str:
    if v is None or not math.isfinite(v):
        return _DASH
    return f"{v:.{places}f}"


def _opt(v: float | None) -> str:
    return "" if v is None or not math.isfinite(v) else f"{v:g}"


def _num(v: float, step: float) -> str:
    places = max(0, -math.floor(math.log10(step) + 1e-9)) if step < 1 else 0
    return f"{v:.{places}f}".replace("-0", "0") if abs(v) < step / 2 else f"{v:.{places}f}"


def _step(span: float, ticks: int) -> float:
    """A tick step of 1, 2 or 5 times a power of ten giving about ``ticks`` ticks."""
    if span <= 0:
        return 1.0
    raw = span / ticks
    p = 10 ** math.floor(math.log10(raw))
    return next(m * p for m in (1, 2, 5, 10) if m * p >= raw)


def _text_w(text: str, size: float) -> float:
    from ...draw import text_width

    return text_width(text, size)
