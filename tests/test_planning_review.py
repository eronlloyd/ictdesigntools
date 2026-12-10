"""Planning review sets: the plan, section, elevation, schematics and charts drawn from a plan."""

import importlib.util
import re

import pytest

from ictdesigntools.draw import to_svg
from ictdesigntools.planning import Requirement, compose, fit_layout, sweep
from ictdesigntools.planning.review import (
    capacity_stack,
    comparison,
    cooling_schematic,
    network_schematic,
    power_single_line,
    review_pdf,
    review_set,
)
from ictdesigntools.spaces.capacity import CapacityPlan, RackProfile, Row, Space

F3 = Requirement("GB200", system="dgx-gb200", gpus=4608, availability="F3", utility_kw=20000)


def text(d) -> str:
    return to_svg(d if hasattr(d, "walk") else d.drawing())


def test_the_review_set_has_every_drawing_and_they_name_the_plan():
    plan = compose(F3)
    rs = review_set(plan)
    assert list(rs) == ["plan.svg", "section.svg", "elevation.svg", "power-single-line.svg",
                        "cooling.svg", "network.svg", "capacity-stack.svg"]  # fmt: skip
    for d in rs.values():
        assert "GB200" in (d.title or "")


def test_the_plan_is_marked_with_its_section_and_elevation():
    plan = compose(F3)
    svg = text(review_set(plan, fit_layout(plan))["plan.svg"])
    assert "R-301" in svg and "R-401" in svg


def test_the_power_single_line_has_a_path_per_electrical_room_and_the_ups_modules():
    plan = compose(F3)
    svg = text(power_single_line(plan))
    assert "ATS-A" in svg and "ATS-B" in svg and "GEN-B" in svg
    assert "4 × 1,250 kW, N+1" in svg  # 8 modules over two paths
    assert "DH-1" in svg and "MDA-1" in svg
    single = text(power_single_line(compose(Requirement("x", system="dgx-b200", sus=1,
                                                        availability="F1"))))  # fmt: skip
    assert "ATS-A" in single and "ATS-B" not in single


def test_cooling_and_network_schematics_carry_the_numbers():
    plan = compose(F3)
    cooling = text(cooling_schematic(plan))
    assert "CDUs × 1,000 kW, N+1" in cooling and "L/min" in cooling
    net = text(network_schematic(plan))
    assert "fabric racks" in net and "fibers" in net and "ER-1" in net
    air = text(cooling_schematic(compose(Requirement("x", system="dgx-b200", sus=1))))
    assert "Liquid" not in air and "Air" in air


def test_capacity_stack_and_comparison_charts():
    plan = compose(F3)
    assert "Power provided" in text(capacity_stack(plan))
    options = sweep(Requirement("B200", system="dgx-b200", sus=2, utility_kw=2000),
                    {"availability": ["F2", "F4"]})  # fmt: skip
    charts = comparison(options, ["floor_m2", "ups_modules"])
    assert len(charts) == 2 and "availability=F4" in text(charts[0])


def test_a_plan_written_by_hand_without_halls_still_draws():
    mda = Space("MDA", kind="mda", rows=[Row("A", "ai", racks=4)])
    plan = CapacityPlan("Hand", profiles=[RackProfile("ai", it_kw=10, weight_kg=500)], spaces=[mda])
    rs = review_set(plan)
    assert "plan.svg" in rs and "power-single-line.svg" in rs


@pytest.mark.skipif(importlib.util.find_spec("reportlab") is None, reason="needs reportlab")
def test_the_review_set_as_one_pdf():
    pdf = review_pdf(compose(Requirement("x", system="dgx-b200", sus=1)))
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page") >= 7
    # Found by the stress test: every page is a sheet, not the floor plan at 1:1 (a 59 × 139 m
    # page in I8, past the size a PDF viewer opens).
    sizes = set(re.findall(rb"/MediaBox \[ ?0 0 ([\d.]+) ([\d.]+)", pdf))
    assert sizes <= {(b"1224", b"792"), (b"792", b"1224")} and sizes, sizes


def test_single_line_boards_do_not_overlap_with_many_halls():
    """Found by the stress test: with three halls and an MDA the two boards overlapped."""
    import re

    from ictdesigntools.planning import Hall

    need = Requirement("Big", system="dgx-gb200", gpus=9216, availability="F4", phases=4)
    plan = compose(need, [Hall(racks_per_hall=48, racks_per_row=10)])
    svg = to_svg(power_single_line(plan).drawing())
    boards = [
        (float(x), float(w))
        for x, w in re.findall(
            r'translate\(([-\d.]+) [-\d.]+\)"><rect x="0" y="0" width="([\d.]+)" height="8"', svg
        )
    ]
    swgr = max(boards, key=lambda b: b[1])
    (ax, aw), (bx, _) = sorted(b for b in boards if b != swgr)  # DIST-A, DIST-B
    assert ax + aw <= bx, boards
    assert "7,500 kW provided" in svg
