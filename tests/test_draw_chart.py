"""Bar and line charts: scales, layout, layers and the errors they raise."""

import pytest

from ictdesigntools.draw import Drawing, Rect, to_svg
from ictdesigntools.draw.chart import (
    PALETTE,
    Axis,
    BarChart,
    ChartError,
    LineChart,
    Series,
    nice_ticks,
)
from ictdesigntools.draw.drawing import rect_points
from ictdesigntools.draw.shapes import Circle, Polyline, Text


def bars(chart):
    return [it for it in chart.items() if isinstance(it, Rect) and it.meta.kind == "bar"]


@pytest.mark.parametrize(
    ("lo", "hi", "count", "ticks"),
    [
        (0, 96, 5, (0, 25, 50, 75, 100)),
        (0, 1, 5, (0, 0.25, 0.5, 0.75, 1)),
        (-3.2, 7.9, 4, (-5, 0, 5, 10)),
        (5, 5, 5, (4.5, 4.75, 5, 5.25, 5.5)),
        (1200, 4800, 4, (0, 2000, 4000, 6000)),
    ],
)
def test_nice_ticks_are_round_and_cover_the_data(lo, hi, count, ticks):
    assert nice_ticks(lo, hi, count) == ticks


def test_nice_ticks_need_two_and_a_finite_range():
    with pytest.raises(ChartError, match="at least 2"):
        nice_ticks(0, 1, 1)
    with pytest.raises(ChartError, match="finite"):
        nice_ticks(0, float("inf"))


def test_a_bar_chart_is_its_size_and_its_bars_scale_with_their_values():
    c = BarChart(("A", "B", "C"), [Series("n", [10, 20, 40])], width_mm=120, height_mm=80)
    d = c.drawing(margin_mm=2)
    assert d.view == (-2, -2, 124, 84)
    b = bars(c)
    assert [r.h / b[0].h for r in b] == pytest.approx([1, 2, 4])
    assert len({r.y + r.h for r in b}) == 1  # one baseline
    x0, y0, x1, y1 = d.bounds()
    assert x0 >= -0.01 and y0 >= -0.01 and x1 <= 120.01 and y1 <= 80.01


def test_grouped_bars_sit_side_by_side_and_take_the_palette_in_order():
    c = BarChart(("A", "B"), [Series("x", [1, 2]), Series("y", [3, 4])], legend=False)
    b = bars(c)
    assert [r.fill for r in b] == [PALETTE[0], PALETTE[0], PALETTE[1], PALETTE[1]]
    a_x, a_y = b[0], b[2]  # category A of each series
    assert a_y.x > a_x.x + a_x.w  # a gap between them
    assert not any(isinstance(it, Text) and it.text == "x" for it in c.items())


def test_stacked_bars_add_up_and_label_their_totals():
    c = BarChart(("A", "B"), [Series("x", [1, 2]), Series("y", [3, None])], stacked=True,
                 value_labels=True)  # fmt: skip
    assert c.totals() == (4, 2)
    b = bars(c)
    assert b[0].x == b[2].x  # same column
    assert b[2].y + b[2].h <= b[0].y  # the second segment sits on the first
    texts = {it.text for it in c.items() if isinstance(it, Text) and it.layer == "data/labels"}
    assert texts == {"4", "2"}


def test_negative_bars_hang_below_the_baseline():
    c = BarChart(("A", "B"), [Series("delta", [5, -5])])
    up, down = bars(c)
    assert up.y + up.h == pytest.approx(down.y)
    assert c.drawing()  # draws


def test_bars_across_the_page_run_from_the_left():
    c = BarChart(("A long category name", "B"), [Series("n", [2, 4])], across=True,
                 value_labels=True)  # fmt: skip
    a, b = bars(c)
    assert a.x == b.x and b.w == pytest.approx(2 * a.w)
    assert a.y < b.y  # in the order given, top to bottom


def test_series_colors_and_labels_override_per_bar():
    s = Series("n", [1, 2], colors=[None, "#b9d6f6"], labels=["one", "two"])
    c = BarChart(("A", "B"), [s], value_labels=True)
    assert [r.fill for r in bars(c)] == [PALETTE[0], "#b9d6f6"]
    assert {"one", "two"} <= {it.text for it in c.items() if isinstance(it, Text)}
    assert bars(c)[0].title == "n, A: one"


def test_an_axis_can_fix_its_range_ticks_and_format():
    ax = Axis("Load (kW)", lo=0, hi=50, ticks=(0, 25, 50), format="{:.0f} kW")
    c = BarChart(("A",), [Series("n", [20])], value_axis=ax)
    labels = {it.text for it in c.items() if isinstance(it, Text) and it.layer == "grid/labels"}
    assert {"0 kW", "25 kW", "50 kW", "Load (kW)", "A"} == labels


def test_layers_are_declared_bottom_to_top_with_a_sublayer_per_series():
    c = BarChart(("A",), [Series("Lit fiber", [1]), Series("Lit fiber", [2])])
    assert list(c.layers()) == ["grid", "data", "data/lit-fiber", "data/lit-fiber-2", "labels",
                                "notes"]  # fmt: skip
    tree = c.drawing().layer_tree()
    assert [n.name for n in tree] == ["grid", "data", "labels"]
    assert [n.layer.label for n in tree[1].sublayers] == ["Lit fiber", "Lit fiber"]


def test_svg_bars_are_interactive_and_layered():
    svg = to_svg(BarChart(("A",), [Series("n", [1])]).drawing(), interactive=True)
    assert 'data-kind="bar"' in svg and 'inkscape:label="n"' in svg
    assert "<title>n, A: 1</title>" in svg


def test_a_chart_can_be_placed_in_another_drawing():
    c = BarChart(("A",), [Series("n", [1])], title="Inset")
    d = Drawing(layers=c.layers()).add(Rect(0, 0, 10, 10), c.group(200, 50))
    assert d.bounds()[0] == 0 and d.bounds()[2] > 200
    assert c.group(200, 50).transform.e == 200


def test_notes_wrap_at_the_foot():
    c = BarChart(("A",), [Series("n", [1])], notes=("word " * 80,))
    notes = [it for it in c.items() if isinstance(it, Text) and it.layer == "notes"]
    assert len(notes) > 1 and notes[-1].y < c.height_mm


def test_a_line_chart_with_numeric_x_scales_both_axes():
    c = LineChart((0, 5, 10), [Series("a", [0, 5, 10])], x_axis=Axis(lo=0), y_axis=Axis(lo=0))
    (line,) = [it for it in c.items() if isinstance(it, Polyline)]
    (x0, y0), (x1, y1), (x2, y2) = line.points
    assert x1 - x0 == pytest.approx(x2 - x1) and y0 - y1 == pytest.approx(y1 - y2)
    assert y0 > y2  # up the page


def test_a_line_chart_with_labels_spaces_them_evenly_and_breaks_at_gaps():
    c = LineChart(("2025", "2026", "2027", "2028"), [Series("a", [1, 2, None, 4])],
                  end_labels=True)  # fmt: skip
    lines = [it for it in c.items() if isinstance(it, Polyline)]
    assert len(lines) == 1 and len(lines[0].points) == 2  # the lone 2028 point is a marker
    dots = [it for it in c.items() if isinstance(it, Circle)]
    assert len(dots) == 3 and dots[0].meta.kind == "point"
    assert any(isinstance(it, Text) and it.text == "a" and it.layer == "data/a/labels"
               for it in c.items())  # fmt: skip


def test_lines_get_a_line_legend_unless_named_at_their_ends():
    two = [Series("a", [1, 2]), Series("b", [2, 1], dash=True)]
    with_legend = LineChart((1, 2), two)
    named = LineChart((1, 2), two, end_labels=True)

    def legend(c):
        return [it for it in c.items() if it.layer == "labels" and isinstance(it, Text)]

    assert [t.text for t in legend(with_legend)] == ["a", "b"]
    assert legend(named) == []


@pytest.mark.parametrize(
    ("make", "match"),
    [
        (lambda: BarChart((), [Series("n", [])]), "at least one category"),
        (lambda: BarChart(("A",), []), "at least one series"),
        (lambda: BarChart(("A", "B"), [Series("n", [1])]), "1 values for 2 categories"),
        (lambda: BarChart(("A",), [Series("n", [1], colors=["#000", "#fff"])]), "colors"),
        (lambda: BarChart(("A",), [Series(str(i), [i]) for i in range(9)]), "fold"),
        (lambda: LineChart((1, "b"), [Series("n", [1, 2])]), "not a mix"),
        (lambda: LineChart((1, 2), [Series("n", [None, None])]).items(), "nothing to plot"),
        (lambda: BarChart(("A",), [Series("n", [1])], value_axis=Axis(lo=5, hi=1)).items(),
         "hi above lo"),
        (lambda: BarChart(("A",), [Series("n", [1])], width_mm=10, height_mm=10).items(),
         "no room"),
    ],
)  # fmt: skip
def test_charts_say_what_is_wrong(make, match):
    with pytest.raises(ChartError, match=match):
        make()


def test_rounded_rectangles_keep_their_outline():
    pts = rect_points(Rect(0, 0, 10, 4, rx=1), steps=4)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(10)
    assert min(ys) == pytest.approx(0) and max(ys) == pytest.approx(4)
    # each corner's arc stays inside its corner square, so no spikes
    assert all(not (1 < x < 9 and (y < 0 or y > 4)) for x, y in pts)
    assert pts[0] == pytest.approx((10, 1)) and pts[4] == pytest.approx((9, 0))
