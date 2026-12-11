"""The lowering pass (``draw.lower``): every shape as primitives that match what the outputs
draw today, checked on the visual-test drawings and on each kind of shape."""

import math

import pytest

from ictdesigntools.draw import (
    Arc,
    Circle,
    Component,
    Dim,
    Drawing,
    Earth,
    Group,
    Hatch,
    Layer,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
    translate,
)
from ictdesigntools.draw.drawing import (
    MUTED,
    SOIL,
    arc_points,
    dash_pattern,
    rect_points,
    shape_bounds,
    text_box,
)
from ictdesigntools.draw.lower import (
    ClipOp,
    GroupOp,
    PathOp,
    TextOp,
    arc_curves,
    as_circle,
    as_line,
    as_rect,
    circle,
    flatten,
    leaves,
    lower,
    lower_items,
    polyline,
    rect,
)
from ictdesigntools.draw.transform import IDENTITY

from .test_draw_visual import CASES

BOUNDED = (Rect, Circle, Polygon, Polyline, Arc, Line)


def _runs(ops) -> list:
    """(shape, transform, layer) for each run of leaves drawn from one shape, in order."""
    out: list = []
    for op, t in leaves(ops):
        if not out or out[-1][0] is not op.source or out[-1][1] != t:
            out.append((op.source, t, op.layer))
    return out


def _sources(ops) -> list:
    return [it for it, _t, _layer in _runs(ops)]


def _flat(points) -> list[float]:
    return [v for p in points for v in p]


@pytest.mark.parametrize("case", sorted(CASES))
def test_every_shape_is_lowered_in_drawing_order_with_its_transform_and_layer(case):
    d = CASES[case]()
    walked = list(d.walk())
    runs = _runs(lower(d, layers=False))
    assert len(runs) == len(walked)
    for (got, got_t, got_layer), (it, t, layer) in zip(runs, walked, strict=True):
        assert got is it and got_layer == layer and _same(got_t, t)


def _same(a, b) -> bool:
    pairs = zip((a.a, a.b, a.c, a.d, a.e, a.f), (b.a, b.b, b.c, b.d, b.e, b.f), strict=True)
    return all(math.isclose(p, q, abs_tol=1e-9) for p, q in pairs)


@pytest.mark.parametrize("case", sorted(CASES))
def test_lowered_paths_and_text_take_the_room_their_shapes_say_they_do(case):
    d = CASES[case]()
    for op, t in leaves(lower(d)):
        it = op.source
        if isinstance(op, TextOp):
            if isinstance(it, Text):
                assert _flat(op.corners()) == pytest.approx(_flat(text_box(it)))
            continue
        if op.role or not isinstance(it, BOUNDED):
            continue
        pts = [t.apply(x, y) for sub, _closed in flatten(op.segments) for x, y in sub]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        assert (min(xs), min(ys), max(xs), max(ys)) == pytest.approx(shape_bounds(it, t, d.font))


@pytest.mark.parametrize("case", sorted(CASES))
def test_lowering_with_layers_keeps_the_same_shapes_under_each_layer(case):
    d = CASES[case]()
    tree = d.layer_tree()
    ops = lower(d)
    if not tree:
        assert _sources(ops) == _sources(lower(d, layers=False))
        return
    names = [n.name for top in tree for n in top.walk()]

    def layer_names(ops):
        for op in ops:
            if isinstance(op, GroupOp) and op.kind == "layer":
                yield op.node.name
                yield from layer_names(op.items)

    assert list(layer_names(ops)) == names
    assert sorted(map(id, _sources(ops))) == sorted(map(id, _sources(lower(d, layers=False))))


def test_closed_shapes_carry_their_resolved_look():
    d = Drawing(styles={"wall": Style(fill="#d9d6cf", stroke="#000", width=0.5, opacity=0.4,
                                      linetype="DASHED")})  # fmt: skip
    (op,) = lower(d.add(Rect(0, 0, 10, 5, style="wall")))
    s = d.style(d.items[0])
    assert (op.fill, op.opacity, op.stroke, op.width) == ("#d9d6cf", 0.4, "#000", 0.5)
    assert op.dash == dash_pattern(s, 0.5, d.stroke) and op.dash
    assert op.closed and op.role == ""


def test_open_shapes_are_never_filled_and_lines_are_always_inked():
    d = Drawing().add(Polyline(((0, 0), (5, 5))), Line(0, 0, 5, 0, width=0.2))
    path, line = lower(d)
    assert path.fill is None and not path.closed
    assert line.stroke == "#0b0b0b" and line.width == 0.2


def test_a_shape_without_a_width_takes_the_drawings_stroke():
    (op,) = lower(Drawing(stroke=0.7).add(Polyline(((0, 0), (5, 5)), stroke="#000")))
    assert op.width == 0.7


def test_rounded_rectangles_are_arcs_that_flatten_to_the_outline_drawn_today():
    it = Rect(1, 2, 30, 20, rx=4)
    segs = rect(it.x, it.y, it.w, it.h, it.rx)
    assert [s[0] for s in segs] == ["M", "A", "A", "A", "A", "Z"]
    ((pts, closed),) = flatten(segs, steps_per_turn=32)  # 8 steps a corner, as rect_points
    assert closed and _flat(pts) == pytest.approx(_flat(rect_points(it)))


def test_square_corners_need_no_arcs():
    assert rect(0, 0, 4, 2, rx=0) == polyline([(0, 0), (4, 0), (4, 2), (0, 2)], closed=True)


def test_arcs_flatten_to_the_points_drawn_today():
    it = Arc(5, 5, 3, 30, 300)
    (op,) = lower(Drawing().add(it))
    assert op.segments[1] == ("A", 5.0, 5.0, 3.0, 30.0, 270.0)
    ((pts, closed),) = flatten(op.segments)
    assert not closed and _flat(pts) == pytest.approx(_flat(arc_points(it)))


def test_a_circle_is_one_arc_round_and_closes_without_a_repeated_point():
    segs = circle(0, 0, 2)
    ((pts, closed),) = flatten(segs)
    assert closed and len(pts) == 72
    assert all(math.hypot(x, y) == pytest.approx(2) for x, y in pts)


def test_flatten_splits_subpaths_at_each_move():
    segs = (("M", 0, 0), ("L", 1, 0), ("M", 5, 5), ("L", 6, 5), ("L", 6, 6), ("Z",))
    assert flatten(segs) == [([(0, 0), (1, 0)], False), ([(5, 5), (6, 5), (6, 6)], True)]


def test_an_arc_away_from_the_pen_is_joined_by_a_line():
    ((pts, _),) = flatten((("M", 0, 0), ("A", 10, 0, 1, 0, 90)), steps_per_turn=4)
    half = math.sqrt(0.5)  # 45° round from the right
    assert _flat(pts) == pytest.approx(_flat([(0, 0), (11, 0), (10 + half, -half), (10, -1)]))


def test_hatches_follow_their_shape_as_strokes_named_by_pattern():
    d = Drawing(styles={"h": Style(fill="#fff", stroke="#000", hatch=Hatch("ANSI31", color=5))})
    shape, hatch = lower(d.add(Rect(0, 0, 10, 10, style="h")))
    assert hatch.role == "hatch" and hatch.hatch == "ANSI31" and hatch.source is shape.source
    assert hatch.stroke == "#0000ff" and hatch.width == d.stroke * 0.5 and hatch.fill is None
    assert len(flatten(hatch.segments)) == 5  # 45° lines 3.175 mm apart


def test_a_solid_hatch_adds_no_strokes():
    d = Drawing(styles={"h": Style(fill="#000", hatch=Hatch())})
    assert len(lower(d.add(Circle(0, 0, 5, style="h")))) == 1


def test_arrowheads_are_filled_in_the_lines_color():
    _line, start, end = lower(Drawing().add(Line(0, 0, 10, 0, stroke="#d7263d", arrow="both")))
    assert start.role == end.role == "arrow"
    assert start.fill == end.fill == "#d7263d" and start.stroke is None and start.closed


def test_a_ring_is_a_group_of_bore_band_and_edges_with_its_meta():
    ring = Ring(0, 0, 10, 8, "#e8710a", edge="#000", title="Duct 1", meta=Meta.of("D1"))
    (group,) = lower(Drawing().add(ring))
    assert group.kind == "shape" and group.title == "Duct 1" and group.meta.id == "D1"
    assert [p.role for p in group.items] == ["bore", "band", "edge", "edge"]
    bore, band = group.items[:2]
    assert bore.fill == "#fcfcfb" and bore.stroke is None
    assert (band.stroke, band.width, band.segments[0]) == ("#e8710a", 2, ("M", 9, 0))


def test_text_is_set_on_the_baselines_every_output_uses():
    from ictdesigntools.draw.text import baselines

    it = Text(5, 5, "Rack A\nRow 1", 3, anchor="start", rotate=30, valign="top")
    (op,) = lower(Drawing().add(it))
    assert op.rows == tuple(baselines(it.text, 3, "top", 1.2))
    assert (op.anchor, op.rotate, op.color) == ("start", 30, "#0b0b0b")
    assert _flat(op.corners()) == pytest.approx(_flat(text_box(it)))


def test_dimensions_are_muted_lines_and_text_at_the_drawings_font():
    d = Drawing(font=3.0).add(Dim(0, 0, 40, 0, "40", 5))
    lines, label = lower(d, layers=False)
    assert lines.stroke == label.color == MUTED and lines.width == d.stroke
    assert len(flatten(lines.segments)) == 5  # the line, two extensions, two ticks
    assert (label.text, label.size) == ("40", 3.0)


def test_earth_is_soil_strokes():
    (op,) = lower(Drawing().add(Earth(0, 0, 50, 50)), layers=False)
    assert op.stroke == SOIL and op.width == Drawing().stroke * 0.5 and op.fill is None


def test_groups_keep_their_transform_title_and_meta():
    g = Group((Rect(0, 0, 1, 1),), translate(5, 0), title="Panel", meta=Meta.of("P", "panel"))
    (op,) = lower(Drawing().add(g))
    assert (op.kind, op.title, op.meta.kind) == ("group", "Panel", "panel")
    assert op.transform == translate(5, 0)
    ((_leaf, t),) = leaves((op,))
    assert t == translate(5, 0)


def test_a_component_is_lowered_once_for_all_its_places():
    port = Component("port", (Rect(0, 0, 8, 6),), title="Port")
    uses = [Use(port, translate(10 * i, 0)) for i in range(3)]
    ops = lower(Drawing().add(*uses))
    assert [op.kind for op in ops] == ["use"] * 3
    assert ops[0].component == "port" and ops[0].title == "Port"
    assert ops[0].items is ops[1].items is ops[2].items


def test_layers_become_groups_with_their_settings():
    d = Drawing(layers={"equipment": Layer(), "notes": Layer(visible=False)})
    d.add(Rect(0, 0, 1, 1, layer="equipment"), Text(0, 0, "Note", 2, layer="notes"))
    equipment, notes = lower(d)
    assert (equipment.kind, equipment.node.name) == ("layer", "equipment")
    assert not notes.node.layer.visible
    assert notes.items[0].layer == "notes"
    assert lower(d, layers=False)[0].layer == "equipment"


def test_a_theme_overrides_named_styles():
    d = Drawing(styles={"wall": Style(fill="#fff")}).add(Rect(0, 0, 1, 1, style="wall"))
    (op,) = lower(d, theme={"wall": Style(fill="#000")})
    assert op.fill == "#000"


def test_lower_items_lowers_a_components_items_on_a_layer():
    (op,) = lower_items(Drawing(), (Rect(0, 0, 1, 1),), layer="equipment")
    assert op.layer == "equipment"


def test_clips_pass_their_items_through_to_the_leaves():
    inner = PathOp(polyline([(0, 0), (1, 1)]))
    clip = ClipOp(rect(0, 0, 1, 1), (inner,))
    assert list(leaves((clip,))) == [(inner, IDENTITY)]


def test_shapes_that_cannot_be_drawn_are_refused():
    with pytest.raises(TypeError, match="Cannot draw str"):
        lower(Drawing().add("not a shape"))


def test_paths_that_are_rectangles_circles_or_lines_say_so():
    assert as_rect(rect(1, 2, 30, 20, 4)) == (1, 2, 30, 20, 4)
    assert as_rect(rect(1, 2, 30, 20)) == (1, 2, 30, 20, 0)
    assert as_circle(circle(5, 6, 2)) == (5, 6, 2)
    assert as_line(polyline([(0, 0), (3, 4)])) == (0, 0, 3, 4)
    turned = polyline([(0, 0), (4, 1), (3, 5), (-1, 4)], closed=True)
    assert as_rect(turned) is None and as_circle(turned) is None and as_line(turned) is None
    quarter = (("M", 1, 0), ("A", 0, 0, 1, 0, 90))
    assert as_circle(quarter) is None and as_line(polyline([(0, 0), (1, 0), (2, 0)])) is None


@pytest.mark.parametrize(("start", "sweep"), [(0, 90), (30, 270), (200, -135), (0, -360)])
def test_arcs_as_bezier_curves_stay_on_the_circle(start, sweep):
    curves = arc_curves(3, 4, 2, start, sweep)
    assert len(curves) == max(1, math.ceil(abs(sweep) / 90))
    first, last = curves[0][0], curves[-1][3]
    a, b = math.radians(start), math.radians(start + sweep)
    assert first == pytest.approx((3 + 2 * math.cos(a), 4 - 2 * math.sin(a)))
    assert last == pytest.approx((3 + 2 * math.cos(b), 4 - 2 * math.sin(b)))
    for p0, c1, c2, p1 in curves:
        for t in (0.25, 0.5, 0.75):
            u = 1 - t
            x, y = (u**3 * p0[i] + 3 * u * u * t * c1[i] + 3 * u * t * t * c2[i] + t**3 * p1[i]
                    for i in (0, 1))  # fmt: skip
            assert math.hypot(x - 3, y - 4) == pytest.approx(2, rel=3e-4)


def test_a_shape_in_a_group_on_another_layer_is_lowered_on_its_own_layer():
    inner = Group((Rect(0, 0, 1, 1, layer="b"), Rect(2, 0, 1, 1, layer="a")), layer="a")
    d = Drawing(layers={"a": Layer(), "b": Layer()}).add(inner, Rect(5, 0, 1, 1, layer="b"))
    a, b = lower(d)
    assert (a.node.name, b.node.name) == ("a", "b")
    (group_a,) = a.items
    (group_b, plain) = b.items
    assert [op.layer for op in group_a.items] == ["a"] and group_a.layer == "a"
    assert [op.layer for op in group_b.items] == ["b"] and plain.layer == "b"


def test_a_layer_tree_given_to_lower_is_used_as_it_is():
    d = Drawing(layers={"a": Layer()}).add(Rect(0, 0, 1, 1, layer="a"))
    assert lower(d, tree=d.layer_tree()) == lower(d)
    assert lower(d, layers=False, tree=())[0].layer == "a"  # layers off: the shape's own


@pytest.mark.parametrize("theme", [None, {"wall": Style(fill="#111")}])
def test_the_cached_look_of_a_shape_matches_working_it_out_each_time(theme):
    from ictdesigntools.draw.drawing import _resolve
    from ictdesigntools.draw.shapes import own_style

    d = Drawing(styles={"wall": Style(fill="#d9d6cf", stroke="#000", width=0.5, dash=True)})
    shapes = (Rect(0, 0, 1, 1, style="wall"), Circle(0, 0, 1, fill="#fff", stroke="#000"),
              Polygon(((0, 0), (1, 0), (1, 1)), style="wall", dash=False),
              Polyline(((0, 0), (1, 1))), Arc(0, 0, 1, 0, 90, stroke="#f00", width=2.0),
              Line(0, 0, 1, 1, stroke="#0f0", dash=True, style="wall"),
              Text(0, 0, "x", 1, color="#00f", style="wall"), Rect(0, 0, 1, 1))  # fmt: skip
    for it in shapes:
        named = d.styles.get(it.style) if it.style else None
        themed = theme.get(it.style) if theme and it.style else None
        line = isinstance(it, (Line, Polyline, Arc))
        assert d.style(it, theme) == _resolve(own_style(it), named, themed, line)


def test_changing_a_named_style_changes_the_look_of_its_shapes():
    d = Drawing(styles={"wall": Style(fill="#111")})
    it = Rect(0, 0, 1, 1, style="wall")
    assert d.style(it).fill == "#111"
    d.styles["wall"] = Style(fill="#222")
    assert d.style(it).fill == "#222"
    assert d.style(it, {"wall": Style(fill="#333")}).fill == "#333"
