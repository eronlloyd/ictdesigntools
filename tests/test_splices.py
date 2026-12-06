import csv
import io

import pytest

from ictdesigntools.cabling.splices import (
    SCHEDULE_HEADER,
    FiberCable,
    Splice,
    SplicePlan,
    check,
    color_of,
    colors,
    schedule,
    schedule_csv,
    splice_diagram,
    strand,
)
from ictdesigntools.draw import to_svg
from ictdesigntools.draw.dxf import to_dxf


class TestColourCode:
    def test_twelve_colours_in_tia_598_order(self):
        names = [c[0] for c in colors()]
        assert names == ["Blue", "Orange", "Green", "Brown", "Slate", "White", "Red", "Black",
                         "Yellow", "Violet", "Rose", "Aqua"]  # fmt: skip
        assert all(c[2].startswith("#") and len(c[2]) == 7 for c in colors())

    @pytest.mark.parametrize(
        ("position", "expected"),
        [
            (1, ("Blue", "")),
            (12, ("Aqua", "")),
            (13, ("Blue", "Black")),
            (20, ("Black", "Yellow")),  # black can't carry a black stripe
            (26, ("Orange", "Orange")),
            (25, ("Blue", "Orange")),
            (38, ("Orange", "Green")),
            (39, ("Green", "Green")),
            (48, ("Aqua", "Green")),
        ],
    )
    def test_stripes(self, position, expected):
        assert color_of(position) == expected

    @pytest.mark.parametrize("position", [0, 49])
    def test_out_of_range(self, position):
        with pytest.raises(ValueError):
            color_of(position)


class TestStrands:
    def test_tube_and_position(self):
        cable = FiberCable("F", 144)
        s = strand(cable, 30)
        assert (s.tube, s.tube_color, s.color, s.stripe) == (3, "Green", "White", "")
        assert strand(cable, 144).tube == 12 and strand(cable, 144).tube_color == "Aqua"

    def test_wide_tubes_use_stripes(self):
        cable = FiberCable("F", 48, fibers_per_tube=24)
        s = strand(cable, 20)
        assert (s.tube, s.color, s.stripe, s.label) == (1, "Black", "Yellow", "20 Black/Yellow")

    def test_tube_count(self):
        assert FiberCable("F", 13).tubes == 2
        assert FiberCable("F", 6, fibers_per_tube=6).tubes == 1

    def test_bad_cables_and_fibers(self):
        with pytest.raises(ValueError):
            FiberCable("F", 0)
        with pytest.raises(ValueError):
            FiberCable("F", 12 * 49)
        with pytest.raises(ValueError):
            strand(FiberCable("F", 12), 13)


def plan_144_to_two_72():
    f1, d1, d2 = FiberCable("F1", 144), FiberCable("D1", 72), FiberCable("D2", 72)
    plan = SplicePlan([f1], [d1, d2], tray_capacity=24, name="Closure 7")
    plan.join(f1, 1, d1, 1, count=36)
    plan.join(f1, 37, d2, 1, count=12)
    return plan


class TestPlan:
    def test_join_fills_trays_in_order(self):
        plan = plan_144_to_two_72()
        assert len(plan.splices) == 48
        assert [(s.tray, s.slot) for s in plan.splices[:2]] == [(1, 1), (1, 2)]
        assert (plan.splices[24].tray, plan.splices[24].slot) == (2, 1)
        assert (plan.splices[-1].tray, plan.splices[-1].slot) == (2, 24)
        assert plan.splices[-1] == Splice("F1", 48, "D2", 12, 2, 24)
        assert check(plan) == []

    def test_join_into_a_named_tray(self):
        a, b = FiberCable("A", 12), FiberCable("B", 12)
        plan = SplicePlan([a], [b])
        plan.join(a, 1, b, 1, count=2, tray=5, kind="mechanical")
        got = [(s.tray, s.slot, s.kind) for s in plan.splices]
        assert got == [(5, 1, "mechanical"), (5, 2, "mechanical")]

    def test_check_finds_problems(self):
        a, b = FiberCable("A", 12), FiberCable("B", 12)
        plan = SplicePlan([a], [b], tray_capacity=2)
        plan.join(a, 1, b, 1)
        plan.join(a, 1, b, 2)  # A1 twice
        plan.join(a, 12, b, 13)  # B has no 13
        plan.splices.append(Splice("A", 3, "B", 3, 1, 1))  # slot taken
        plan.splices.append(Splice("A", 4, "B", 4, 9, 3))  # past capacity
        plan.splices.append(Splice("X", 1, "B", 5, 9, 1))  # unknown cable
        problems = check(plan)
        assert any("A fiber 1 is spliced twice" in p for p in problems)
        assert "B has no fiber 13." in problems
        assert "Tray 1 slot 1 holds two splices." in problems
        assert any("past its 2 slots" in p for p in problems)
        assert any("No cable “X”" in p for p in problems)

    def test_schedule_and_csv(self):
        plan = plan_144_to_two_72()
        rows = schedule(plan)
        assert rows[0] == (1, 1, "F1", "1 Blue", 1, "Blue", "D1", "1 Blue", 1, "Blue", "fusion")
        assert rows[13][3] == "2 Orange" and rows[13][5] == "Orange"
        parsed = list(csv.reader(io.StringIO(schedule_csv(plan))))
        assert tuple(parsed[0]) == SCHEDULE_HEADER and len(parsed) == 49


class TestDiagram:
    def test_one_group_per_splice_with_meta(self):
        plan = plan_144_to_two_72()
        svg = to_svg(splice_diagram(plan), classes=True, interactive=True)
        assert svg.count('data-kind="splice"') == 48
        assert 'id="splice-2-24"' in svg or "splice-2-24" in svg
        assert "Closure 7" in svg

    def test_all_fibers_lists_spares(self):
        plan = plan_144_to_two_72()
        svg = to_svg(splice_diagram(plan, all_fibers=True))
        assert svg.count("· spare") == (144 - 48) + (72 - 36) + (72 - 12)

    def test_follows_the_splice_me_sheet_rules(self):
        from ictdesigntools.cabling.splices import SPLICE_COLORS, colors
        from ictdesigntools.draw import Group, Polyline, Rect, Text

        plan = plan_144_to_two_72()
        d = splice_diagram(plan)
        groups = [i for i in d.items if isinstance(i, Group)]
        code = {c[2].lower() for c in colors()}
        for g in groups:
            (line,) = g.items  # 4.4: nothing but the splice between the columns
            assert isinstance(line, Polyline) and len(line.points) in (2, 4)
            pts = line.points
            assert pts[0][1] == pts[1][1] and pts[-1][1] == pts[-2][1]  # 4.5: level at faces
            stroke = d.styles[line.style].stroke.lower()
            assert stroke in SPLICE_COLORS and stroke not in code  # 4.7
        # 4.7: labels are black and white; 4.1: a centred title block on top.
        texts = [i for i in d.items if isinstance(i, Text)]
        assert all(d.styles[t.style].color in ("#0b0b0b", "#52514e") for t in texts)
        title = texts[0]
        assert "Closure 7" in title.text and title.anchor == "middle"
        assert min(r.y for r in d.items if isinstance(r, Rect)) == 0

    def test_exports(self):
        d = splice_diagram(plan_144_to_two_72())
        assert b"LINE" in to_dxf(d)
        pytest.importorskip("reportlab")
        from ictdesigntools.draw.pdf import to_reportlab

        assert to_reportlab(d, 500, 700) is not None
