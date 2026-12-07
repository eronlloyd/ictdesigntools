import io
import math

import pytest

from ictdesigntools.draw import (
    RACK_UNIT_MM,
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
    Transform,
    Use,
    circle_hull,
    fit_size,
    grid,
    rack_y,
    rotate,
    scale,
    stack,
    svg_file,
    text_width,
    to_svg,
    translate,
    truncate,
    wrap,
)


def close(a, b, tol=1e-9):
    return all(math.isclose(x, y, abs_tol=tol) for x, y in zip(a, b, strict=True))


PORT = Component("port", (Rect(0, 0, 10, 8, stroke="#000", fill="#eee", rx=1.5),
                          Circle(5, 4, 2, fill="#333")), title="RJ45 jack")  # fmt: skip


def panel() -> Drawing:
    d = Drawing(title="Patch panel", layers={"PANEL": Layer(5)},
                styles={"face": Style(fill="#d9d7cf", stroke="#52514e")})  # fmt: skip
    d.add(
        Rect(0, 0, 100, 40, style="face", layer="PANEL", meta=Meta.of(id="panel", kind="panel")),
        *[Use(PORT, translate(5 + 12 * i, 5), meta=Meta.of(id=f"P{i + 1}", kind="port", row=1))
          for i in range(6)],
        Group((Text(50, 30, "Panel <A&B>", 5), Line(5, 35, 95, 35, arrow="both")),
              rotate(10, 50, 20), layer="NOTES"),
        Dim(0, 40, 100, 40, "100", offset=-8),
    )  # fmt: skip
    return d.fit(5)


class TestTransform:
    def test_rotation_is_counter_clockwise_on_the_page(self):
        assert close(rotate(90).apply(1, 0), (0, -1))  # right turns to up
        assert math.isclose(rotate(90).rotation, 90)

    def test_compose_applies_right_first(self):
        t = translate(10, 0) @ rotate(90)
        assert close(t.apply(1, 0), (10, -1))
        assert t == rotate(90).then(translate(10, 0))

    def test_rotation_about_a_point(self):
        assert close(rotate(180, 5, 5).apply(0, 0), (10, 10))

    def test_properties(self):
        assert scale(2).scale_factor == 2 and scale(2).is_similarity
        assert not scale(2, 1).is_similarity
        assert Transform.mirror_x().mirrored
        assert translate(1, 2).svg() == "translate(1 2)"
        assert rotate(90).svg() == "matrix(0 -1 1 0 0 0)"


class TestDrawing:
    def test_units_are_metric_by_default(self):
        assert Drawing().units == "mm"
        with pytest.raises(ValueError):
            Drawing(units="ft")

    def test_style_precedence(self):
        d = Drawing(styles={"wall": Style(fill="#111", stroke="#222", width=1.0)})
        r = Rect(0, 0, 1, 1, stroke="#f00", style="wall")
        s = d.style(r)
        assert (s.fill, s.stroke, s.width) == ("#111", "#f00", 1.0)  # own value wins
        dark = d.style(r, theme={"wall": Style(fill="#eee")})
        assert (dark.fill, dark.width) == ("#eee", 1.0)  # theme over the drawing's style
        assert d.style(Line(0, 0, 1, 1)).stroke  # lines are always inked
        assert d.style(Rect(0, 0, 1, 1)).stroke is None  # closed shapes only when asked

    def test_components_are_collected_once_and_names_are_unique(self):
        d = panel()
        assert [c.name for c in d.components()] == ["port"]
        clash = Component("port", (Circle(0, 0, 1),))
        with pytest.raises(ValueError):
            Drawing(items=[Use(PORT), Use(clash)]).components()

    def test_nested_components_come_first(self):
        panel_c = Component("panel", (Use(PORT), Use(PORT, translate(12, 0))))
        assert [c.name for c in Drawing(items=[Use(panel_c)]).components()] == ["port", "panel"]

    def test_walk_expands_groups_and_uses_with_layers(self):
        d = panel()
        placed = list(d.walk())
        circles = [(t, layer) for it, t, layer in placed if isinstance(it, Circle)]
        assert len(circles) == 6 and close(circles[1][0].apply(5, 4), (22, 9))
        texts = [layer for it, _, layer in placed if isinstance(it, Text)]
        assert texts == ["NOTES"]

    def test_bounds_follow_transforms(self):
        d = Drawing(items=[Group((Rect(0, 0, 10, 2),), rotate(90))])
        assert close(d.bounds(), (0, -10, 2, 0))
        assert Drawing().bounds() is None
        d.fit(1)
        assert close(d.view, (-1, -11, 4, 12))


class TestSvg:
    def test_components_go_in_defs_and_are_used(self):
        svg = to_svg(panel(), id_prefix="a-")
        assert svg.count('<g id="a-c-port">') == 1
        assert svg.count('href="#a-c-port"') == 6
        assert "<title>RJ45 jack</title>" in svg  # a use takes its component's title

    def test_meta_becomes_data_attributes(self):
        svg = to_svg(panel())
        assert 'data-id="P3" data-kind="port" data-row="1"' in svg
        assert 'data-id="panel" data-kind="panel"' in svg

    def test_text_is_escaped_and_nothing_is_styled_inline(self):
        svg = to_svg(panel())
        assert "Panel &lt;A&amp;B&gt;" in svg and "style=" not in svg

    def test_named_style_and_theme(self):
        svg = to_svg(panel(), theme={"face": Style(fill="#202020")})
        assert 'fill="#202020" stroke="#52514e"' in svg

    def test_shapes(self):
        d = Drawing(items=[
            Ring(5, 5, 4, 3, "#e8710a", edge="#000", title="A1"),
            Polygon(((0, 0), (1, 0), (0, 1)), fill="#abc", dash=True, stroke="#000"),
            Polyline(((0, 0), (1, 1), (2, 0))),
            Arc(0, 0, 5, 0, 90),
            Earth(0, 0, 100, 50, holes=((10, 10, 20, 20),)),
            Line(0, 0, 10, 0, arrow="end"),
        ])  # fmt: skip
        svg = to_svg(d)
        assert svg.count("<circle") == 4 and "stroke-dasharray" in svg
        assert svg.count("<path") == 5  # polygon, polyline, arc, earth, one arrowhead

    def test_file(self):
        body = svg_file(panel())
        assert body.startswith(b"<?xml") and b'xmlns="http://www.w3.org/2000/svg"' in body
        assert b'width="111.25mm" height="61.375mm"' in body

    def test_unknown_items_are_an_error(self):
        with pytest.raises(TypeError):
            to_svg(Drawing(items=["oops"]))


class TestText:
    def test_widths_match_helvetica(self):
        pdfmetrics = pytest.importorskip("reportlab.pdfbase.pdfmetrics")
        for s in ("24-port patch panel", "WWW", "il1", "Cat 6A · 23 AWG", "4 × 1¼ in – 90°"):
            assert math.isclose(text_width(s, 10), pdfmetrics.stringWidth(s, "Helvetica", 10),
                                rel_tol=0.02)  # fmt: skip

    def test_fit_truncate_wrap(self):
        w = text_width("Patch panel", 10)
        assert fit_size("Patch panel", 10, w * 2) == 10
        assert math.isclose(fit_size("Patch panel", 10, w / 2), 5)
        assert fit_size("Patch panel", 10, w / 2, smallest=6) is None
        cut = truncate("A very long label indeed", 10, 50)
        assert cut.endswith("…") and text_width(cut, 10) <= 50
        assert truncate("WWWW", 10, 1) == ""
        assert wrap("one two three four", 10, text_width("one two", 10)) == [
            "one two", "three", "four"]  # fmt: skip


class TestLayout:
    def test_grid_and_stack(self):
        assert grid(5, 2, 10, 20) == [(0, 0), (10, 0), (0, 20), (10, 20), (0, 40)]
        assert stack([1, 2, 3], gap=1) == [0, 2, 5]
        with pytest.raises(ValueError):
            grid(1, 0, 1, 1)

    def test_rack_units_count_from_the_bottom(self):
        assert rack_y(42, 1, 42) == 0  # the top unit
        assert math.isclose(rack_y(1, 2, 42), 40 * RACK_UNIT_MM)
        with pytest.raises(ValueError):
            rack_y(42, 2, 42)

    def test_hull_hugs_mixed_sizes(self):
        hull = circle_hull([(0, 0, 5), (12, 0, 2)])
        xs = [p[0] for p in hull]
        assert math.isclose(min(xs), -5) and math.isclose(max(xs), 14)


class TestPdf:
    def test_pdf(self):
        pdf = pytest.importorskip("ictdesigntools.draw.pdf")
        pytest.importorskip("reportlab")
        body = pdf.pdf_file(panel())
        assert body.startswith(b"%PDF")
        rd = pdf.to_reportlab(panel(), 300, 300)
        assert math.isclose(rd.width, 300)


class TestDxf:
    def doc(self, drawing):
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesigntools.draw.dxf import to_dxf

        return ezdxf.read(io.StringIO(to_dxf(drawing).decode()))

    def test_components_become_blocks(self):
        doc = self.doc(panel())
        msp = doc.modelspace()
        inserts = msp.query("INSERT")
        assert len(inserts) == 6 and {i.dxf.name for i in inserts} == {"port"}
        assert "port" in doc.blocks
        first = min(inserts, key=lambda i: i.dxf.insert.x)
        assert close((first.dxf.insert.x, first.dxf.insert.y), (5, -5))  # y flipped

    def test_layers_units_and_dimensions(self):
        doc = self.doc(panel())
        assert doc.layers.get("PANEL").color == 5 and "NOTES" in doc.layers
        assert doc.units == 4  # millimetres
        assert len(doc.modelspace().query("DIMENSION")) == 1
        inches = self.doc(Drawing(units="in", items=[Line(0, 0, 1, 1)]))
        assert inches.units == 1

    def test_text_keeps_its_place_and_turn(self):
        doc = self.doc(panel())
        text = doc.modelspace().query("TEXT").first
        assert math.isclose(text.dxf.rotation, 10)
        assert text.dxf.text == "Panel <A&B>"

    def test_hatches_colours_and_earth(self):
        d = Drawing(items=[
            Rect(0, 0, 10, 10, fill="#ccc", stroke="#000", style="concrete"),
            Circle(20, 5, 2, fill="#000", style="bar"),
            Ring(30, 5, 3, 2, "#e8710a", cad_color=True),
            Earth(0, 20, 40, 10, tile=2),
        ], styles={"concrete": Style(hatch=Hatch("AR-CONC", 0.1)),
                   "bar": Style(hatch=Hatch(color=1))})  # fmt: skip
        msp = self.doc(d).modelspace()
        patterns = sorted(h.dxf.pattern_name for h in msp.query("HATCH"))
        assert patterns == ["AR-CONC", "EARTH", "SOLID"]
        assert len(msp.query("LWPOLYLINE")) == 1  # the concrete's outline; the bar is hatch only
        coded = [c for c in msp.query("CIRCLE") if c.dxf.hasattr("true_color")]
        assert len(coded) == 2 and coded[0].dxf.true_color == 0xE8710A

    def test_rounded_rectangle_stays_inside_its_box(self):
        from ezdxf import path

        msp = self.doc(Drawing(items=[Rect(0, 0, 20, 10, rx=3, stroke="#000")])).modelspace()
        pts = list(path.make_path(msp.query("LWPOLYLINE").first).flattening(0.01))
        assert all(-1e-6 <= p.x <= 20 + 1e-6 and -10 - 1e-6 <= p.y <= 1e-6 for p in pts)
        xs = [p.x for p in pts]
        assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(20)
        corner = [p for p in pts if p.x < 3 and p.y > -3]  # the top-left corner is rounded
        assert all(math.dist((p.x, p.y), (3, -3)) == pytest.approx(3, abs=0.02) for p in corner)


class TestClassesAndInteractivity:
    def test_classes_name_styles_and_keep_attribute_fallbacks(self):
        d = Drawing(styles={"wall": Style(fill="#ccc", stroke="#000")})
        d.add(Rect(0, 0, 1, 1, style="wall"), Ring(0, 0, 2, 1, "#f00", style="Duct Wall"),
              Text(0, 0, "A", 1, style="label"), Circle(0, 0, 1))  # fmt: skip
        plain = to_svg(d)
        assert "class=" not in plain
        svg = to_svg(d, classes=True, class_prefix="x-")
        assert 'fill="#ccc" stroke="#000" stroke-width="0.35" class="x-wall"' in svg
        assert '<g class="x-duct-wall">' in svg and 'class="x-label"' in svg
        assert svg.count("class=") == 3  # the unstyled circle has none

    def test_interactive_marks_the_drawing(self):
        assert "<svg viewBox" in to_svg(panel())
        assert " data-draw-interactive " in to_svg(panel(), interactive=True)

    def test_script_and_stylesheet_ship_with_the_package(self):
        from ictdesigntools.draw import interactive_css, interactive_script

        js = interactive_script()
        assert "draw:select" in js and "data-draw-ref" in js and "window.ictDraw" in js
        assert "eval(" not in js and "innerHTML" not in js  # nothing a strict CSP would block
        assert ".is-selected" in interactive_css()
        assert "draw-tooltip" in js and "textContent" in js and ".draw-tooltip" in interactive_css()

    def test_hatch_outline_keeps_the_boundary_in_cad(self):
        d = Drawing(items=[Circle(0, 0, 1, fill="#000", style="bar"),
                           Circle(5, 0, 1, fill="#000", style="bar_outlined")],
                    styles={"bar": Style(hatch=Hatch(color=1)),
                            "bar_outlined": Style(hatch=Hatch(color=1, outline=True))})  # fmt: skip
        msp = TestDxf().doc(d).modelspace()
        assert len(msp.query("HATCH")) == 2
        assert [round(c.dxf.center.x) for c in msp.query("CIRCLE")] == [5]

    def test_entities_keep_an_upward_extrusion(self):
        """Written in world coordinates, not mirrored afterwards: CAD shows true positions."""
        d = panel()
        d.add(Group((Circle(5, 5, 1, stroke="#000"), Rect(0, 0, 4, 2, rx=0.5, stroke="#000")),
                    translate(200, 0)))  # fmt: skip
        msp = TestDxf().doc(d).modelspace()
        for e in msp.query("CIRCLE LWPOLYLINE HATCH"):
            assert e.dxf.extrusion.z > 0
        assert any(math.isclose(c.dxf.center.x, 205) and math.isclose(c.dxf.center.y, -5)
                   for c in msp.query("CIRCLE"))  # fmt: skip


def test_fill_opacity_in_svg_and_pdf():
    from ictdesigntools.draw import Drawing, Polygon, Rect, Style, to_svg

    d = Drawing(styles={"zone": Style(fill="#e34948", opacity=0.15)})
    d.add(Rect(0, 0, 10, 10, style="zone"), Polygon(((0, 0), (5, 5), (0, 5)), style="zone"))
    assert to_svg(d).count('fill="#e34948" fill-opacity="0.15"') == 2
    pytest.importorskip("reportlab")
    from ictdesigntools.draw.pdf import to_reportlab

    rd = to_reportlab(d, 100, 100)
    fills = [s.fillColor for s in rd.contents[0].contents]
    assert all(abs(f.alpha - 0.15) < 1e-9 for f in fills)
