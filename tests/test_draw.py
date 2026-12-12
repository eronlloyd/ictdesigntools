import io
import math

import pytest

from ictdesigntools.draw import (
    ANNOTATIONS,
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
    LayerError,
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
    annotation,
    circle_hull,
    fit_size,
    grid,
    rack_y,
    rotate,
    scale,
    stack,
    standard_layers,
    svg_file,
    text,
    text_width,
    to_svg,
    translate,
    truncate,
    wrap,
)
from ictdesigntools.draw.drawing import text_box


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

    def test_a_restyled_drawing_draws_its_new_look(self):
        # Looks are worked out once per distinct look; changing a style must still show.
        d = Drawing(styles={"wall": Style(fill="#111")})
        r = Rect(0, 0, 1, 1, style="wall")
        assert d.style(r).fill == "#111"
        d.styles["wall"] = Style(fill="#222")
        assert d.style(r).fill == "#222"
        assert d.style(r, theme={"wall": Style(fill="#333")}).fill == "#333"
        assert d.style(r) is d.style(Rect(5, 5, 2, 2, style="wall"))  # one look, shared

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

    def test_attribute_values_are_quoted_whatever_they_hold(self):
        from xml.etree import ElementTree

        svg = to_svg(panel(), standalone=True, css_class='a" onload="alert(1)')
        root = ElementTree.fromstring(svg)
        assert root.get("class") == 'a" onload="alert(1)' and root.get("onload") is None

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
    def test_widths_are_the_bundled_fonts(self):
        ttlib = pytest.importorskip("fontTools.ttLib")
        font = ttlib.TTFont(text.FONT_FILE)
        cmap, hmtx, em = font.getBestCmap(), font["hmtx"], font["head"].unitsPerEm
        for s in (
            "24-port patch panel",
            "WWW",
            "il1",
            "Cat 6A · 23 AWG",
            "4 × 1¼ in – 90°",
            "⌀ 25",
        ):
            expected = sum(hmtx[cmap[ord(c)]][0] for c in s) * 10 / em
            assert math.isclose(text_width(s, 10), expected)
        assert math.isclose(text.CAP_HEIGHT, font["glyf"]["H"].yMax / em)
        assert math.isclose(text.DESCENT, -font["hhea"].descent / em)

    def test_widths_are_what_png_draws(self):
        image_font = pytest.importorskip("PIL.ImageFont")
        f = image_font.truetype(text.FONT_FILE, 1000, layout_engine=image_font.Layout.BASIC)
        for s in ("Main distribution area", "AV To", "1,604 m³/min ±0.5"):
            assert math.isclose(text_width(s, 1000), f.getlength(s), rel_tol=0.002)

    def test_the_font_draws_the_symbols_drawings_use(self):
        assert all(text.has_glyph(c) for c in "⌀±×−–—°²³µΩΦ≤≥→·½")
        assert not text.has_glyph("中")

    def test_lines_and_baselines(self):
        assert text_width("short\nmuch longer", 10) == text_width("much longer", 10)
        cap, step = 10 * text.CAP_HEIGHT, 12.0
        assert text.text_height("A\nB\nC", 10) == pytest.approx(cap + 2 * step)
        rows = {v: [b for _, b in text.baselines("A\nB", 10, v)] for v in text.VALIGNS}
        assert rows["baseline"] == [0, step]
        assert rows["top"] == pytest.approx([cap, cap + step])
        assert rows["bottom"] == pytest.approx([-step, 0])
        assert rows["middle"] == pytest.approx([(cap - step) / 2, (cap + step) / 2])
        assert text.baselines("A", 10)[0][1] == pytest.approx(cap / 2)  # centered on capitals
        with pytest.raises(ValueError, match="valign"):
            text.baselines("A", 10, "center")

    def test_a_text_box_covers_its_lines(self):
        one, two = Text(0, 0, "Rack", 10), Text(0, 0, "Rack\nRow A", 10, valign="top")
        ys = [y for _, y in text_box(one)]
        assert min(ys) == pytest.approx(-10 * text.CAP_HEIGHT / 2)
        ys = [y for _, y in text_box(two)]
        assert min(ys) == 0 and max(ys) == pytest.approx(
            10 * (text.CAP_HEIGHT + 1.2 + text.DESCENT)
        )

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
        assert doc.units == 4  # millimeters
        assert len(doc.modelspace().query("DIMENSION")) == 1
        inches = self.doc(Drawing(units="in", items=[Line(0, 0, 1, 1)]))
        assert inches.units == 1

    def test_text_keeps_its_place_and_turn(self):
        doc = self.doc(panel())
        text = doc.modelspace().query("TEXT").first
        assert math.isclose(text.dxf.rotation, 10)
        assert text.dxf.text == "Panel <A&B>"

    def test_hatches_colors_and_earth(self):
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


def layered() -> Drawing:
    """Content on standard layers, a sublayer, a hidden and locked layer, and layer "0"."""
    d = Drawing(view=(0, 0, 100, 60),
                layers=standard_layers("equipment", "cabling", "labels")
                | {"cabling/fiber": Layer(4, label="Fiber"),
                   "notes": Layer(label="Notes", visible=False, printable=False, locked=True)},
                styles={"tag": Style(color="#333", layer="labels")})  # fmt: skip
    d.add(
        Rect(0, 0, 100, 60, stroke="#999"),
        Group((Line(5, 30, 90, 30, layer="cabling/fiber"), Text(50, 35, "F1", 3, style="tag"),
               Rect(5, 5, 40, 20, stroke="#000")),
              translate(0, 2), layer="equipment", meta=Meta.of(id="row-a", kind="row")),
        Text(50, 50, "Hidden note", 3, layer="notes"),
    )  # fmt: skip
    return d


def _pdf_streams(raw: bytes) -> list[bytes]:
    """The content of every stream in a reportlab PDF (ASCII85, then Flate)."""
    import base64
    import re
    import zlib

    found = re.findall(rb"/ASCII85Decode /FlateDecode \][^>]*>>\s*stream\r?\n(.*?)endstream", raw,
                       re.S)  # fmt: skip
    return [zlib.decompress(base64.a85decode(m.strip().removesuffix(b"~>"))) for m in found]


class TestLayers:
    def test_a_shape_takes_its_own_then_its_styles_then_its_groups_layer(self):
        d = layered()
        placed = {getattr(it, "text", type(it).__name__): layer for it, _, layer in d.walk()}
        assert placed == {"Rect": "equipment", "Line": "cabling/fiber", "F1": "labels",
                          "Hidden note": "notes"}  # fmt: skip
        assert d.layer_of(Rect(0, 0, 1, 1)) == "0"

    def test_the_tree_stacks_layers_and_cuts_groups_by_layer(self):
        tree = layered().layer_tree()
        assert [n.name for n in tree] == ["0", "equipment", "cabling", "labels", "notes"]
        cabling = tree[2]
        assert cabling.items == () and [s.name for s in cabling.sublayers] == ["cabling/fiber"]
        assert cabling.sublayers[0].label == "Fiber" and cabling.label == "Cabling"
        row = tree[1].items[0]  # the group, cut down to its part on this layer
        assert isinstance(row, Group) and [type(it) for it in row.items] == [Rect]
        assert row.meta.id == "row-a" and row.transform == translate(0, 2)
        assert (
            Drawing(items=[Rect(0, 0, 1, 1), Dim(0, 0, 1, 0, "1", 1)]).layer_tree()[1].name
            == "dimensions"
        )
        assert Drawing(items=[Rect(0, 0, 1, 1)]).layer_tree() == ()

    def test_undeclared_layers_follow_the_standard_order_then_first_use(self):
        d = Drawing(items=[Text(0, 0, "a", 1, layer="mine"), Text(0, 0, "b", 1, layer="labels"),
                           Line(0, 0, 1, 1, layer="cabling")])  # fmt: skip
        assert [n.name for n in d.layer_tree()] == ["cabling", "labels", "mine"]

    def test_sublayers_inherit_settings_but_not_labels(self):
        d = Drawing(layers={"power": Layer(1, label="Power", visible=False)})
        assert d.layer("power/feed-a") == Layer(1, visible=False)
        assert d.layer("other") == Layer()

    def test_standard_layers_and_names_are_checked(self):
        assert list(standard_layers("notes", "spaces")) == ["spaces", "notes"]
        assert list(standard_layers())[:3] == ["frame", "spaces", "grid"]
        with pytest.raises(LayerError, match="No standard layer"):
            standard_layers("wiring")
        for bad in ("a//b", "a:b", "/a"):
            with pytest.raises(LayerError):
                Drawing(items=[Line(0, 0, 1, 1, layer=bad)]).layer_tree()

    def test_svg_writes_inkscape_layers(self):
        from xml.etree import ElementTree

        svg = svg_file(layered()).decode()
        assert 'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"' in svg
        root = ElementTree.fromstring(svg)
        ink = "{http://www.inkscape.org/namespaces/inkscape}"
        layers = [g for g in root.iter("{http://www.w3.org/2000/svg}g")
                  if g.get(ink + "groupmode") == "layer"]  # fmt: skip
        assert [g.get(ink + "label") for g in layers] == ["0", "Equipment", "Cabling", "Fiber",
                                                          "Labels", "Notes"]  # fmt: skip
        assert layers[3] in list(layers[2])  # the sublayer is nested in its parent
        notes = layers[-1]
        assert notes.get("display") == "none"
        assert notes.get("{http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd}insensitive")
        assert notes.get("id") == "layer-notes" and layers[3].get("id") == "layer-cabling--fiber"
        assert layers[3].get("data-layer") == "cabling/fiber"
        assert svg.count('data-id="row-a"') == 3  # the group, once in each of its layers

    def test_svg_without_layers_keeps_drawing_order(self):
        assert "inkscape" not in to_svg(layered(), layers=False)
        assert "inkscape" not in to_svg(Drawing(items=[Rect(0, 0, 1, 1)]))

    def test_pdf_writes_optional_content(self):
        pytest.importorskip("reportlab")
        import re

        from ictdesigntools.draw.pdf import pdf_pages

        raw = pdf_pages([layered(), layered()])
        names = re.findall(rb"/Name \(([^)]*)\) /Type /OCG", raw)
        assert names == [b"0", b"Equipment", b"Cabling", b"Fiber", b"Labels", b"Notes"]
        assert b"/OCProperties" in raw  # one group a layer, shared by both pages
        assert b"/Order [" in raw and b"/Locked [" in raw and b"/OFF [" in raw
        assert b"/PrintState /OFF" in raw and b"/Event /Print" in raw
        pages = [s for s in _pdf_streams(raw) if b" BDC" in s]
        assert len(pages) == 2
        for s in pages:
            assert s.count(b" BDC") == s.count(b"EMC") == 6
            cabling, fiber = s.index(b"/OC3 BDC"), s.index(b"/OC4 BDC")
            assert cabling < fiber and b"EMC" not in s[cabling:fiber]  # fiber inside cabling
        assert raw.count(b"/Properties <<") == 2

    def test_pdf_without_layers_has_no_optional_content(self):
        pytest.importorskip("reportlab")
        from ictdesigntools.draw.pdf import pdf_file

        assert b"/OCProperties" not in pdf_file(layered(), layers=False)
        assert b"/OCProperties" not in pdf_file(Drawing(items=[Rect(0, 0, 1, 1)]))

    def test_dxf_maps_layers_and_their_settings(self):
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesigntools.draw.dxf import to_dxf

        doc = ezdxf.read(io.StringIO(to_dxf(layered()).decode()))
        fiber, notes = doc.layers.get("cabling-fiber"), doc.layers.get("notes")
        assert fiber.color == 4 and fiber.description == "Fiber"
        assert not notes.is_on() and notes.is_locked() and notes.dxf.plot == 0
        on = {e.dxf.text: e.dxf.layer for e in doc.modelspace().query("TEXT")}
        assert on == {"F1": "labels", "Hidden note": "notes"}


class TestAnnotations:
    def test_annotation_sublayers(self):
        assert annotation("cabling") == "cabling/labels"
        assert annotation("equipment/ports", "dimensions") == "equipment/ports/dimensions"
        assert ANNOTATIONS == ("labels", "dimensions", "notes")
        with pytest.raises(LayerError, match="No annotation kind"):
            annotation("cabling", "tags")

    def test_annotations_stack_over_their_parts_and_hide_with_them(self):
        d = Drawing(layers={"cabling": Layer(3, visible=False)})
        d.add(Text(0, 0, "C1", 2, layer="cabling/labels"),
              Dim(0, 0, 10, 0, "10", 2, layer="cabling/dimensions"),
              Line(0, 0, 10, 0, layer="cabling/fiber"),
              Line(0, 1, 10, 1, layer="cabling"))  # fmt: skip
        (cabling,) = d.layer_tree()
        assert [s.name for s in cabling.sublayers] == ["cabling/fiber", "cabling/labels",
                                                       "cabling/dimensions"]  # fmt: skip
        assert not d.layer("cabling/labels").visible  # hidden with the cables they annotate
        svg = to_svg(d)
        assert svg.index('data-layer="cabling/fiber"') < svg.index('data-layer="cabling/labels"')

    def test_pdf_panel_merges_each_pages_order(self):
        pytest.importorskip("reportlab")
        import re

        from ictdesigntools.draw.pdf import pdf_pages

        first = Drawing(
            items=[Line(0, 0, 1, 1, layer="equipment"), Line(0, 0, 1, 1, layer="notes")]
        )
        second = Drawing(items=[Line(0, 0, 1, 1, layer="equipment"),
                                Text(0, 0, "E1", 1, layer="equipment/labels"),
                                Line(0, 0, 1, 1, layer="cabling")])  # fmt: skip
        raw = pdf_pages([first, second])
        names = dict(re.findall(rb"(\d+) 0 obj\s*<<\s*/Name \(([^)]*)\) /Type /OCG", raw))
        order = re.search(rb"/Order \[([^\]]*\[[^\]]*\][^\]]*)\]", raw).group(1)
        refs = [names[n] for n in re.findall(rb"(\d+) 0 R", order)]
        assert refs == [b"Equipment", b"Labels", b"Cabling", b"Notes"]  # page 2's order kept


class TestHatches:
    SQUARE = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))

    def test_lines_are_spaced_angled_and_cut_to_the_outline(self):
        from ictdesigntools.draw.drawing import hatch_segments

        segs = hatch_segments(self.SQUARE, Hatch("ANSI31"))
        assert len(segs) == 5  # 45° lines 3.175 mm apart across a 10 mm square
        for x1, y1, x2, y2 in segs:
            assert all(-1e-9 <= v <= 10 + 1e-9 for v in (x1, y1, x2, y2))
            assert math.isclose(
                x2 - x1, -(y2 - y1), abs_tol=1e-9
            )  # rising to the right on the page
        turned = hatch_segments(self.SQUARE, Hatch("ANSI31", angle=90))
        assert all(math.isclose(x2 - x1, y2 - y1, abs_tol=1e-9) for x1, y1, x2, y2 in turned)

    def test_scale_units_and_holes_in_the_outline(self):
        from ictdesigntools.draw.drawing import hatch_segments

        assert len(hatch_segments(self.SQUARE, Hatch("NET"))) == 2 * 4  # 3.175 mm grid
        assert len(hatch_segments(self.SQUARE, Hatch("NET", scale=0.5))) == 2 * 7
        assert len(hatch_segments(self.SQUARE, Hatch("NET"), units="in")) == 2 * 81  # 1/8 in
        ring = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0), (3, 3), (3, 7), (7, 7), (7, 3), (3, 3)]
        inside = [s for s in hatch_segments(ring, Hatch("NET"))
                  if 3 < (s[0] + s[2]) / 2 < 7 and 3 < (s[1] + s[3]) / 2 < 7]  # fmt: skip
        assert not inside  # even-odd: the inner loop is a hole

    def test_solid_and_unknown_patterns_draw_no_strokes(self):
        from ictdesigntools.draw.drawing import hatch_segments

        assert hatch_segments(self.SQUARE, Hatch("SOLID")) == []
        assert hatch_segments(self.SQUARE, Hatch("HEX")) == []  # DXF only
        from ictdesigntools.draw import hatches

        assert {"SOLID", "ANSI31", "ANSI37", "EARTH", "AR-CONC"} <= set(hatches())

    def test_too_fine_a_pattern_for_the_shape_is_refused(self):
        from ictdesigntools.draw.drawing import hatch_segments

        big = [(0, 0), (1e6, 0), (1e6, 1e6), (0, 1e6)]
        with pytest.raises(ValueError, match="raise its scale"):
            hatch_segments(big, Hatch("ANSI31"))

    def test_every_output_draws_the_pattern(self):
        d = Drawing(styles={"steel": Style(fill="#eee", stroke="#000", hatch=Hatch("ANSI32"))})
        d.add(Rect(0, 0, 20, 10, style="steel"), Circle(30, 5, 5, style="steel"),
              Polygon(((40, 0), (50, 0), (45, 10)), style="steel"))  # fmt: skip
        assert to_svg(d).count('data-hatch="ANSI32"') == 3
        pytest.importorskip("reportlab")
        from ictdesigntools.draw.pdf import to_reportlab

        drawn = to_reportlab(d, 100, 100).contents[0].contents
        assert len(drawn) == 6  # each shape, then its hatch strokes
        pytest.importorskip("PIL")
        from ictdesigntools.draw.png import to_image

        plain = to_image(Drawing(view=d.view).add(Rect(0, 0, 20, 10, fill="#eee")), dpi=200)
        hatched = to_image(d, dpi=200)

        def dark(img) -> int:
            return img.convert("L").point(lambda v: 255 if v < 100 else 0).histogram()[255]

        assert dark(hatched) > dark(plain) + 200


class TestLinetypes:
    def drawing(self) -> Drawing:
        d = Drawing(stroke=0.25, styles={"axis": Style(stroke="#000", width=0.5,
                                                       linetype="CENTER")})  # fmt: skip
        return d.add(Line(0, 0, 100, 0, style="axis"), Line(0, 10, 100, 10, dash=True))

    def test_names_and_iso_proportions(self):
        from ictdesigntools.draw import linetype_pattern, linetypes

        assert {"CONTINUOUS", "DASHED", "HIDDEN", "CENTER", "PHANTOM", "DOT"} <= set(linetypes())
        assert linetype_pattern("dashed") == (12, -3)  # ISO 128-2 No. 02: 12 d, gap 3 d
        assert linetype_pattern("CONTINUOUS") == ()
        with pytest.raises(ValueError, match="No line type 'WAVY'"):
            linetype_pattern("WAVY")

    def test_a_pattern_scales_with_the_lines_width_and_wins_over_dash(self):
        from ictdesigntools.draw.drawing import dash_pattern

        assert dash_pattern(Style(linetype="CENTER"), 0.5, 0.25) == (12, 1.5, 0.25, 1.5)
        assert dash_pattern(Style(linetype="DASHED", dash=True), 1, 0.25) == (12, 3)
        assert dash_pattern(Style(dash=True), 1, 0.25) == (1.5, 1.0)  # the library's own dash
        assert dash_pattern(Style(linetype="CONTINUOUS", dash=True), 1, 0.25) == ()
        assert dash_pattern(Style(), 1, 0.25) == ()

    def test_svg_and_pdf_dash_arrays(self):
        svg = to_svg(self.drawing())
        assert 'stroke-dasharray="12 1.5 0.25 1.5"' in svg and 'stroke-dasharray="1.5 1"' in svg
        pytest.importorskip("reportlab")
        from ictdesigntools.draw.pdf import to_reportlab

        lines = to_reportlab(self.drawing(), 100, 100).contents[0].contents
        assert [ln.strokeDashArray for ln in lines] == [[12, 1.5, 0.25, 1.5], [1.5, 1.0]]

    def test_dxf_defines_iso_linetypes_and_scales_each_line(self):
        doc = TestDxf().doc(self.drawing())
        center = doc.linetypes.get("CENTER")
        assert "ISO 128-2" in center.dxf.description
        lines = sorted(doc.modelspace().query("LINE"), key=lambda e: e.dxf.start.y)
        dashed, axis = lines
        assert (axis.dxf.linetype, axis.dxf.ltscale) == ("CENTER", 0.5)
        assert (dashed.dxf.linetype, dashed.dxf.ltscale) == ("DASHED", 0.125)

    def test_png_draws_the_pattern(self):
        pytest.importorskip("PIL")
        from ictdesigntools.draw.png import _pattern

        runs = _pattern([(0.0, 0.0), (60.0, 0.0)], [24, 3, 1, 3])
        assert [round(r[-1][0] - r[0][0], 6) for r in runs] == [24, 1, 24, 1]

    def test_an_unknown_linetype_is_named_in_the_error(self):
        d = Drawing().add(Line(0, 0, 1, 1, style="s"))
        d.styles["s"] = Style(linetype="ZIGZAG")
        with pytest.raises(ValueError, match="ZIGZAG"):
            to_svg(d)


def test_the_pdf_writer_skips_reportlabs_attribute_checks_but_not_everyone_elses():
    shapes = pytest.importorskip("reportlab.graphics.shapes")
    from ictdesigntools.draw.pdf import _shapes

    _circle, _group, _line, path, _string, _rect = _shapes()
    unchecked = path()
    unchecked.strokeWidth = "a"  # not checked
    assert issubclass(path, shapes.Path) and unchecked.strokeWidth == "a"
    with pytest.raises(AttributeError):
        shapes.Path().strokeWidth = "a"  # reportlab's own class still checks


def test_the_pdf_writer_draws_primitives_and_knows_no_kind_of_shape():
    pytest.importorskip("reportlab")
    import ictdesigntools.draw.pdf as module
    from ictdesigntools.draw import shapes

    assert not {c.__name__ for c in shapes.SHAPES} & set(vars(module))


def test_pdf_arcs_are_curves_and_rectangles_and_circles_stay_reportlabs_own():
    rl = pytest.importorskip("reportlab.graphics.shapes")
    from ictdesigntools.draw.pdf import to_reportlab

    d = Drawing().add(Rect(0, 0, 10, 5, rx=1, stroke="#000"), Circle(20, 2, 2, fill="#000"),
                      Arc(30, 2, 2, 0, 180, stroke="#000"), Line(0, 8, 10, 8))  # fmt: skip
    d.fit(1)
    rect, circle, arc, line = to_reportlab(d, 200, 100).contents[0].contents
    assert isinstance(rect, rl.Rect) and (rect.rx, rect.width) == (1, 10)
    assert isinstance(circle, rl.Circle) and isinstance(line, rl.Line)
    assert isinstance(arc, rl.Path) and arc.operators == [0, 2, 2]  # move, then two curves


class TestSvgElements:
    def test_the_svg_writer_draws_primitives_and_knows_no_kind_of_shape(self):
        import ictdesigntools.draw.svg as module
        from ictdesigntools.draw import shapes

        assert not {c.__name__ for c in shapes.SHAPES} & set(vars(module))

    def test_a_rectangle_circle_and_line_are_their_own_elements_but_a_polygon_is_a_path(self):
        d = Drawing().add(Rect(0, 0, 4, 2), Circle(9, 1, 1), Line(0, 5, 4, 5),
                          Polygon(((0, 0), (4, 0), (4, 2), (0, 2))))  # fmt: skip
        svg = to_svg(d)
        assert [svg.count(f"<{tag} ") for tag in ("rect", "circle", "line", "path")] == [1, 1, 1, 1]

    def test_an_arc_is_one_arc_command_and_a_full_turn_is_two(self):
        svg = to_svg(Drawing().add(Arc(5, 5, 3, 30, 300, stroke="#000"), Arc(20, 5, 3, 0, 360)))
        assert 'd="M7.5981 3.5A3 3 0 1 0 6.5 7.5981"' in svg  # 270° counter-clockwise: large
        assert 'd="M23 5A3 3 0 0 0 17 5A3 3 0 0 0 23 5"' in svg  # two half turns
        assert "L" not in svg[svg.index("<path") : svg.index("</svg>")]

    def test_a_clip_is_a_clip_path_around_its_group(self):
        group = Group((Rect(0, 0, 20, 20, fill="#f00"),), clip=(5, 5, 6, 6))
        svg = to_svg(Drawing().add(group), id_prefix="a-")
        assert '<clipPath id="a-clip-1"><rect x="5" y="5" width="6" height="6"/></clipPath>' in svg
        assert '<g clip-path="url(#a-clip-1)"><rect x="0" y="0" width="20" height="20"' in svg

    def test_a_hatch_is_a_path_of_strokes_after_its_shape(self):
        d = Drawing(styles={"h": Style(fill="#fff", stroke="#000", hatch=Hatch("ANSI31"))})
        svg = to_svg(d.add(Rect(0, 0, 10, 10, style="h")))
        assert svg.index("<rect") < svg.index('data-hatch="ANSI31"')
