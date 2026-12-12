"""Charts drawn with the drawing engine: bar charts (grouped, stacked, across or up) and line
charts, with axes, ticks, gridlines, a legend, a title and notes.

A chart is a frozen description: categories (or x values), one or more ``Series`` and an
``Axis`` for the values. ``drawing()`` gives a ``Drawing`` of exactly ``width_mm`` by
``height_mm``, which writes to SVG, PDF, PNG and DXF like any other; ``group(x, y)`` places the
chart in a drawing of your own, next to a schematic or a plan, with ``layers()`` to declare.

Every part goes on a layer, so a PDF viewer or Inkscape can show and hide it: gridlines and
the baseline on ``"grid"``, tick and category labels on ``"grid/labels"``, each series on
``"data/<series>"`` with its value labels on ``"data/<series>/labels"``, the title and
legend on ``"labels"`` and the notes on ``"notes"``. Each bar and point carries a ``title``
(hover text) and a ``Meta`` of kind ``"bar"`` or ``"point"``, so ``to_svg(interactive=True)``
can make it selectable.

Series take the hues of ``PALETTE`` in order, never cycled: past eight series, fold the rest
into "Other" or draw several charts. Two measures on different scales are two charts, side by
side with ``group``, never one chart with two value axes.

The engine has no dependencies, so neither do charts. For statistical plots (histograms,
scatter fits, error bars) use matplotlib and keep these for figures that belong with the
drawings.

>>> from ictdesigntools.draw.chart import BarChart, Series
>>> c = BarChart(("MDA", "HDA", "EDA"), (Series("Racks", (4, 12, 96)),), title="Racks by area")
>>> d = c.drawing()
>>> d.view
(-4.0, -4.0, 168.0, 98.0)
>>> sorted({layer for _, _, layer in d.walk()})
['data/racks', 'grid', 'grid/labels', 'labels']
"""

import math
import re
from dataclasses import KW_ONLY, dataclass, field

from ..errors import ICTDesignError
from .drawing import INK, MUTED, PAPER, STANDARD_LAYERS, Drawing, Layer, annotation
from .shapes import Circle, Group, Line, Meta, Polyline, Rect, Text
from .text import text_width, truncate, wrap
from .transform import translate

# The categorical hues, in the order series take them: blue, orange, aqua, yellow, magenta,
# green, violet and red, ordered so neighbors stay apart for color-blind readers.
PALETTE = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2",
           "#ec4647")  # fmt: skip
GRID = "#dedcd6"  # gridlines: recessive, under the data

__all__ = [
    "PALETTE", "ChartError", "Axis", "Series", "BarChart", "LineChart", "nice_ticks",
]  # fmt: skip


class ChartError(ICTDesignError):
    """A chart that cannot be drawn as described."""


@dataclass(frozen=True, slots=True)
class Axis:
    """A value scale: its ``title`` (with the unit, such as ``"Load (kW)"``), its range and
    ticks.

    ``lo`` and ``hi`` fix the range; left as None, the range runs from the data to the
    nearest round tick (and a bar chart's always includes zero). ``ticks`` fixes the tick
    values; empty, about ``count`` round ones are chosen by ``nice_ticks``. ``format`` writes
    a tick, and a bar's value label, from its value. ``grid`` draws a gridline at each tick.
    """

    title: str = ""
    lo: float | None = None
    hi: float | None = None
    ticks: tuple[float, ...] = ()
    format: str = "{:g}"
    count: int = 5
    grid: bool = True

    def text(self, value: float) -> str:
        """``value`` written as this axis writes its ticks."""
        return self.format.format(value)


@dataclass(frozen=True, slots=True)
class Series:
    """A named run of values, one for each category (or x value); None leaves a gap.

    ``color`` overrides the series' place in ``PALETTE``. In a bar chart, ``colors`` sets a
    fill for each bar (None keeps the series color), for instance to mark provisional values
    paler, and ``labels`` replaces each bar's value label. ``dash`` draws a line dashed.
    """

    name: str
    values: tuple[float | None, ...]
    color: str | None = None
    colors: tuple[str | None, ...] = ()
    labels: tuple[str, ...] = ()
    dash: bool = False

    def __post_init__(self):
        for name in ("values", "colors", "labels"):
            object.__setattr__(self, name, tuple(getattr(self, name)))


def nice_ticks(lo: float, hi: float, count: int = 5) -> tuple[float, ...]:
    """About ``count`` round tick values (steps of 1, 2, 2.5 or 5 times a power of ten) that
    cover ``lo`` to ``hi``.

    >>> nice_ticks(0, 96)
    (0, 25, 50, 75, 100)
    >>> nice_ticks(-3.2, 7.9, 4)
    (-5, 0, 5, 10)
    >>> nice_ticks(0.12, 0.31)
    (0.1, 0.15, 0.2, 0.25, 0.3, 0.35)
    """
    if count < 2:
        raise ChartError(f"Ask for at least 2 ticks, not {count}.")
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ChartError(f"Ticks need a finite range, not {lo} to {hi}.")
    lo, hi = min(lo, hi), max(lo, hi)
    if hi == lo:
        pad = abs(lo) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    raw = (hi - lo) / (count - 1)
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw * 0.999)
    first, last = math.floor(lo / step + 1e-9), math.ceil(hi / step - 1e-9)
    digits = max(0, -math.floor(math.log10(step)) + 2)
    return tuple(_tidy(round(i * step, digits)) for i in range(first, last + 1))


def _tidy(x: float) -> float:
    """Whole numbers as int, so ticks print as ``20``, not ``20.0``; no negative zero."""
    return int(x) if x == int(x) else x


def _scale(axis: Axis, lo: float, hi: float) -> tuple[float, float, tuple[float, ...]]:
    """The range drawn and its ticks, for data from ``lo`` to ``hi``."""
    lo = axis.lo if axis.lo is not None else lo
    hi = axis.hi if axis.hi is not None else hi
    ticks = tuple(axis.ticks) or nice_ticks(lo, hi, axis.count)
    if axis.lo is None:
        lo = min(lo, ticks[0])
    if axis.hi is None:
        hi = max(hi, ticks[-1])
    if hi <= lo:
        raise ChartError(f"The axis runs from {lo} to {hi}; give a hi above lo.")
    eps = (hi - lo) * 1e-9
    return lo, hi, tuple(t for t in ticks if lo - eps <= t <= hi + eps)


def _slug(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "series"
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    taken.add(slug)
    return slug


@dataclass(frozen=True, slots=True, kw_only=True)
class _Chart:
    """What every chart shares: its frame, header, legend and notes."""

    title: str = ""
    notes: tuple[str, ...] = ()
    legend: bool | None = None  # None: a legend when there are two series or more
    width_mm: float = 160.0
    height_mm: float = 90.0
    font_mm: float = 2.5

    def _check(self, n: int, what: str) -> None:
        if not self.series:
            raise ChartError("A chart needs at least one series.")
        if len(self.series) > len(PALETTE) and any(s.color is None for s in self.series):
            raise ChartError(f"{len(self.series)} series is more than the {len(PALETTE)} "
                             "colors of the palette: fold the smallest into 'Other', draw "
                             "several charts, or give each series a color.")  # fmt: skip
        for s in self.series:
            for field_name in ("values", "colors", "labels"):
                got = len(getattr(s, field_name))
                if got != n and (got or field_name == "values"):
                    need = n
                    raise ChartError(f"Series {s.name!r} has {got} {field_name} for {need} "
                                     f"{what}; give one for each.")  # fmt: skip

    def colors(self) -> tuple[str, ...]:
        """Each series' color: its own, else its place in ``PALETTE``."""
        return tuple(s.color or PALETTE[i % len(PALETTE)] for i, s in enumerate(self.series))

    def slugs(self) -> tuple[str, ...]:
        """Each series' layer name under ``"data"``, from its name."""
        taken: set[str] = set()
        return tuple(_slug(s.name, taken) for s in self.series)

    def layers(self) -> dict[str, Layer]:
        """The layers the chart uses, in order, bottom to top, for ``Drawing.layers``: the
        grid, the data (a sublayer for each series), then labels and notes."""
        out = {"grid": STANDARD_LAYERS["grid"], "data": Layer(3, label="Data")}
        for s, slug in zip(self.series, self.slugs(), strict=True):
            out[f"data/{slug}"] = Layer(3, label=s.name)
        return out | {"labels": STANDARD_LAYERS["labels"], "notes": STANDARD_LAYERS["notes"]}

    def items(self) -> list:
        """The chart's shapes, its top-left corner at the origin."""
        raise NotImplementedError

    def group(self, x: float = 0.0, y: float = 0.0) -> Group:
        """The chart as a group with its top-left corner at (x, y), to place in a drawing of
        your own (add ``layers()`` to its ``layers``)."""
        return Group(tuple(self.items()), translate(x, y), title=self.title)

    def drawing(self, margin_mm: float = 4.0) -> Drawing:
        """The chart on a drawing of its own, framed with ``margin_mm`` around it."""
        d = Drawing(title=self.title, layers=self.layers()).add(*self.items())
        m = margin_mm
        d.view = (-m, -m, self.width_mm + 2 * m, self.height_mm + 2 * m)
        return d

    # --- shared layout -------------------------------------------------------------------

    def _show_legend(self) -> bool:
        return len(self.series) > 1 if self.legend is None else self.legend

    def _header(self, out: list, line: bool) -> float:
        """Title and legend at the top; returns the y below them."""
        f, y = self.font_mm, 0.0
        if self.title:
            size = f * 1.4
            out.append(Text(0, size / 2, self.title, size, color=INK, anchor="start",
                            layer="labels"))  # fmt: skip
            y = size + f * 0.8
        if self._show_legend():
            x, sw = 0.0, f * 0.9
            for s, color in zip(self.series, self.colors(), strict=True):
                w = sw + f * 0.5 + text_width(s.name, f) + f * 1.6
                if x and x + w > self.width_mm:
                    x, y = 0.0, y + f * 1.5
                cy = y + f / 2
                if line:
                    out.append(Line(x, cy, x + sw * 1.6, cy, stroke=color, width=0.5,
                                    dash=s.dash or None, layer="labels"))  # fmt: skip
                    tx = x + sw * 1.6 + f * 0.5
                else:
                    out.append(Rect(x, cy - sw / 2, sw, sw, fill=color, rx=0.3, layer="labels"))
                    tx = x + sw + f * 0.5
                out.append(Text(tx, cy, s.name, f, color=INK, anchor="start", layer="labels"))
                x += w + (sw * 0.6 if line else 0)
            y += f * 1.5
        return y

    def _notes(self, out: list) -> float:
        """The notes at the foot; returns their height."""
        size = self.font_mm * 0.9
        lines = [ln for note in self.notes for ln in wrap(note, size, self.width_mm)]
        y = self.height_mm - size * 1.3 * len(lines)
        for ln in lines:
            out.append(Text(0, y + size * 0.65, ln, size, color=MUTED, anchor="start",
                            layer="notes"))  # fmt: skip
            y += size * 1.3
        return size * 1.3 * len(lines) + (self.font_mm * 0.6 if lines else 0)

    def _value_grid(self, out, axis, ticks, pos, across: bool, a: float, b: float) -> None:
        """Gridlines and tick labels for the value axis; ``pos`` maps a value to x (across)
        or y (up), and the lines run from ``a`` to ``b`` the other way."""
        f = self.font_mm
        for t in ticks:
            p = pos(t)
            if axis.grid:
                coords = (p, a, p, b) if across else (a, p, b, p)
                out.append(Line(*coords, stroke=GRID, width=0.15, layer="grid"))
            if across:
                out.append(Text(p, b + f * 0.9, axis.text(t), f * 0.9, color=MUTED,
                                layer=annotation("grid")))  # fmt: skip
            else:
                out.append(Text(a - f * 0.5, p, axis.text(t), f * 0.9, color=MUTED,
                                anchor="end", layer=annotation("grid")))  # fmt: skip


@dataclass(frozen=True, slots=True)
class BarChart(_Chart):
    """Bars for each category: grouped side by side, or ``stacked`` into one; up the page,
    or ``across`` it (horizontal bars, best for long category names).

    ``value_labels`` writes each bar's value at its end (a stack's total when stacked;
    a series' ``labels`` replace its values). ``bar_mm`` caps how thick a bar is drawn, so a
    few categories don't make slabs.

    >>> from ictdesigntools.draw import to_svg
    >>> c = BarChart(("2026", "2027"), (Series("Lit", (120, 160)), Series("Dark", (24, 8))),
    ...              value_axis=Axis("Fibers"), stacked=True)
    >>> c.totals()
    (144, 168)
    >>> 'data-kind="bar"' in to_svg(c.drawing())
    True
    """

    categories: tuple[str, ...]
    series: tuple[Series, ...]
    _: KW_ONLY
    value_axis: Axis = field(default_factory=Axis)
    category_title: str = ""
    stacked: bool = False
    across: bool = False
    value_labels: bool = False
    bar_mm: float = 6.0

    def __post_init__(self):
        object.__setattr__(self, "series", tuple(self.series))
        object.__setattr__(self, "categories", tuple(str(c) for c in self.categories))
        object.__setattr__(self, "notes", tuple(self.notes))
        if not self.categories:
            raise ChartError("A bar chart needs at least one category.")
        self._check(len(self.categories), "categories")

    def totals(self) -> tuple[float, ...]:
        """Each category's values added up over the series (gaps count as zero)."""
        return tuple(_tidy(sum(s.values[i] or 0 for s in self.series))
                     for i in range(len(self.categories)))  # fmt: skip

    def _extent(self) -> tuple[float, float]:
        if self.stacked:
            n = len(self.categories)
            pos = [sum(v for s in self.series if (v := s.values[i]) and v > 0) for i in range(n)]
            neg = [sum(v for s in self.series if (v := s.values[i]) and v < 0) for i in range(n)]
            return min(0.0, *neg), max(0.0, *pos)
        vals = [v for s in self.series for v in s.values if v is not None]
        return min(0.0, *vals), max(0.0, *vals)

    def _label(self, j: int, i: int) -> str:
        s = self.series[j]
        if s.labels:
            return s.labels[i]
        v = s.values[i]
        return "" if v is None else self.value_axis.text(v)

    def items(self) -> list:
        out: list = []
        f, ax = self.font_mm, self.value_axis
        top = self._header(out, line=False)
        bottom = self.height_mm - self._notes(out)
        lo, hi, ticks = _scale(ax, *self._extent())
        tick_w = max(text_width(ax.text(t), f * 0.9) for t in ticks)
        if self.stacked:
            ends = [ax.text(t) for t in self.totals()]
        else:
            ends = [self._label(j, i) for j in range(len(self.series))
                    for i in range(len(self.categories))]  # fmt: skip
        end_w = max(text_width(t, f * 0.9) for t in ends) + f * 0.6 if self.value_labels else 0
        n = len(self.categories)
        if self.across:
            names_w = max(text_width(c, f) for c in self.categories)
            names_w = min(names_w, self.width_mm * 0.4)
            x0 = names_w + f * 0.6 + (f * 1.6 if self.category_title else 0)
            x1 = self.width_mm - max(end_w, tick_w / 2)
            y0 = top + f * 0.3
            y1 = bottom - f * 1.6 - (f * 1.6 if ax.title else 0)
            band = (y1 - y0) / n
        else:
            x0 = tick_w + f * 0.5 + (f * 1.6 if ax.title else 0)
            x1 = self.width_mm
            band = (x1 - x0) / n
            lines = [wrap(c, f, band * 0.95) for c in self.categories]
            rows = min(2, max(len(ln) for ln in lines))
            y0 = top + max(f * 0.5, f * 1.2 if self.value_labels else 0)
            y1 = bottom - rows * f * 1.2 - f * 0.4 - (f * 1.6 if self.category_title else 0)
        if x1 - x0 < f * 4 or y1 - y0 < f * 4:
            raise ChartError(f"A {self.width_mm} by {self.height_mm} mm chart leaves no room "
                             "to plot; make it bigger, or the text smaller.")  # fmt: skip

        def pos(v: float) -> float:
            if self.across:
                return x0 + (x1 - x0) * (v - lo) / (hi - lo)
            return y1 - (y1 - y0) * (v - lo) / (hi - lo)

        self._value_grid(out, ax, ticks, pos, self.across, *((y0, y1) if self.across else (x0, x1)))
        base = pos(min(max(0.0, lo), hi))
        if ax.title:
            if self.across:
                out.append(Text((x0 + x1) / 2, y1 + f * 2.5, ax.title, f, color=INK,
                                layer=annotation("grid")))  # fmt: skip
            else:
                out.append(Text(f * 0.6, (y0 + y1) / 2, ax.title, f, color=INK, rotate=90,
                                layer=annotation("grid")))  # fmt: skip
        if self.category_title:
            if self.across:
                out.append(Text(f * 0.6, (y0 + y1) / 2, self.category_title, f, color=INK,
                                rotate=90, layer=annotation("grid")))  # fmt: skip
            else:
                out.append(Text((x0 + x1) / 2, bottom - f * 0.8, self.category_title, f,
                                color=INK, layer=annotation("grid")))  # fmt: skip

        # category labels
        for i, c in enumerate(self.categories):
            mid = (y0 if self.across else x0) + band * (i + 0.5)
            if self.across:
                text = truncate(c, f, names_w)
                out.append(Text(x0 - f * 0.6, mid, text, f, color=INK, anchor="end",
                                layer=annotation("grid")))  # fmt: skip
            else:
                for k, ln in enumerate(lines[i][:rows]):
                    if k == rows - 1 and len(lines[i]) > rows:
                        ln = truncate(" ".join(lines[i][k:]), f, band * 0.95)
                    out.append(Text(mid, y1 + f * (0.9 + 1.2 * k), ln, f, color=INK,
                                    layer=annotation("grid")))  # fmt: skip

        # bars
        slugs, colors = self.slugs(), self.colors()
        k = 1 if self.stacked else len(self.series)
        gap = 0.4  # the paper showing between touching bars
        thick = min(self.bar_mm, (band * 0.75 - gap * (k - 1)) / k)
        if thick <= 0:
            raise ChartError("The bars are too many for the chart's size; make it bigger.")
        span = thick * k + gap * (k - 1)
        up = [base] * n  # stacked: where the next positive segment starts
        down = [base] * n
        for j, s in enumerate(self.series):
            layer = f"data/{slugs[j]}"
            for i, v in enumerate(s.values):
                if v is None or v == 0:
                    continue
                start = (y0 if self.across else x0) + band * (i + 0.5) - span / 2
                start += 0 if self.stacked else j * (thick + gap)
                if self.stacked:
                    a = up[i] if v > 0 else down[i]
                    b = a + (pos(v) - pos(0))
                    if v > 0:
                        up[i] = b
                    else:
                        down[i] = b
                    if abs(b - a) > gap * 2:  # leave a gap to the next segment
                        b -= math.copysign(gap, b - a)
                else:
                    a, b = base, pos(v)
                lo_, hi_ = sorted((a, b))
                fill = (s.colors[i] if s.colors else None) or colors[j]
                tip = f"{s.name}, {self.categories[i]}: {self._label(j, i)}"
                meta = Meta.of(f"{slugs[j]}-{i}", "bar", series=s.name,
                               category=self.categories[i], value=v)  # fmt: skip
                rx = 0.0 if self.stacked else min(0.5, thick / 4)
                if self.across:
                    rect = Rect(lo_, start, hi_ - lo_, thick, fill=fill, rx=rx, layer=layer,
                                title=tip, meta=meta)  # fmt: skip
                else:
                    rect = Rect(start, lo_, thick, hi_ - lo_, fill=fill, rx=rx, layer=layer,
                                title=tip, meta=meta)  # fmt: skip
                out.append(rect)
                if self.value_labels and not self.stacked:
                    out.append(self._end_label(self._label(j, i), b, start + thick / 2, v < 0,
                                               annotation(layer)))  # fmt: skip
        if self.value_labels and self.stacked:
            for i, total in enumerate(self.totals()):
                mid = (y0 if self.across else x0) + band * (i + 0.5)
                end = up[i] if total >= 0 else down[i]
                out.append(self._end_label(ax.text(total), end, mid, total < 0, "data/labels"))
        # the baseline over the bars' feet
        coords = (base, y0, base, y1) if self.across else (x0, base, x1, base)
        out.append(Line(*coords, stroke=MUTED, width=0.3, layer="grid"))
        return out

    def _end_label(self, text: str, end: float, mid: float, negative: bool, layer: str):
        f = self.font_mm * 0.9
        d = -1 if negative else 1
        if self.across:
            return Text(end + d * f * 0.5, mid, text, f, color=INK,
                        anchor="end" if negative else "start", layer=layer)  # fmt: skip
        return Text(mid, end - d * f * 0.8, text, f, color=INK, layer=layer)


@dataclass(frozen=True, slots=True)
class LineChart(_Chart):
    """Lines through each series' values at ``x``: numbers on a linear ``x_axis``, or
    labels (strings) evenly spaced, such as years or option names.

    ``markers`` draws a dot at each value, ringed in paper so crossing lines stay apart.
    ``end_labels`` names each line at its last value instead of in a legend.

    >>> c = LineChart((1, 2, 4, 8), (Series("Leaves", (2, 4, 8, 16)),),
    ...               x_axis=Axis("SUs"), y_axis=Axis("Switches", lo=0))
    >>> line = next(it for it in c.items() if it.layer == "data/leaves" and it.title == "Leaves")
    >>> len(line.points)
    4
    """

    x: tuple
    series: tuple[Series, ...]
    _: KW_ONLY
    x_axis: Axis = field(default_factory=Axis)
    y_axis: Axis = field(default_factory=Axis)
    markers: bool = True
    end_labels: bool = False

    def __post_init__(self):
        object.__setattr__(self, "series", tuple(self.series))
        object.__setattr__(self, "x", tuple(self.x))
        object.__setattr__(self, "notes", tuple(self.notes))
        if not self.x:
            raise ChartError("A line chart needs at least one x value.")
        kinds = {isinstance(v, str) for v in self.x}
        if len(kinds) > 1:
            raise ChartError("Give x as all numbers or all labels, not a mix.")
        self._check(len(self.x), "x values")

    @property
    def labeled(self) -> bool:
        """Whether x is labels, evenly spaced, rather than numbers."""
        return isinstance(self.x[0], str)

    def _show_legend(self) -> bool:
        if self.legend is None:
            return len(self.series) > 1 and not self.end_labels
        return self.legend

    def items(self) -> list:
        out: list = []
        f, ya, xa = self.font_mm, self.y_axis, self.x_axis
        top = self._header(out, line=True)
        bottom = self.height_mm - self._notes(out)
        vals = [v for s in self.series for v in s.values if v is not None]
        if not vals:
            raise ChartError("Every value is None; there is nothing to plot.")
        lo, hi, ticks = _scale(ya, min(vals), max(vals))
        tick_w = max(text_width(ya.text(t), f * 0.9) for t in ticks)
        names_w = max(text_width(s.name, f) for s in self.series) + f if self.end_labels else 0
        x0 = tick_w + f * 0.5 + (f * 1.6 if ya.title else 0)
        y0 = top + f * 0.5
        y1 = bottom - f * 1.6 - (f * 1.6 if xa.title else 0)
        if self.labeled:
            x1 = self.width_mm - names_w
            n = len(self.x)
            step = (x1 - x0) / n

            def xpos(i: int) -> float:
                return x0 + step * (i + 0.5)

            xticks = [(xpos(i), str(v)) for i, v in enumerate(self.x)]
        else:
            xlo, xhi, xt = _scale(xa, min(self.x), max(self.x))
            last_w = text_width(xa.text(xt[-1]), f * 0.9) / 2
            x1 = self.width_mm - max(names_w, last_w)

            def xpos(i: int) -> float:
                return x0 + (x1 - x0) * (self.x[i] - xlo) / (xhi - xlo)

            def xval(v: float) -> float:
                return x0 + (x1 - x0) * (v - xlo) / (xhi - xlo)

            xticks = [(xval(t), xa.text(t)) for t in xt]
        if x1 - x0 < f * 4 or y1 - y0 < f * 4:
            raise ChartError(f"A {self.width_mm} by {self.height_mm} mm chart leaves no room "
                             "to plot; make it bigger, or the text smaller.")  # fmt: skip

        def ypos(v: float) -> float:
            return y1 - (y1 - y0) * (v - lo) / (hi - lo)

        self._value_grid(out, ya, ticks, ypos, False, x0, x1)
        for x, text in xticks:
            if xa.grid and not self.labeled:
                out.append(Line(x, y0, x, y1, stroke=GRID, width=0.15, layer="grid"))
            out.append(Text(x, y1 + f * 0.9, text, f * 0.9, color=MUTED,
                            layer=annotation("grid")))  # fmt: skip
        if ya.title:
            out.append(Text(f * 0.6, (y0 + y1) / 2, ya.title, f, color=INK, rotate=90,
                            layer=annotation("grid")))  # fmt: skip
        if xa.title:
            out.append(Text((x0 + x1) / 2, y1 + f * 2.5, xa.title, f, color=INK,
                            layer=annotation("grid")))  # fmt: skip
        out.append(Line(x0, y1, x1, y1, stroke=MUTED, width=0.3, layer="grid"))

        lines: list = []
        dots: list = []
        for s, slug, color in zip(self.series, self.slugs(), self.colors(), strict=True):
            layer = f"data/{slug}"
            run: list = []
            runs = [run]
            for i, v in enumerate(s.values):
                if v is None:
                    run = []
                    runs.append(run)
                    continue
                p = (xpos(i), ypos(v))
                run.append(p)
                if self.markers:
                    tip = f"{s.name}, {self.x[i]}: {ya.text(v)}"
                    meta = Meta.of(f"{slug}-{i}", "point", series=s.name, x=self.x[i], value=v)
                    dots.append(Circle(*p, 0.9, fill=color, stroke=PAPER, width=0.4,
                                       layer=layer, title=tip, meta=meta))  # fmt: skip
            for r in runs:
                if len(r) > 1:
                    dash = s.dash or None
                    lines.append(Polyline(tuple(r), stroke=color, width=0.5, dash=dash,
                                          layer=layer, title=s.name))  # fmt: skip
            shown = [i for i, v in enumerate(s.values) if v is not None]
            last = shown[-1] if shown else None
            if self.end_labels and last is not None:
                out.append(Text(xpos(last) + f * 0.8, ypos(s.values[last]), s.name, f,
                                color=INK, anchor="start", layer=annotation(layer)))  # fmt: skip
        return out + lines + dots
