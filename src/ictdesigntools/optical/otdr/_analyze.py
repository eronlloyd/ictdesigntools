"""Finding events in a trace's samples: the instrument's event table worked out again.

``analyze()`` reads only the samples and the settings (sample spacing, pulse width, group
index, backscatter coefficient), so it gives the same answer whoever made the file. It slides
a pair of least-squares windows along the curve, one on each side of a gap as long as the
pulse, and marks a step where the two lines disagree at the gap by more than the noise and the
loss threshold allow, and a reflection where the curve rises above both. Each event's loss is
then fitted again by least squares (LSA) over the whole sections on either side of it, each
section's slope is its attenuation, and the first event that falls by the end-of-fiber
threshold or more ends the fiber.

The noise on each window comes from its own residuals, so a quiet trace finds small splices
and a noisy one doesn't report its noise as events. Events closer to the start than the pulse
and one window (the dead zone) can't be found: that is what a launch cord is for.
"""

import math
from array import array
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import accumulate

from ._layout import Layout, library_layout
from ._model import Event, OtdrError, Trace

SPEED_OF_LIGHT_M_PER_S = 299_792_458.0
REFLECTIVE, NON_REFLECTIVE, END = "reflective", "non-reflective", "end of fiber"
FOUND = "found by analysis"
DEFAULT_BACKSCATTER_DB = -80.0  # a typical single-mode coefficient for a 1 ns pulse
SIGMAS = 5.0  # how far above its noise a step or a peak must stand
PEAK_MIN_DB = 0.3  # the least rise taken for a reflection, so a gainer is not one


@dataclass(frozen=True, slots=True)
class Section:
    """The fiber between two events, with its least-squares attenuation."""

    start_m: float
    stop_m: float
    db_per_km: float | None  # None when the section is too short to fit

    @property
    def length_m(self) -> float:
        return self.stop_m - self.start_m


@dataclass(frozen=True, slots=True)
class Analysis:
    """What ``analyze()`` found: the events (the end of the fiber last, when there is one), the
    sections between them, and the noise it judged against."""

    events: tuple[Event, ...]
    sections: tuple[Section, ...]
    end_m: float | None
    noise_db: float  # the samples' standard deviation about the fitted line, median of windows
    total_loss_db: float | None  # from 0 m to the last group of events, the end's

    def apply(self, trace: Trace) -> Trace:
        """``trace`` with these events in place of the instrument's, for ``compare()`` and
        ``draw``. ``write()`` still writes the file's own event table."""
        return replace(trace, events=self.events)


def analyze(
    trace: Trace,
    *,
    loss_threshold_db: float | None = None,
    reflectance_threshold_db: float | None = None,
    end_threshold_db: float | None = None,
    layout: Layout | None = None,
) -> Analysis:
    """Find the events in ``trace``'s samples.

    Parameters
    ----------
    trace
        A trace read with its samples.
    loss_threshold_db, reflectance_threshold_db, end_threshold_db
        The smallest step to report, the weakest reflection to report and the step that ends
        the fiber; by default the file's own thresholds, else 0.05 dB, -65 dB and 3 dB.
    layout
        The field table the trace was read with, to find its thresholds and backscatter
        coefficient; the library's by default.

    Raises
    ------
    OtdrError
        The trace has no samples, or no sample spacing to place them.

    Examples
    --------
    >>> from ictdesigntools.optical import otdr
    >>> t = otdr.synthesize([otdr.SyntheticEvent(1000.0, 0.3),
    ...                      otdr.SyntheticEvent(1500.0, 0.5, -50.0)], 2000.0, seed=1)
    >>> found = otdr.analyze(t)
    >>> [(round(e.position_m), e.kind, round(e.loss_db, 2)) for e in found.events[:-1]]
    [(1000, 'non-reflective', 0.3), (1500, 'reflective', 0.5)]
    >>> round(found.end_m), round(found.events[1].reflectance_db)
    (2000, -50)
    >>> [round(s.db_per_km, 2) for s in found.sections]
    [0.33, 0.33, 0.33]
    """
    y = trace.samples_db
    if not y:
        raise OtdrError("the trace has no samples to analyze: read it with samples=True")
    dx = trace.sample_spacing_m
    if not dx:
        raise OtdrError("the trace gives no sample spacing to place its samples")
    table = layout if layout is not None else library_layout()
    loss_thr = _given(loss_threshold_db, _setting(trace, table, "loss_threshold_db"), 0.05)
    refl_thr = _given(reflectance_threshold_db,
                      _setting(trace, table, "reflectance_threshold_db"), -65.0)  # fmt: skip
    end_thr = _given(end_threshold_db, _setting(trace, table, "end_of_fiber_threshold_db"), 3.0)
    pulse_ns = trace.pulse_width_ns or 0.0
    backscatter = _setting(trace, table, "backscatter_db")
    if backscatter is None or not -100.0 < -abs(backscatter) < -50.0:
        backscatter = DEFAULT_BACKSCATTER_DB
    backscatter = -abs(backscatter)
    peak_ref_db = backscatter + 10 * math.log10(max(pulse_ns, 1e-3))

    pulse_m = SPEED_OF_LIGHT_M_PER_S * pulse_ns * 1e-9 / (trace.group_index or 1.4682) / 2
    p = max(1, math.ceil(pulse_m / dx))
    plain = _Fit(y)
    # The front panel's reflection and its tail: from its top, three pulses on.
    top = max(range(min(len(y), 4 * (p + 1))), key=lambda i: y[i])
    start = top + 3 * (p + 1)
    # A first look with a gap of one pulse measures how far the instrument smears a step;
    # the events are then found again with a gap that wide.
    first = _Pass(y, plain, start, p + 1, loss_thr)
    gap = max(p + 1, min(first.response(y, end_thr) + 1, 4 * (p + 1)))
    found = first if gap == p + 1 else _Pass(y, plain, start, gap, loss_thr)
    places = found.places()
    lines = found.lines(places)
    places = found.refine(y, places, lines)
    lines = found.lines(places)
    # The end of the fiber: the first event after which the curve stays the end-of-fiber
    # threshold or more below the line before it (a median, as the fall into the noise can
    # be slow).
    end_drop = None
    for k, (i, last) in enumerate(places):
        before = next((ln for ln in reversed(lines[: k + 1]) if ln is not None), None)
        tail = max(i, last) + gap
        stop = places[k + 1][0] - gap if k + 1 < len(places) else len(y)
        after = sorted(y[tail : min(stop, tail + found.width)])
        if before is not None and len(after) >= 3:
            drop = before.at(i)[0] - after[len(after) // 2]
            if drop >= end_thr:
                places, end_drop = places[: k + 1], drop
                break
    # Steps whose loss, fitted over whole sections, is under the threshold aren't events.
    lines = found.lines(places)
    for _ in range(3):
        keep = []
        for k, (i, last) in enumerate(places):
            before, after = lines[k], lines[k + 1]
            small = (last < 0 and before is not None and after is not None
                     and abs(before.at(i)[0] - after.at(i)[0]) < loss_thr)  # fmt: skip
            if not small or (end_drop is not None and k == len(places) - 1):
                keep.append((i, last))
        if len(keep) == len(places):
            break
        places = keep
        lines = found.lines(places)
    if end_drop is not None and lines[-2] is not None and lines[-1] is not None:
        # A clean fit into the noise floor measures the end's fall better than a median.
        i = places[-1][0]
        fitted = lines[-2].at(i)[0] - lines[-1].at(i)[0]
        if fitted >= end_thr:
            end_drop = fitted

    # Events too close for a line between them form a group: its loss is known only as a whole,
    # and goes on its first event (on its last, the end of the fiber, if it ends the fiber).
    events: list[Event] = []
    sections: list[Section] = []
    end_m = total = None
    ref = lines[0]
    k = 0
    while k < len(places) and end_m is None:
        j = k
        while j + 1 < len(places) and lines[j + 1] is None:
            j += 1
        after = lines[j + 1]
        drop = None
        ends = end_drop is not None and j == len(places) - 1
        if ends and k == j:
            drop = end_drop
        elif ref is not None and (after is not None or ends):
            level = after.at(places[j][0])[0] if not ends else ref.at(places[j][0])[0] - end_drop
            drop = ref.at(places[k][0])[0] - level
        for m in range(k, j + 1):
            i, last = places[m]
            loss = drop if m == (j if ends else k) else None
            before = lines[m] or (ref if m == k else None)
            is_end = ends and m == j
            reflectance = None
            if last >= 0:
                base = before.at(i)[0] if before is not None else y[max(0, i - 1)]
                height = max(y[i : last + 1]) - base
                if height > 0:
                    reflectance = peak_ref_db + 10 * math.log10(10 ** (height / 5) - 1)
            reflects = reflectance is not None and (is_end or reflectance >= refl_thr)
            slope = lines[m].slope_db_per_km(dx) if lines[m] is not None else None
            sections.append(Section(places[m - 1][0] * dx if m else start * dx, i * dx, slope))
            kind = REFLECTIVE if reflects else NON_REFLECTIVE
            kinds = (kind, END, FOUND) if is_end else (kind, FOUND)
            events.append(
                Event(
                    len(events) + 1,
                    i * dx,
                    kind,
                    None if loss is None else round(loss, 3),
                    None if reflectance is None else round(reflectance, 2),
                    None if slope is None else round(slope, 3),
                    kinds=kinds,
                )
            )
            if is_end:
                end_m = i * dx
                if lines[0] is not None:
                    total = round(lines[0].at(0)[0] - ref.at(places[k][0])[0], 3)
        ref = after
        k = j + 1
    if end_m is None:
        last_line = lines[-1]
        sections.append(Section(places[-1][0] * dx if places else start * dx,
                                (len(y) - 1) * dx,
                                last_line.slope_db_per_km(dx) if last_line else None))  # fmt: skip
    stop = round(end_m / dx) if end_m is not None else len(y)
    sigmas = [s for i, s in found.sigmas if i < stop]
    noise_db = _median(sigmas) if sigmas else 0.0
    return Analysis(tuple(events), tuple(sections), end_m, round(noise_db, 4), total)


class _Pass:
    """Reflections and steps found with one gap: the samples either side of an event that its
    pulse smears, left out of the lines that measure it."""

    def __init__(self, y: array, plain: _Fit, start: int, gap: int, loss_thr: float) -> None:
        n = len(y)
        self.n, self.start, self.gap = n, start, gap
        self.width = width = max(20, 4 * gap)
        # Reflections: samples that rise above the line through the samples before them.
        rising = []
        for i in range(start + 3 + gap, n):
            left = plain.line(max(start, i - gap - width), i - gap)
            if left is None:
                continue
            base, var = left.at(i)
            if y[i] - base > max(PEAK_MIN_DB, SIGMAS * math.sqrt(var + left.sigma**2)):
                rising.append(i)
        self.peaks = [(run[0], run[-1]) for run in _runs(rising)]
        mask = [i < start for i in range(n)]
        for first, last in self.peaks:
            for i in range(first, min(n, last + gap)):
                mask[i] = True
        self.fit = fit = _Fit(y, mask)
        # Steps: where the lines either side of the gap, reflections left out, disagree.
        self.d = d = [0.0] * n
        marked = []
        self.sigmas: list[tuple[int, float]] = []
        for i in range(start + 3, n - 3):
            left = fit.line(i - gap - width, i - gap)
            right = fit.line(i + gap, i + gap + width)
            if left is None or right is None:
                continue
            at_l, var_l = left.at(i)
            at_r, var_r = right.at(i)
            d[i] = at_l - at_r
            self.sigmas.append((i, left.sigma))
            if abs(d[i]) > max(loss_thr, SIGMAS * math.sqrt(var_l + var_r)):
                marked.append(i)
        # The strongest step first; each other one is judged again with its windows stopped
        # short of the events already found, so the edge of a big step's window isn't taken
        # for another.
        taken = [(first - gap, last + gap) for first, last in self.peaks]
        self.steps: list[int] = []
        is_marked = set(marked)
        for i in sorted(marked, key=lambda j: -abs(d[j])):
            if any(lo <= i <= hi for lo, hi in taken):
                continue
            floor_ = max([hi + 1 for lo, hi in taken if hi < i], default=start)
            ceiling = min([lo for lo, hi in taken if lo > i], default=n)
            left = fit.line(max(floor_, i - gap - width), i - gap)
            right = fit.line(i + gap, min(ceiling, i + gap + width))
            if left is None or right is None or min(left.n, right.n) < width // 2:
                continue
            at_l, var_l = left.at(i)
            at_r, var_r = right.at(i)
            if abs(at_l - at_r) <= max(loss_thr, SIGMAS * math.sqrt(var_l + var_r)):
                continue
            lo = hi = i
            while lo - 1 in is_marked and abs(d[lo - 1]) >= 0.5 * abs(d[i]):
                lo -= 1
            while hi + 1 in is_marked and abs(d[hi + 1]) >= 0.5 * abs(d[i]):
                hi += 1
            at = (lo + hi + 1) // 2
            self.steps.append(at)
            taken.append((at - gap, at + gap))

    def places(self) -> list[tuple[int, int]]:
        """Each reflection (its first and last sample), and each step that isn't one's loss
        (its sample and -1), in order."""
        gap = self.gap
        out = list(self.peaks)
        for i in self.steps:
            if not any(first - gap <= i <= last + gap for first, last in self.peaks):
                out.append((i, -1))
        return sorted(out)

    def lines(self, places: list[tuple[int, int]]) -> list[_Line | None]:
        """The line through each section: from the start to the first event, between each
        pair, and from the last to the end of the samples."""
        tails = [self.start - self.gap] + [max(i, last) for i, last in places]
        out = []
        for k in range(len(places) + 1):
            stop = places[k][0] - self.gap + 1 if k < len(places) else self.n
            out.append(self.fit.line(tails[k] + self.gap, stop))
        return out

    def refine(self, y: array, places, lines) -> list[tuple[int, int]]:
        """Move each step to where the curve leaves the line before it, as an instrument
        places an event, rather than the middle of the smeared step."""
        out = []
        for k, (i, last) in enumerate(places):
            before, after = lines[k], lines[k + 1]
            if last >= 0 or before is None or after is None:
                out.append((i, last))
                continue
            loss = before.at(i)[0] - after.at(i)[0]
            limit = max(0.05 * abs(loss), 3 * before.sigma) * math.copysign(1, loss)
            j = max(self.start, i - self.gap)
            stop = min(i + self.gap, len(y) - 2)
            while j < stop and not (_off(before, y, j, limit) and _off(before, y, j + 1, limit)):
                j += 1
            out.append((max(self.start, j - 1), -1))
        return out

    def response(self, y: array, end_thr: float) -> int:
        """How many samples the instrument smears its strongest clear step (short of the end)
        over: from where the curve leaves the line before it to where it meets the line
        after it."""
        places = self.places()
        lines = self.lines(places)
        best = None
        for k, (i, last) in enumerate(places):
            if last >= 0:
                continue
            before = self.fit.line(i - 4 * self.gap - self.width, i - 4 * self.gap)
            after = self.fit.line(i + 4 * self.gap, i + 4 * self.gap + self.width)
            if before is None or after is None or lines[k] is None:
                continue
            loss = before.at(i)[0] - after.at(i)[0]
            if not 10 * max(before.sigma, after.sigma, 1e-3) <= abs(loss) < end_thr:
                continue
            if best is None or abs(loss) > abs(best[1]):
                best = (i, loss, before, after)
        if best is None:
            return 0
        i, loss, before, after = best
        sign = math.copysign(1, loss)
        lo = i
        while lo > i - 4 * self.gap and (before.at(lo - 1)[0] - y[lo - 1]) * sign > 0.1 * abs(loss):
            lo -= 1
        hi = i
        while hi < i + 4 * self.gap and (y[hi + 1] - after.at(hi + 1)[0]) * sign > 0.1 * abs(loss):
            hi += 1
        return hi - lo


# --- pieces ------------------------------------------------------------------------------------


def _given(value: float | None, from_file: float | None, default: float) -> float:
    if value is not None:
        return value
    return from_file if from_file else default


def _setting(trace: Trace, table: Layout, role: str) -> float | None:
    """A setting by its role in the field table, as the file wrote it."""
    for f in table.fields:
        if f.group is None and (f.maps_to == role or f.role == role):
            v = trace.fields.get(f.block, {}).get(f.name)
            if isinstance(v, tuple) and v:
                v = v[0]
            if isinstance(v, int | float) and not isinstance(v, bool):
                return float(v)
    return None


def _off(line: _Line, y: array, j: int, limit: float) -> bool:
    """Whether sample ``j`` has left ``line`` by more than ``limit`` (signed: below it for a
    loss, above it for a gain)."""
    gone = line.at(j)[0] - y[j]
    return gone > limit if limit > 0 else gone < limit


def _runs(indexes: list[int], slack: int = 1) -> list[list[int]]:
    """Runs of indexes no more than ``slack`` apart."""
    out: list[list[int]] = []
    for i in indexes:
        if out and i - out[-1][-1] <= slack:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _median(values: list[float]) -> float:
    s = sorted(values)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


@dataclass(frozen=True, slots=True)
class _Line:
    """A least-squares line through samples ``a`` to ``b - 1``, in sample units."""

    n: int
    mean_x: float
    mean_y: float
    slope: float
    sxx: float  # sum of squares of x about its mean
    sigma: float  # residual standard deviation

    def at(self, x: float) -> tuple[float, float]:
        """The line's value at ``x`` and that value's variance."""
        dx = x - self.mean_x
        var = self.sigma**2 * (1 / self.n + (dx * dx / self.sxx if self.sxx else 0.0))
        return self.mean_y + self.slope * dx, var

    def slope_db_per_km(self, spacing_m: float) -> float:
        return -self.slope / spacing_m * 1000


class _Fit:
    """Least-squares lines over any run of samples in constant time, from running sums. Masked
    samples (the reflections, the launch) are left out of every line."""

    def __init__(self, y: array, mask: Sequence[bool] = ()) -> None:
        w = [0.0 if (mask and mask[i]) else 1.0 for i in range(len(y))]
        self.w = [0.0, *accumulate(w)]
        self.sx = [0.0, *accumulate(i * w[i] for i in range(len(y)))]
        self.sxx = [0.0, *accumulate(i * i * w[i] for i in range(len(y)))]
        self.sy = [0.0, *accumulate(w[i] * v for i, v in enumerate(y))]
        self.syy = [0.0, *accumulate(w[i] * v * v for i, v in enumerate(y))]
        self.sxy = [0.0, *accumulate(i * w[i] * v for i, v in enumerate(y))]

    def line(self, a: int, b: int) -> _Line | None:
        """The line through the unmasked samples ``a`` to ``b - 1``; None under 3 of them."""
        a, b = max(0, a), min(len(self.w) - 1, b)
        if b - a < 3:
            return None
        n = self.w[b] - self.w[a]
        if n < 3:
            return None
        sx, sy = self.sx[b] - self.sx[a], self.sy[b] - self.sy[a]
        mx, my = sx / n, sy / n
        sxx = self.sxx[b] - self.sxx[a] - n * mx * mx
        sxy_c = self.sxy[b] - self.sxy[a] - n * mx * my
        slope = sxy_c / sxx if sxx > 1e-12 else 0.0
        ss = max(0.0, self.syy[b] - self.syy[a] - n * my * my - slope * sxy_c)
        return _Line(n, mx, my, slope, sxx, math.sqrt(ss / (n - 2)))
