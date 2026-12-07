import pytest

from ictdesigntools.spaces.clearances import (
    Clearance,
    clearance,
    clearances,
    working_space,
    zones,
)


def test_published_clearances_load_with_sources():
    found = clearances()
    assert "tia-569-equipment-room" in found
    c = found["tia-569-equipment-room"]
    assert (c.front_mm, c.rear_mm, c.left_mm, c.right_mm) == (900, 600, 0, 0)
    assert all(c.source for c in found.values())


def test_unknown_clearance():
    with pytest.raises(ValueError, match="Unknown clearance"):
        clearance("nope")


@pytest.mark.parametrize(("volts", "condition", "depth"), [
    (120, 1, 900), (120, 3, 900), (277, 1, 900), (277, 2, 1000), (277, 3, 1200),
    (700, 2, 1200), (1000, 3, 1500),
])  # fmt: skip
def test_nec_working_space_by_voltage_and_condition(volts, condition, depth):
    ws = working_space(volts, condition)
    assert ws.front_mm == depth
    assert ws.width_mm == 762 and ws.height_mm == 2000


def test_working_space_refuses_what_the_table_does_not_cover():
    with pytest.raises(ValueError):
        working_space(277, condition=4)
    with pytest.raises(ValueError):
        working_space(1500)
    with pytest.raises(ValueError):
        working_space(0)


def test_zones_around_a_footprint():
    c = Clearance(900, 600, 300, 0)
    got = {z.side: (z.x, z.y, z.w, z.h) for z in zones(600, 1070, c)}
    assert got == {"front": (0, -900, 600, 900), "rear": (0, 1070, 600, 600),
                   "left": (-300, 0, 300, 1070)}  # fmt: skip


def test_working_space_is_at_least_its_width():
    front = zones(500, 300, working_space(120))[0]
    assert front.w == 762 and front.x == pytest.approx((500 - 762) / 2)


def test_union_meets_both():
    u = clearance("tia-569-equipment-room").union(working_space(277, 2))
    assert (u.front_mm, u.rear_mm, u.width_mm) == (1000, 600, 762)


def test_negative_clearance_is_refused():
    with pytest.raises(ValueError):
        Clearance(-1)
