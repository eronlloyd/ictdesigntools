"""Comparing two versions of a drawing: matching, grouping, moves, and the drawing of it."""

import pytest

from ictdesigntools.draw import (
    Drawing,
    Group,
    Layer,
    Line,
    Meta,
    Rect,
    Style,
    Text,
    Transform,
    scale,
    svg_file,
    to_svg,
    translate,
)
from ictdesigntools.draw.diff import (
    NEW,
    OLD,
    DiffError,
    Motion,
    Part,
    cloud,
    compare,
    delta,
    overlay,
    recolor,
)


def box(x, y=0.0, title="", **kw):
    return Rect(x, y, 10, 10, stroke="#000", title=title, **kw)


def switch(name, x, ratio="2:1"):
    """A schematic-like part: a group with a Meta, and a label beside it that has none."""
    body = Group((Rect(0, 0, 20, 8, stroke="#000"), Text(10, 4, name, 2)), translate(x, 0),
                 meta=Meta.of(name, "switch", tier="access"))  # fmt: skip
    return [body, Text(x + 10, 11, ratio, 1.5)]


class TestCompare:
    def test_the_same_drawing_has_no_changes(self):
        d = Drawing().add(box(0), Text(5, 15, "A", 2))
        diff = compare(d, d)
        assert not diff and len(diff.same) == 2

    def test_added_removed_and_changed(self):
        old = Drawing().add(box(0, title="A"), box(100, title="B"), box(200, title="C"))
        new = Drawing().add(box(0, title="A"), box(100, title="B", fill="#f00"),
                            Rect(300, 0, 20, 10, stroke="#000", title="D"))  # fmt: skip
        diff = compare(old, new)
        assert {(c.label, c.status) for c in diff.changes} == {
            ("B", "changed"), ("C", "removed"), ("D", "added")}  # fmt: skip
        assert diff.count("changed") == 1 and len(diff.same) == 1

    def test_changes_are_numbered_in_reading_order(self):
        old = Drawing().add(box(0, 0))
        new = Drawing().add(box(0, 0), box(200, 0, "right"), box(0, 200, "below"))
        assert [c.label for c in compare(old, new).changes] == ["right", "below"]

    def test_tolerance(self):
        old = Drawing().add(Line(0, 0, 10, 0))
        new = Drawing().add(Line(0, 0, 10.004, 0))
        assert not compare(old, new)
        assert compare(old, new, tolerance=0.001)

    def test_a_group_moved_by_its_transform_is_the_same_as_shapes_drawn_there(self):
        old = Drawing().add(Rect(10, 5, 4, 4, stroke="#000"), Text(12, 0, "x", 2))
        new = Drawing().add(Group((Rect(0, 0, 4, 4, stroke="#000"), Text(2, -5, "x", 2)),
                                  translate(10, 5)))  # fmt: skip
        assert not compare(old, new)

    def test_a_change_of_style_is_a_change(self):
        old = Drawing(styles={"cable": Style(stroke="#00f")}).add(Line(0, 0, 9, 0, style="cable"))
        new = Drawing(styles={"cable": Style(stroke="#f00")}).add(Line(0, 0, 9, 0, style="cable"))
        assert [c.status for c in compare(old, new).changes] == ["changed"]

    def test_ids_titles_and_layers_do_not_change_the_look(self):
        old = Drawing().add(Rect(0, 0, 5, 5, layer="a"))
        new = Drawing().add(Rect(0, 0, 5, 5, layer="b"))
        assert not compare(old, new)

    def test_ignored_layers_are_unchanged(self):
        old = Drawing().add(Text(0, 0, "Rev A", 2, layer="frame"), box(0))
        new = Drawing().add(Text(0, 0, "Rev B", 2, layer="frame/title"), box(0))
        assert compare(old, new)
        diff = compare(old, new, ignore_layers=["frame"])
        assert not diff and len(diff.same) == 2

    def test_a_part_and_its_label_are_one_change(self):
        old = Drawing().add(*switch("ACC-1", 0))
        new = Drawing().add(*switch("ACC-1", 0, ratio="1.2:1"))
        (c,) = compare(old, new).changes
        assert c.status == "changed" and c.label == "switch ACC-1"
        assert [p.shape.text for p in (*c.old, *c.new)] == ["2:1", "1.2:1"]
        new = Drawing().add(*switch("ACC-2", 100))
        (c,) = [c for c in compare(old, new).changes if c.status == "added"]
        assert c.label == "switch ACC-2" and len(c.new) == 3

    def test_a_part_replaced_in_place_is_one_change(self):
        old = Drawing().add(box(0, title="AD13 · cabinet"))
        new = Drawing().add(box(0, title="BATT-01 · cabinet", fill="#ccc"))
        (c,) = compare(old, new).changes
        assert c.status == "changed" and c.label == "AD13 replaced by BATT-01"

    def test_loose_shapes_of_one_kind_are_one_change_wherever_they_are(self):
        new = Drawing().add(*(Rect(x, 0, 2, 2, style="problem") for x in (0, 500, 1000)))
        (c,) = compare(Drawing(), new).changes
        assert c.label == "3 rects on 0" and len(c.areas) == 3

    def test_takes_anything_with_a_drawing_method(self):
        from ictdesigntools.draw.chart import BarChart, Series

        a = BarChart(("A", "B"), (Series("Fiber", (1.0, 2.0)),))
        b = BarChart(("A", "B"), (Series("Fiber", (1.0, 3.0)),))
        assert any(c.status == "changed" for c in compare(a, b).changes)
        with pytest.raises(DiffError, match="drawing"):
            compare(a, object())

    def test_errors(self):
        with pytest.raises(DiffError, match="units"):
            compare(Drawing(units="mm"), Drawing(units="in"))
        with pytest.raises(DiffError, match="tolerance"):
            compare(Drawing(), Drawing(), tolerance=0)


class TestMoves:
    def layouts(self):
        """A diagram whose layout moved every switch right when one was put first, and changed
        one ratio."""
        old = Drawing().add(*switch("ACC-1", 0), *switch("ACC-2", 40))
        new = Drawing().add(*switch("NEW", 0), *switch("ACC-1", 40),
                            *switch("ACC-2", 80, ratio="3:1"))  # fmt: skip
        return old, new

    def test_without_moves_a_move_is_a_change_of_the_design(self):
        diff = compare(*self.layouts())
        by = {c.label: c for c in diff.changes}
        assert by["switch ACC-1"].status == "moved"
        m = by["switch ACC-1"].motion
        assert (m.dx_mm, m.dy_mm, m.x_mm) == (40, 0, 10)
        assert m.y_mm == pytest.approx(5.95, abs=0.001)  # the middle of its box and label
        assert not by["switch ACC-1"].layout  # drawn in blue and red, with an arrow
        assert by["switch ACC-2"].status == "changed"  # its ratio too
        layers = [n.name for top in diff.drawing().layer_tree() for n in top.walk()]
        assert "moved" not in layers

    def test_moves_tells_moved_from_changed(self):
        diff = compare(*self.layouts(), moves=True)
        by = {c.label: c for c in diff.changes}
        assert by["switch ACC-1"].status == "moved"
        assert by["switch NEW"].status == "added"
        changed = by["switch ACC-2"]
        assert changed.status == "changed" and changed.offset == (40.0, 0.0)
        assert [p.shape.text for p in changed.old] == ["2:1"]
        assert [p.shape.text for p in changed.new] == ["3:1"]
        assert diff.changes[-1].status == "moved"  # moves are numbered last

    def test_loose_shapes_moved_together_are_a_move(self):
        legend = [Text(0, i * 5, f"Line {i}", 2) for i in range(4)]
        old = Drawing().add(*legend)
        new = Drawing().add(Group(tuple(legend), translate(300, 0)))
        (c,) = compare(old, new, moves=True).changes
        assert c.status == "moved" and len(c.moved_to) == 4

    def test_a_reshaped_part_with_the_same_model_data_is_a_move(self):
        meta = Meta.of("link-1", "link", speed="10G")
        old = Drawing().add(Group((Line(0, 0, 10, 10),), meta=meta))
        new = Drawing().add(Group((Line(0, 0, 30, 10),), meta=meta))
        assert compare(old, new).changes[0].status == "changed"
        assert compare(old, new, moves=True).changes[0].status == "moved"
        other = Drawing().add(
            Group((Line(0, 0, 30, 10),), meta=Meta.of("link-1", "link", speed="40G"))
        )
        assert compare(old, other, moves=True).changes[0].status == "changed"


class TestDrawing:
    def test_layers_for_each_change_with_old_and_new_sides(self):
        old = Drawing(layers={"equipment": Layer(5, label="Equipment")}).add(
            box(0, title="A", layer="equipment"), box(50, title="B", layer="equipment")
        )
        new = Drawing().add(box(0, title="A", layer="equipment"),
                            box(50, title="B", layer="equipment", fill="#0f0"),
                            box(100, title="C"))  # fmt: skip
        d = compare(old, new).drawing()
        names = [n.name for top in d.layer_tree() for n in top.walk()]
        assert names == ["unchanged", "unchanged/equipment", "changes", "changes/01",
                         "changes/01/old", "changes/01/new", "changes/01/labels", "changes/02",
                         "changes/02/new", "changes/02/labels", "notes"]  # fmt: skip
        assert d.layer("changes/01").label == "1 · changed · B"
        assert d.layer("unchanged/equipment").label == "Equipment"

    def test_old_is_blue_and_new_is_red(self):
        old = Drawing().add(box(0, title="A"))
        new = Drawing().add(box(0, title="A", fill="#0f0"))
        svg = to_svg(compare(old, new).drawing(clouds=False, key=False))
        assert f'stroke="{OLD}"' in svg and f'stroke="{NEW}"' in svg

    def test_moves_are_hidden_until_switched_on(self):
        old, new = TestMoves().layouts()
        diff = compare(old, new, moves=True)
        moved = next(c for c in diff.changes if c.status == "moved")
        d = diff.drawing()
        assert d.layer("moved").visible is False
        assert moved.layer_name.startswith("moved/")
        assert diff.drawing(show_moves=True).layer("moved").visible is True
        svg = to_svg(d)
        assert 'data-layer="moved" display="none"' in svg
        assert 'data-layer="changes/02/old"' in svg  # ACC-2's old ratio, moved to where it is

    def test_options(self):
        old, new = Drawing().add(box(0)), Drawing().add(box(0), box(50, title="B"))
        d = compare(old, new).drawing(clouds=False, key=False, unchanged=False, title="Rev B")
        assert d.title == "Rev B"
        assert [n.name for top in d.layer_tree() for n in top.walk()] == [
            "changes", "changes/01", "changes/01/new"]  # fmt: skip
        assert overlay(old, new).title == "Compare: drawing"

    def test_every_output_writes_it(self):
        pytest.importorskip("reportlab")
        from ictdesigntools.draw.pdf import pdf_file

        old, new = TestMoves().layouts()
        d = compare(old, new, moves=True).drawing()
        assert svg_file(d).startswith(b"<?xml")
        pdf = pdf_file(d)
        assert b"/OCProperties" in pdf and b"Old \\(blue\\)" in pdf

    def test_recolor_keeps_line_width_and_drops_layer_and_meta(self):
        d = Drawing(stroke=0.5)
        p = Part(Rect(0, 0, 1, 1, fill="#abc", width=2.0, layer="x", meta=Meta.of("r")),
                 translate(0, 0), "x")  # fmt: skip
        (r,) = recolor(p, d, "old")
        assert (r.width, r.layer, r.meta, r.style, r.fill) == (2.0, "0", Meta(), "diff-old-fill",
                                                                None)  # fmt: skip
        (r,) = recolor(p, d, "new", fill=False)
        assert r.style == "diff-new-line"

    def test_cloud_and_delta(self):
        c = cloud((0, 0, 10, 5), 2.5)
        assert c.points[0] == c.points[-1]
        xs = [x for x, _ in c.points]
        assert min(xs) < 0 and max(xs) > 10  # the scallops bulge outward
        tri, text = delta(0, 0, 3, 7, NEW)
        assert text.text == "7" and tri.stroke == NEW


class TestRasterOverlay:
    def test_pixels_in_one_image_are_its_color(self):
        pytest.importorskip("PIL")
        from PIL import Image

        from ictdesigntools.draw.diff import raster_overlay

        a, b = Image.new("L", (3, 1), 255), Image.new("L", (3, 1), 255)
        a.putpixel((0, 0), 0)
        b.putpixel((1, 0), 0)
        a.putpixel((2, 0), 0)
        b.putpixel((2, 0), 0)
        out = raster_overlay(a, b)
        assert [out.getpixel((i, 0)) for i in range(3)] == [(31, 95, 209), (215, 38, 61),
                                                            (185, 183, 176)]  # fmt: skip
        with pytest.raises(DiffError, match="same size"):
            raster_overlay(a, Image.new("L", (2, 2)))


class TestMotion:
    def cabinet(self, x, y, name, turn=0.0):
        """A cabinet named for its grid position, its front edge marked."""
        body = (Rect(0, 0, 600, 1000, stroke="#000", title=f"{name} · cabinet"),
                Line(0, 1000, 600, 1000, width=20),
                Text(300, 500, name, 100, rotate=90))  # fmt: skip
        return Group(body, translate(x, y) @ Transform.rotate(turn, 300, 500))

    def test_a_part_moved_to_another_row_and_turned_is_one_change(self):
        old = Drawing().add(self.cabinet(0, 0, "AJ14"), self.cabinet(600, 0, "AK14"))
        new = Drawing().add(self.cabinet(0, 0, "AJ14"), self.cabinet(3000, 4000, "AN17", 180))
        (c,) = compare(old, new).changes
        assert (c.status, c.label, c.title) == ("moved", "AK14 to AN17", "Moved and rotated")
        assert c.motion == Motion(2400, 4000, 180.0, x_mm=900, y_mm=500)
        assert c.describe() == ("1. Moved and rotated: AK14 to AN17 (layer 0), 2.4 m right, "
                                "4 m down; rotated 180°")  # fmt: skip

    def test_a_part_with_an_id_is_not_relocated_to_another_id(self):
        a = Group((Rect(0, 0, 5, 5, stroke="#000"),), meta=Meta.of("r1", "rack"))
        b = Group((Rect(0, 0, 5, 5, stroke="#000"),), translate(50, 0), meta=Meta.of("r2", "rack"))
        statuses = sorted(c.status for c in compare(Drawing().add(a), Drawing().add(b)).changes)
        assert statuses == ["added", "removed"]

    def test_scale_and_turn(self):
        part = (Rect(0, 0, 10, 4, stroke="#000"), Text(5, 2, "x", 1))
        old = Drawing().add(Group(part, title="P"))
        new = Drawing().add(Group(part, Transform.rotate(90, 5, 2) @ scale(2), title="P"))
        (c,) = compare(old, new).changes
        assert c.title == "Moved, rotated and scaled"
        assert (c.motion.rotate_deg, c.motion.scale) == (90.0, 2.0)

    def test_lines_that_only_fit_a_turn_were_reshaped(self):
        meta = Meta.of("link-1", "link", speed="10G")
        old = Drawing().add(Group((Line(0, 0, 10, 10),), meta=meta))
        new = Drawing().add(Group((Line(0, 0, 30, 10),), meta=meta))
        (c,) = compare(old, new, moves=True).changes
        assert (c.status, c.motion, c.title) == ("moved", None, "Reshaped")

    def test_describe(self):
        assert Motion(-1500, 0).describe() == "1.5 m left"
        assert Motion(0, 0, -45).describe() == "rotated 45° clockwise"
        assert Motion(12.5, 0).describe("in") == "12.5 in right"
        assert not Motion()

    def test_the_arrow_goes_from_where_it_was_to_where_it_is(self):
        old = Drawing().add(self.cabinet(0, 0, "AJ14"))
        new = Drawing().add(self.cabinet(3000, 0, "AN14"))
        d = compare(old, new).drawing()
        (line,) = [it for n in d.layer_tree()[0].walk() for g in n.items
                   for it in getattr(g, "items", ())
                   if isinstance(it, Line) and it.arrow]  # fmt: skip
        assert (line.x1, line.y1, line.x2, line.y2) == (300, 500, 3300, 500)
