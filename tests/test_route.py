import math

import pytest

from ictdesigntools.draw.route import nudge, orthogonal, simplify

BOXES = [(10, 0, 10, 40), (40, 0, 10, 40)]


def orthogonal_only(route):
    return all(math.isclose(p[0], q[0]) or math.isclose(p[1], q[1])
               for p, q in zip(route, route[1:], strict=False))  # fmt: skip


def clear(route, boxes):
    from ictdesigntools.draw.route import _crosses

    return not any(_crosses(p, q, b) for p, q in zip(route, route[1:], strict=False)
                   for b in boxes)  # fmt: skip


def test_routes_go_around_boxes_with_few_bends():
    r = orthogonal((0, 20), (60, 20), BOXES, margin=3)
    assert r[0] == (0, 20) and r[-1] == (60, 20)
    assert orthogonal_only(r) and clear(r, BOXES)
    assert len(r) == 4  # up (or down), across, back: two bends


def test_a_clear_line_is_straight():
    assert orthogonal((0, 50), (60, 50), BOXES) == [(0, 50), (60, 50)]


def test_routes_use_channels_between_boxes():
    r = orthogonal((30, 45), (30, -5), BOXES, margin=3)
    assert r == [(30, 45), (30, -5)]


def test_ends_inside_a_box_are_refused():
    with pytest.raises(ValueError, match="inside"):
        orthogonal((15, 20), (60, 20), BOXES)


def test_no_route_raises():
    walls = [(-10, -10, 5, 30), (5, -10, 5, 30), (-10, -10, 20, 5), (-10, 15, 20, 5)]
    with pytest.raises(ValueError, match="No route"):
        orthogonal((0, 0), (100, 0), walls, margin=0.1)


def test_simplify_drops_repeats_and_straight_middles():
    assert simplify([(0, 0), (0, 0), (5, 0), (10, 0), (10, 5)]) == [(0, 0), (10, 0), (10, 5)]


def overlaps(routes):
    """Pairs of interior runs of different routes on the same line whose spans overlap."""
    runs = []
    for i, r in enumerate(routes):
        for p, q in zip(r[1:-2], r[2:-1], strict=False):
            if math.isclose(p[0], q[0]):
                runs.append((i, "v", round(p[0], 6), *sorted((p[1], q[1]))))
            else:
                runs.append((i, "h", round(p[1], 6), *sorted((p[0], q[0]))))
    return [(a, b) for a in runs for b in runs if a[0] < b[0] and a[1:3] == b[1:3]
            and min(a[4], b[4]) - max(a[3], b[3]) > 1e-6]  # fmt: skip


def test_nudge_spreads_shared_runs_and_keeps_ends():
    starts = [(0, 10 + k) for k in range(4)]
    routes = [[s, (25, s[1]), (25, -10), (55, -10), (55, 30 + k), (70, 30 + k)]
              for k, s in enumerate(starts)]  # fmt: skip
    routes = [simplify(r) for r in routes]
    assert overlaps(routes)
    spread = nudge(routes, 2.0)
    assert not overlaps(spread)
    for before, after in zip(routes, spread, strict=True):
        assert before[0] == after[0] and before[-1] == after[-1]
        assert orthogonal_only(after)
    xs = sorted(r[1][0] for r in spread)
    assert xs == [22.0, 24.0, 26.0, 28.0]
