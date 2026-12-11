"""PNG output through Pillow: every shape, colors, opacity, dashes, text and sizing."""

import io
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
    Line,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
    rotate,
    translate,
)

pytest.importorskip("PIL")

from ictdesigntools.draw.png import _dashes, png_file, png_files, to_image

WHITE = (255, 255, 255, 255)


def square(fill="#ff0000", **style) -> Drawing:
    d = Drawing(view=(0, 0, 10, 10), styles={"s": Style(fill=fill, **style)})
    return d.add(Rect(2, 2, 6, 6, style="s"))


def test_size_follows_dpi_and_units():
    img = to_image(square(), dpi=25.4)  # one pixel a millimeter
    assert img.size == (10, 10) and img.mode == "RGBA"
    assert img.getpixel((5, 5)) == (255, 0, 0, 255) and img.getpixel((0, 0)) == WHITE
    inches = Drawing(view=(0, 0, 2, 1), units="in")
    assert to_image(inches, dpi=50).size == (100, 50)
    assert to_image(square(), width_px=400).size == (400, 400)


def test_png_bytes_carry_the_dpi():
    from PIL import Image

    data = png_file(square(), dpi=96)
    img = Image.open(io.BytesIO(data))
    assert data.startswith(b"\x89PNG") and round(img.info["dpi"][0]) == 96


def test_opacity_blends_with_what_is_under_it():
    px = to_image(square(opacity=0.5), dpi=25.4, supersample=1).getpixel((5, 5))
    assert px[3] == 255 and px[0] == 255 and 120 < px[1] < 135  # half red over white
    clear = to_image(square(opacity=0.5), dpi=25.4, supersample=1, background=None)
    assert clear.getpixel((0, 0))[3] == 0 and 120 < clear.getpixel((5, 5))[3] < 135


def test_every_shape_draws():
    comp = Component("dot", (Circle(0, 0, 1, fill="#00f"),))
    d = Drawing(view=(0, 0, 60, 40), styles={"thin": Style(stroke="#333", width=0.2, dash=True)})
    d.add(
        Rect(1, 1, 10, 6, fill="#eee", stroke="#000", rx=1),
        Circle(20, 5, 3, fill="#0a0"),
        Ring(30, 5, 3, 2, stroke="#fc0", edge="#000"),
        Polygon(((40, 2), (46, 2), (43, 8)), fill="#a0a"),
        Polyline(((1, 12), (10, 16), (20, 12)), style="thin"),
        Arc(30, 15, 4, 0, 180, stroke="#00a"),
        Line(40, 12, 55, 12, arrow="both"),
        Text(5, 25, "Rotated", 3, rotate=90),
        Text(20, 25, "Plain – text", 3, anchor="start"),
        Dim(1, 35, 20, 35, "19", offset=2),
        Earth(40, 20, 15, 10, tile=5),
        Group((Rect(0, 0, 2, 2, fill="#f00"),), translate(50, 35) @ rotate(30)),
        Use(comp, translate(57, 37)),
    )
    img = to_image(d, dpi=100)
    assert img.getpixel(to_px(img, d, 20, 5))[:3] == (0, 170, 0)
    assert img.getpixel(to_px(img, d, 43, 4))[:3] == (170, 0, 170)
    colors = img.convert("RGB").getcolors(maxcolors=1_000_000)
    assert len(colors) > 50  # smoothed edges, text and every shape's colors


def to_px(img, d, x, y):
    vx, vy, vw, vh = d.view
    return round((x - vx) / vw * img.size[0]), round((y - vy) / vh * img.size[1])


def test_dashes_split_a_line():
    runs = _dashes([(0.0, 0.0), (100.0, 0.0)], 6.0, 4.0)
    assert len(runs) == 10 and runs[0] == [(0.0, 0.0), (6.0, 0.0)]
    assert runs[1][0] == (10.0, 0.0)
    corner = _dashes([(0.0, 0.0), (5.0, 0.0), (5.0, 5.0)], 8.0, 2.0)
    assert corner[0] == [(0.0, 0.0), (5.0, 0.0), (5.0, 3.0)]


def test_a_theme_restyles():
    img = to_image(square(), dpi=25.4, theme={"s": Style(fill="#0000ff")})
    assert img.getpixel((5, 5)) == (0, 0, 255, 255)


def test_bad_sizes_are_refused():
    with pytest.raises(ValueError, match="dpi"):
        to_image(square(), dpi=0)
    with pytest.raises(ValueError, match="width_px"):
        to_image(square(), width_px=0)
    big = Drawing(view=(0, 0, 50_000, 50_000))
    with pytest.raises(ValueError, match="give width_px"):
        to_image(big, dpi=200)
    assert to_image(big, width_px=500).size == (500, 500)


def test_an_unknown_shape_is_refused():
    d = Drawing().add(object())
    with pytest.raises(TypeError, match="Cannot draw"):
        to_image(d, dpi=10)


def test_an_otdr_trace_draws_as_png():
    from ictdesigntools.optical.otdr.draw import Limits, trace_drawing
    from tests.test_optical_otdr_draw import synthetic

    d = trace_drawing(synthetic(), limits=Limits(reflective_loss_db=0.5))
    img = to_image(d, dpi=150)
    assert img.size[0] > 1000
    assert any(c[1][:3] == (0x1F, 0x6F, 0xEB) for c in img.getcolors(maxcolors=1_000_000))


def test_hidden_layers_are_left_out():
    from ictdesigntools.draw import Layer

    d = Drawing(view=(0, 0, 10, 10), layers={"a": Layer(visible=False)})
    d.add(Rect(0, 0, 10, 10, fill="#ff0000", layer="a/b"),
          Rect(0, 0, 5, 5, fill="#0000ff", layer="c"))  # fmt: skip
    img = to_image(d, dpi=25.4)
    assert img.getpixel((8, 8)) == (255, 255, 255, 255)  # its parent is hidden
    assert img.getpixel((2, 2)) == (0, 0, 255, 255)


def tall() -> Drawing:
    d = Drawing(styles={"s": Style(fill="#1f5fd1", opacity=0.5)})
    for i in range(12):
        d.add(Rect(2, 2 + i * 20, 16, 12, fill="#e8710a", stroke="#000"),
              Rect(8, 8 + i * 20, 16, 12, style="s"),
              Text(10, 8 + i * 20, f"R{i}", 4, rotate=30),
              Line(0, 10 * i, 26, 10 * i + 5, dash=True))  # fmt: skip
    return d.fit(2)


def test_a_drawing_too_big_to_draw_at_once_is_drawn_in_bands(monkeypatch):
    from PIL import ImageChops

    from ictdesigntools.draw import png

    whole = to_image(tall(), width_px=120)
    monkeypatch.setattr(png, "MAX_PIXELS", 120 * 1000)  # the canvas, 240 × 1952, takes 5 bands
    banded = to_image(tall(), width_px=120)
    assert banded.size == whole.size
    worst = max(hi for _, hi in ImageChops.difference(whole, banded).getextrema())
    assert worst <= 8  # no seams: the same picture, to rounding in the downsampling


def test_only_the_finished_image_is_limited(monkeypatch):
    from ictdesigntools.draw import png

    monkeypatch.setattr(png, "MAX_PIXELS", 120 * 1000)
    assert to_image(tall(), width_px=120, supersample=3).width == 120  # drawn in bands
    with pytest.raises(ValueError, match="lower dpi"):
        to_image(tall(), width_px=1200)


def test_compression_settings_change_the_bytes_not_the_picture():
    from PIL import Image

    d = square()
    fast, small = png_file(d, dpi=96, compress_level=1), png_file(d, dpi=96, optimize=True)
    a, b = Image.open(io.BytesIO(fast)), Image.open(io.BytesIO(small))
    assert a.tobytes() == b.tobytes()
    with pytest.raises(ValueError, match="compress_level"):
        png_file(d, compress_level=10)


def test_a_palette_png_keeps_the_colors_of_a_line_drawing():
    from PIL import Image

    img = Image.open(io.BytesIO(png_file(square(), dpi=96, palette=True)))
    assert img.mode == "P"
    rgba = img.convert("RGBA")
    assert rgba.getpixel((1, 1)) == WHITE
    assert rgba.getpixel((19, 19))[:3] == (255, 0, 0)


def test_png_files_draw_every_page_in_order_in_workers_or_not():
    pages = [square(c) for c in ("#ff0000", "#00ff00", "#0000ff")]
    serial = png_files(pages, workers=1, dpi=96)
    assert serial == [png_file(p, dpi=96) for p in pages]
    assert png_files(pages, workers=2, dpi=96) == serial
    assert png_files([], dpi=96) == []


def test_a_see_through_page_keeps_the_color_of_soft_edges():
    d = Drawing().add(Circle(10, 10, 6, fill="#ff0000")).fit(2)
    img = to_image(d, dpi=96, background=None)
    raw = img.tobytes()
    edge = [tuple(raw[i : i + 4]) for i in range(0, len(raw), 4) if 0 < raw[i + 3] < 255]
    assert edge and all(r > 200 and g < 30 and b < 30 for r, g, b, _ in edge)


def test_turned_labels_land_on_their_anchor_even_at_the_edge():
    d = Drawing(view=(0, 0, 40, 40))
    d.add(*(Text(x, 20, "Edge label", 4, rotate=a) for x in (0, 20, 40) for a in (90, 30, -45)))
    img = to_image(d, width_px=200)
    assert img.getbbox() is not None
    middle = to_image(
        Drawing(view=(0, 0, 40, 40)).add(Text(20, 20, "XX", 4, rotate=90)), width_px=200
    )
    x0, y0, x1, y1 = middle.convert("L").point(lambda v: 255 - v).getbbox()
    assert abs((x0 + x1) / 2 - 100) <= 2 and abs((y0 + y1) / 2 - 100) <= 2  # centered, turned


def test_the_png_writer_draws_primitives_and_knows_no_kind_of_shape():
    import ictdesigntools.draw.png as module
    from ictdesigntools.draw import shapes

    kinds = {c.__name__ for c in shapes.SHAPES}
    assert not kinds & set(vars(module)), "draw.lower works out each kind of shape"


def test_a_component_placed_many_times_is_drawn_in_every_place():
    port = Component("port", (Rect(0, 0, 4, 4, fill="#000000"),))
    d = Drawing(view=(0, 0, 40, 10)).add(*(Use(port, translate(i * 10, 3)) for i in range(4)))
    img = to_image(d, width_px=40, supersample=1).convert("L")
    assert [img.getpixel((i * 10 + 2, 5)) for i in range(4)] == [0, 0, 0, 0]


def test_a_clip_shows_only_what_is_inside_it_and_draws_the_rest_as_before():
    plain = Drawing(view=(0, 0, 30, 30)).add(Rect(0, 0, 30, 30, fill="#ff0000"))
    clipped = Drawing(view=(0, 0, 30, 30)).add(
        Rect(0, 0, 30, 30, fill="#00ff00"),
        Group((Rect(0, 0, 30, 30, fill="#ff0000"), Text(5, 20, "Label", 6)), clip=(5, 5, 10, 10)),
    )  # fmt: skip
    img = to_image(clipped, width_px=60, supersample=1).convert("RGB")
    assert img.getpixel((20, 20)) == (255, 0, 0)  # inside the clip, drawn over the page
    assert img.getpixel((4, 20)) == (0, 255, 0) and img.getpixel((40, 20)) == (0, 255, 0)
    assert img.getpixel((20, 4)) == (0, 255, 0) and img.getpixel((20, 40)) == (0, 255, 0)
    assert to_image(plain, width_px=60, supersample=1).convert("RGB").getpixel((4, 20)) == (
        255, 0, 0)  # fmt: skip


def test_a_clip_lets_see_through_fills_blend_with_what_is_under_them():
    d = Drawing(view=(0, 0, 20, 20), styles={"glass": Style(fill="#ff0000", opacity=0.5)}).add(
        Rect(0, 0, 20, 20, fill="#0000ff"),
        Group((Rect(0, 0, 20, 20, style="glass"),), clip=(0, 0, 10, 20)),
    )  # fmt: skip
    img = to_image(d, width_px=40, supersample=1).convert("RGB")
    r, _, b = img.getpixel((10, 20))
    assert abs(r - 128) <= 1 and abs(b - 127) <= 1 and img.getpixel((30, 20)) == (0, 0, 255)


def test_a_large_circle_stays_round_and_a_small_one_takes_few_points():
    from ictdesigntools.draw.lower import circle, flatten

    big = flatten(circle(0, 0, 1000), tolerance=0.1)[0][0]
    small = flatten(circle(0, 0, 2), tolerance=0.1)[0][0]
    assert len(big) > 200 and 4 <= len(small) < 72
    assert all(abs(math.hypot(x, y) - 1000) < 1e-6 for x, y in big)
    mid = ((big[0][0] + big[1][0]) / 2, (big[0][1] + big[1][1]) / 2)
    assert 1000 - math.hypot(*mid) <= 0.1 + 1e-9  # a chord strays no more than the tolerance
