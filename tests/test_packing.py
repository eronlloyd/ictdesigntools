import math

import pytest

from ictdesigntools.geometry.packing import CircleContainer, RectContainer, pack


def _no_overlap(placed):
    for i, (x, y, r, _) in enumerate(placed):
        for xj, yj, rj, _ in placed[:i]:
            assert math.hypot(x - xj, y - yj) >= r + rj - 1e-6


def _items(r, n, index=0):
    return tuple((r, index) for _ in range(n))


class TestCircle:
    def test_first_cable_rests_at_the_bottom(self):
        placed, unplaced = pack(CircleContainer(1.0), _items(0.2, 1))
        assert unplaced == 0
        assert placed[0][:3] == (0.0, pytest.approx(0.8), 0.2)

    def test_stays_inside_and_does_not_overlap(self):
        placed, _ = pack(CircleContainer(1.0), _items(0.15, 12) + _items(0.1, 8, 1))
        assert len(placed) == 20
        for x, y, r, _ in placed:
            assert math.hypot(x, y) + r <= 1.0 + 1e-6
        _no_overlap(placed)

    def test_too_big_is_unplaced(self):
        placed, unplaced = pack(CircleContainer(0.5), _items(0.6, 1))
        assert placed == () and unplaced == 1


class TestRect:
    box = RectContainer(half_width=3.0, top=0.0, bottom=3.0)  # 6 in wide, 3 in deep

    def test_first_cable_rests_on_the_floor_in_the_middle(self):
        placed, _ = pack(self.box, _items(0.15, 1))
        assert placed[0][:3] == (0.0, pytest.approx(2.85), 0.15)

    def test_cables_stay_inside_walls_floor_and_ceiling(self):
        placed, unplaced = pack(self.box, _items(0.15, 100) + _items(0.1, 40, 1))
        assert unplaced == 0 and len(placed) == 140
        for x, y, r, _ in placed:
            assert abs(x) + r <= 3.0 + 1e-6
            assert r - 1e-6 <= y <= 3.0 - r + 1e-6
        _no_overlap(placed)

    def test_fills_the_floor_corners(self):
        placed, _ = pack(self.box, _items(0.15, 40))
        assert min(x for x, *_ in placed) == pytest.approx(-3.0 + 0.15)
        assert max(x for x, *_ in placed) == pytest.approx(3.0 - 0.15)

    def test_respects_a_ceiling_above_the_floor(self):
        # Only 0.5 in of height available: two 0.3 in cables cannot stack.
        shallow = RectContainer(half_width=0.5, top=2.5, bottom=3.0)
        placed, unplaced = pack(shallow, _items(0.15, 5))
        assert len(placed) == 3 and unplaced == 2
        assert all(y - r >= 2.5 - 1e-6 for _, y, r, _ in placed)

    def test_cable_taller_than_the_box_is_unplaced(self):
        placed, unplaced = pack(RectContainer(3.0, 2.5, 3.0), _items(0.4, 1))
        assert placed == () and unplaced == 1

    def test_dense_load_still_fits(self):
        # 47% of a 6 x 3 tray, the case that stacks several layers against the walls.
        placed, unplaced = pack(self.box, _items(0.15, 120))
        assert unplaced == 0
        _no_overlap(placed)
