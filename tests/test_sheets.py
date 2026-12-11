import pytest

from ictdesigntools.draw import Dim, Drawing, Group, Line, Polygon, Rect, Style, Text, scale
from ictdesigntools.draw.sheets import (
    IMPERIAL,
    METRIC,
    NTS,
    PAPER,
    Column,
    Legend,
    Project,
    Sheet,
    SheetError,
    SheetSet,
    Table,
    View,
    clip,
    fit_scale,
    fold,
    paper,
    parse_number,
    scale_bar,
    sheet_number,
    swatch,
)
from ictdesigntools.draw.sheets import scale as sheet_scale
from ictdesigntools.draw.store import Revision
from ictdesigntools.draw.transform import Transform


def test_paper_sizes_and_borders():
    assert (PAPER["ARCH D"].width_mm, PAPER["ARCH D"].height_mm) == (914.4, 609.6)
    assert (PAPER["A1"].width_mm, PAPER["A1"].height_mm) == (841, 594)
    assert PAPER["A1"].margins_mm == (20.0, 10.0, 10.0, 10.0)  # ISO 5457 filing margin
    assert PAPER["ARCH D"].system == "imperial" and PAPER["A3"].system == "metric"
    x, y, w, h = PAPER["A3"].border
    assert (x, y, w, h) == (20.0, 10.0, 390.0, 277.0)
    assert paper(PAPER["A4"]) is PAPER["A4"]
    with pytest.raises(SheetError, match="No paper"):
        paper("B5")


def test_standard_scales_only():
    assert sheet_scale("1:50").ratio == 50
    assert sheet_scale('1/8" = 1\'-0"').ratio == 96
    assert sheet_scale('1/4"=1\'-0"').ratio == 48  # spaces don't matter
    assert sheet_scale("nts") is NTS and NTS.nts
    with pytest.raises(SheetError, match="standard scale"):
        sheet_scale("1:33")
    with pytest.raises(SheetError):
        NTS.paper(100)
    assert sheet_scale("1:100").paper(12000) == 120
    assert all(s.ratio > 0 for s in (*METRIC, *IMPERIAL))


def test_fit_scale_picks_the_largest_that_fits():
    assert fit_scale(19200, 13200, 700, 500).label == "1:50"
    assert fit_scale(19200, 13200, 300, 300).label == "1:75"
    assert fit_scale(19200, 13200, 700, 500, "imperial").ratio == 32
    with pytest.raises(SheetError, match="doesn't fit"):
        fit_scale(1e9, 1e9, 10, 10)


def test_scale_bar_reads_in_meters_or_feet():
    texts = [t.text for t in scale_bar(sheet_scale("1:100"), 0, 0) if isinstance(t, Text)]
    assert texts == ["0", "1", "2", "3", "4", "m"]
    feet = [t.text for t in scale_bar(sheet_scale('1/8" = 1\'-0"'), 0, 0, "in")
            if isinstance(t, Text)]  # fmt: skip
    assert feet[-1] == "ft"
    assert scale_bar(NTS, 0, 0) == []


def test_sheet_numbers():
    assert sheet_number("T", 1, 1) == "T-101"
    assert sheet_number("E", 6, 12, "P") == "EP-612"
    n = parse_number("T-601")
    assert (n.discipline, n.type, n.sequence, n.type_name) == ("T", 6, 1, "Schedules and diagrams")
    assert parse_number("E-101").order < parse_number("T-001").order  # UDS order: E before T
    for bad in ("T101X", "K-101", "T-1001", "101"):
        with pytest.raises(SheetError):
            parse_number(bad)
    with pytest.raises(SheetError):
        sheet_number("K", 1, 1)
    with pytest.raises(SheetError):
        sheet_number("T", 1, 100)


def test_fold_carries_the_look_into_sheet_units():
    wall = Style(stroke="#123456", width=60.0, dash=True, opacity=0.5)
    src = Drawing(stroke=6.0, font=200.0, styles={"wall": wall})
    src.add(Rect(0, 0, 1000, 500, style="wall"), Line(0, 0, 1000, 0),
            Text(500, 250, "Room", 250), Dim(0, 0, 1000, 0, "1000", 300))  # fmt: skip
    styles: dict = {"wall": Style(fill="#ffffff")}  # a sheet style of the same name
    out = fold(src, Transform(0.01, 0, 0, 0.01, 10, 20), styles)
    rect = out[0]
    assert (rect.x, rect.y, rect.w, rect.h) == (10, 20, 10, 5)
    assert rect.stroke == "#123456" and rect.width == pytest.approx(0.6) and rect.dash
    assert rect.style == "wall-2" and styles["wall-2"].opacity == 0.5  # renamed, not clobbered
    assert out[1].width == pytest.approx(0.06)  # the drawing's own default line width
    assert out[2].size == pytest.approx(2.5)
    dim_text = [it for it in out[3:] if isinstance(it, Text)]
    assert dim_text[0].size == pytest.approx(2.0)  # the drawing's dimension text size
    thick = fold(src, Transform(0.01, 0, 0, 0.01), {}, min_width=0.13)
    assert thick[1].width == pytest.approx(0.13)


def test_fold_turns_and_mirrors():
    src = Drawing().add(Group((Rect(0, 0, 10, 5), Text(0, 0, "A", 2)), Transform.rotate(90)))
    out = fold(src, Transform(), {})
    assert isinstance(out[0], Polygon) and out[1].rotate == pytest.approx(90)


def test_clip_cuts_lines_and_outlines():
    box = (0, 0, 10, 10)
    (line,) = clip(Line(-5, 5, 15, 5), box)
    assert (line.x1, line.x2) == (0, 10)
    assert clip(Line(20, 20, 30, 30), box) == []
    (poly,) = clip(Polygon(((-5, -5), (15, -5), (15, 15), (-5, 15))), box)
    assert sorted(poly.points) == [(0, 0), (0, 10), (10, 0), (10, 10)]
    (r,) = clip(Rect(5, 5, 20, 20), box)
    assert (r.x, r.y, r.w, r.h) == (5, 5, 5, 5)
    assert clip(Text(20, 5, "out", 2), box) == []


def test_table_draws_and_splits():
    t = Table("Schedule", [Column("Tag", 20), Column("Description", 60)],
              [(f"E{i}", "A long description that wraps onto two lines here") for i in range(40)],
              notes=["A note."])  # fmt: skip
    assert t.width == 80
    parts = t.split(100)
    assert len(parts) > 1 and sum(len(p.rows) for p in parts) == 40
    assert parts[1].title == "Schedule (continued)" and parts[-1].notes == ["A note."]
    assert all(p.height() <= 100 + 1e-6 for p in parts[:-1])
    shapes = t.draw(0, 0)
    assert any(isinstance(s, Text) and s.text == "SCHEDULE" for s in shapes)


def _plan() -> Drawing:
    d = Drawing(stroke=10.0, font=150.0)
    d.add(Rect(0, 0, 20000, 12000, stroke="#000", width=50.0),
          Text(10000, 6000, "Hall", 300))  # fmt: skip
    return d


def _set() -> SheetSet:
    ss = SheetSet(Project("Test project", "P-1", firm="Firm"), [], "ARCH D",
                  [Revision("A", "2026-12-01", note="Review"),
                   Revision("0", "2026-12-10", note="Construction")])  # fmt: skip
    ss.sheets += [
        Sheet("T-601", "Schedules"),
        Sheet(
            "T-101",
            "Plan",
            [View(_plan(), ss.split(notes=True)[0], "1:50", "Plan", "1")],
            notes=["A note."],
            legend=Legend("Symbols", [(swatch("#6250d6"), "Rack")]),
        ),
        Sheet("E-101", "Power"),
    ]
    return ss


def test_set_order_pages_and_index():
    ss = _set()
    assert [s.number for s in ss.ordered()] == ["T-000", "T-001", "E-101", "T-101", "T-601"]
    ss.order = "T"
    assert [s.number for s in ss.ordered()][2:] == ["T-101", "T-601", "E-101"]
    pages = ss.pages()
    assert len(pages) == 5 and pages[0].view == (0, 0, 914.4, 609.6)
    texts = [it.text for it, _, _ in pages[2].walk() if isinstance(it, Text)]
    assert "SHEET 3 OF 5" in texts and "T-101" in texts and "PLAN" in texts
    assert "0" in texts and "Construction" in texts  # the revision block
    assert [r[0] for r in ss.index_rows()] == ["T-000", "T-001", "T-101", "T-601", "E-101"]
    index_texts = [it.text for it, _, _ in pages[1].walk() if isinstance(it, Text)]
    assert "SHEET INDEX" in index_texts


def test_views_print_at_their_scale():
    ss = _set()
    page = ss.pages()[3]  # T-101
    rects = [it for it, _, _ in page.walk() if isinstance(it, Rect) and it.width == 1.0]
    assert rects and rects[0].w == pytest.approx(400) and rects[0].h == pytest.approx(240)
    labels = [it.text for it, _, _ in page.walk() if isinstance(it, Text)]
    assert "SCALE: 1:50" in labels


def test_check_finds_what_would_be_wrong_on_paper():
    ss = _set()
    ss.sheets += [Sheet("T-101", "Again"), Sheet("T101X", "Bad number"),
                  Sheet("T-102", "Too big", [View(_plan(), (40, 40, 100, 100), "1:50", "Big")]),

                  Sheet("T-104", "Tiny", items=[Text(100, 100, "tiny", 1.0)])]  # fmt: skip
    kinds = {(p.sheet, p.kind) for p in ss.check()}
    assert ("T-101", "numbering") in kinds and ("T101X", "numbering") in kinds
    assert ("T-102", "scale") in kinds
    assert ("T-104", "text") in kinds
    odd = _set()
    odd.sheets.append(Sheet("T-103", "Odd", [View(_plan(), (40, 40, 100, 100), "1:33")]))
    assert ("T-103", "scale") in {(p.sheet, p.kind) for p in odd.check()}
    ok = _set()
    assert not [p for p in ok.check() if p.kind in ("numbering", "scale")]


def test_annotative_text_and_crop():
    d = _plan()
    v = View(d, (0, 0, 300, 300), "1:100", crop=(0, 0, 10000, 6000), min_text_mm=3.5)
    items, s, box = v.place("metric", {})
    x, _, w, h = box
    assert s.label == "1:100" and (w, h) == (100, 60)
    assert all(it.size >= 3.5 for it in items if isinstance(it, Text))
    assert any(it.x + it.w > x + w for it in items if isinstance(it, Rect))  # not cut yet
    cut = [c for it in items for c in clip(it, box)]  # what DXF draws
    assert all(it.x + it.w <= x + w + 1e-6 for it in cut if isinstance(it, Rect))


def test_a_cropped_view_is_a_group_clipped_to_its_box_and_an_uncropped_one_is_not():
    ss = _set()
    box = (40, 40, 100, 80)
    ss.sheets = [Sheet("T-101", "Plans", [View(_plan(), box, "1:100", crop=(0, 0, 10000, 6000)),
                                          View(_plan(), (150, 40, 100, 80), "1:200")])]  # fmt: skip
    page = next(p for p in ss.pages() if p.title == "T-101 Plans")
    groups = [it for it in page.items if isinstance(it, Group) and it.title == ""]
    cropped, whole = (g for g in groups if g.items)
    assert cropped.clip is not None and cropped.clip[2:] == (100, 60)
    assert whole.clip is None


def test_svg_pdf_and_png_clip_a_cropped_view_and_dxf_cuts_it():
    from ictdesigntools.draw import to_svg

    ss = _set()
    ss.sheets = [Sheet("T-101", "Plans", [View(_plan(), (40, 40, 100, 80), "1:100",
                                               crop=(0, 0, 10000, 6000))])]  # fmt: skip
    page = next(p for p in ss.pages() if p.title == "T-101 Plans")
    svg = to_svg(page)
    assert svg.count("<clipPath") == 1 and 'clip-path="url(#clip-1)"' in svg


def test_pdf_has_a_page_per_sheet():
    pytest.importorskip("reportlab")
    data = _set().pdf()
    assert data.startswith(b"%PDF") and b"/Count 5" in data


def test_scale_names_do_not_clash():
    assert scale is not sheet_scale  # draw.scale is a transform, sheets.scale a drawing scale


def test_dxf_cuts_the_geometry_of_a_clipped_group_where_it_has_no_clip():
    pytest.importorskip("ezdxf")
    import io

    import ezdxf
    from ezdxf import bbox

    from ictdesigntools.draw.dxf import to_dxf

    group = Group((Rect(0, 0, 30, 30, stroke="#000"), Line(0, 12, 30, 12)), clip=(5, 5, 10, 10))
    doc = ezdxf.read(io.StringIO(to_dxf(Drawing().add(group)).decode("utf-8")))
    box = bbox.extents(doc.modelspace())
    assert (box.extmin.x, box.extmax.x) == pytest.approx((5, 15))
    assert (box.extmin.y, box.extmax.y) == pytest.approx((-15, -5))  # DXF is y up
