"""PNG output through Pillow, an optional dependency: ``pip install ictdesigntools[png]``.

``to_image`` gives a Pillow ``Image`` of a drawing at a resolution in dots per inch,
``png_file`` the bytes of a PNG file, and ``png_files`` those of many drawings (a sheet
set's pages), drawn side by side in worker processes. Shapes are drawn at ``supersample``
times the size and scaled down, so lines and text come out smooth. Text is set in the bundled
DejaVu Sans (``draw.text``), as in the SVG and PDF, unless ``font`` names another file.

>>> from ictdesigntools.draw import Drawing, Rect, Text
>>> from ictdesigntools.draw.png import png_file
>>> d = Drawing(title="Panel").add(Rect(0, 0, 48, 10, stroke="#000"), Text(24, 5, "Panel", 4))
>>> png_file(d.fit(2), dpi=96)[:8]
b'\\x89PNG\\r\\n\\x1a\\n'
"""

import itertools
import math

from .drawing import (
    MUTED,
    SEP,
    SOIL,
    Drawing,
    arc_points,
    arrowheads,
    dash_pattern,
    dim_geometry,
    earth_strokes,
    hatch_look,
    hatch_outline,
    hatch_segments,
    hex6,
    rect_points,
)
from .shapes import Arc, Circle, Dim, Earth, Line, Polygon, Polyline, Rect, Ring, Style, Text
from .text import FONT_FILE, LINE_SPACING, baselines
from .transform import Transform

MAX_PIXELS = 40_000_000  # of the supersampled canvas, about 160 MB as RGBA


def _pillow():
    try:
        import PIL  # noqa: F401
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("PNG output needs Pillow: pip install ictdesigntools[png]") from e


def to_image(drawing: Drawing, dpi: float = 200.0, theme: dict[str, Style] | None = None,
             background: str | None = "#ffffff", supersample: int = 2, font: str | None = None,
             width_px: int | None = None):  # fmt: skip
    """The drawing as a Pillow ``Image`` (RGBA), at its real size and ``dpi``, or scaled to
    ``width_px`` pixels across (for a floor plan drawn at full size).

    Parameters
    ----------
    drawing
        The drawing; its ``view`` is the area drawn.
    dpi
        Pixels per inch of the drawing's units at full size.
    theme
        Named styles that override the drawing's, as for ``to_svg``.
    background
        The page color, or None for a transparent page.
    supersample
        How many times larger to draw before scaling down; 1 draws directly, 2 or 3 smooths.
    width_px
        The image's width in pixels, its height in proportion; ``dpi`` is then only recorded
        in the file.
    font
        A TrueType or OpenType font file for text, by default the bundled DejaVu Sans
        (``draw.text.FONT_FILE``), whose widths labels are fitted to.

    Raises
    ------
    ValueError
        ``dpi`` or ``supersample`` is not positive, or the image would be over 40 million
        pixels (lower ``dpi`` or give ``width_px``).

    Notes
    -----
    A drawing whose supersampled canvas would pass that limit, such as a tall floor plan, is
    drawn in horizontal bands, each with a margin so the downsampling leaves no seams: the
    image is the same, and memory stays near the limit, about 160 MB.
    """
    _pillow()
    from PIL import Image, ImageDraw, ImageFont

    if not dpi > 0 or supersample < 1 or (width_px is not None and width_px < 1):
        raise ValueError("dpi must be more than 0, supersample 1 or more, and width_px 1 or more.")
    vx, vy, vw, vh = drawing.view
    per_inch = 25.4 if drawing.units == "mm" else 1.0
    k = (width_px / vw if width_px else dpi / per_inch) * supersample  # pixels per unit
    w, h = max(1, round(vw * k)), max(1, round(vh * k))
    out_w, out_h = max(1, round(w / supersample)), max(1, round(h / supersample))
    w, h = out_w * supersample, out_h * supersample  # a whole number of pixels to each one
    if out_w * out_h > MAX_PIXELS:
        raise ValueError(f"The image would be {out_w} × {out_h} pixels; lower dpi ({dpi:g}) "
                         "or give width_px.")  # fmt: skip
    paper = _rgba(background) if background else (0, 0, 0, 0)
    fonts: dict[float, object] = {}
    turned: dict[tuple, tuple] = {}  # rotated labels, drawn once each
    face = font or FONT_FILE

    def get_font(px: float):
        size = max(1.0, round(px * 4) / 4)  # to a quarter pixel, so widths stay true
        if size not in fonts:
            # Basic layout, which doesn't kern, sets text to the widths draw.text gives.
            fonts[size] = ImageFont.truetype(face, size, layout_engine=ImageFont.Layout.BASIC)
        return fonts[size]

    def paint(top: int, rows: int):
        """Rows ``top`` to ``top + rows`` of the supersampled image, drawn."""
        h = rows  # the clipping of see-through fills keeps to this band
        img = Image.new("RGBA", (w, rows), paper)
        canvas = ImageDraw.Draw(img, "RGBA")
        page = Transform(k, 0, 0, k, -vx * k, -vy * k - top)

        sw = drawing.stroke

        def px(t: Transform, pts) -> list[tuple[float, float]]:
            return [t.apply(x, y) for x, y in pts]

        def line_px(t: Transform, width: float) -> int:
            return max(1, round(width * t.scale_factor))

        def stroke_path(pts, color, width_px: int, pattern: tuple, closed: bool, unit: float):
            """``pattern``: dash and gap lengths in drawing units, ``unit`` pixels each."""
            if not color or len(pts) < 2:
                return
            if closed:
                pts = [*pts, pts[0]]
            rgba = _rgba(color)
            runs = _pattern(pts, [v * unit for v in pattern]) if pattern else [pts]
            for run in runs:
                if len(run) > 1:
                    canvas.line(run, fill=rgba, width=width_px, joint="curve")

        def fill_poly(pts, s: Style):
            if not s.fill or len(pts) < 3:
                return
            rgba = _rgba(s.fill, s.opacity)
            if rgba[3] == 255:
                canvas.polygon(pts, fill=rgba)
                return
            # Pillow replaces an RGBA image's pixels rather than blending, so a see-through fill is
            # drawn on a layer the size of its bounds and composited.
            x0, y0 = (
                max(0, math.floor(min(p[0] for p in pts))),
                max(0, math.floor(min(p[1] for p in pts))),
            )
            x1 = min(w, math.ceil(max(p[0] for p in pts)) + 1)
            y1 = min(h, math.ceil(max(p[1] for p in pts)) + 1)
            if x1 <= x0 or y1 <= y0:
                return
            layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            ImageDraw.Draw(layer).polygon([(x - x0, y - y0) for x, y in pts], fill=rgba)
            img.alpha_composite(layer, (x0, y0))

        def styled(pts, t: Transform, s: Style, closed: bool):
            if closed:
                fill_poly(pts, s)
            width = s.width if s.width is not None else sw
            pattern = dash_pattern(s, width, sw)
            stroke_path(pts, s.stroke, line_px(t, width), pattern, closed, t.scale_factor)

        def hatch(it, s: Style, t: Transform):
            if s.hatch is None:
                return
            color, width = hatch_look(drawing, s)
            for a, b, c, e in hatch_segments(hatch_outline(it), s.hatch, drawing.units, sw * 0.5):
                stroke_path(px(t, [(a, b), (c, e)]), color, line_px(t, width), (), False, 1)

        def text(t: Transform, x, y, value, size, color, anchor, rotate, valign="middle",
                 line_spacing=LINE_SPACING):  # fmt: skip
            if not value.strip():
                return
            turn = Transform.rotate(rotate)
            dx, dy = t.vector(*turn.vector(1.0, 0.0))
            angle = math.degrees(math.atan2(-dy, dx))
            f = get_font(size * t.scale_factor)
            a = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
            fill = _rgba(color or "#000000")
            for row, below in baselines(value, size, valign, line_spacing):
                ox, oy = t.apply(
                    *(p + q for p, q in zip((x, y), turn.vector(0.0, below), strict=True))
                )
                if abs(angle) < 0.01:
                    canvas.text((ox, oy), row, font=f, fill=fill, anchor=a)
                    continue
                key = (id(f), row, a, round(angle, 2))
                if key not in turned:
                    turned[key] = _turned(f, row, a, angle)
                mask, (px_, py_) = turned[key]
                solid = Image.new("RGBA", mask.size, fill[:3] + (0,))
                solid.putalpha(mask if fill[3] == 255 else mask.point(lambda v: v * fill[3] // 255))
                img.alpha_composite(solid, (round(ox - px_), round(oy - py_)))

        hidden: dict[str, bool] = {}

        def shown(layer: str) -> bool:
            """Whether a layer and every layer above it is visible, as SVG and PDF show them."""
            if layer not in hidden:
                parts = layer.split(SEP)
                hidden[layer] = any(not drawing.layer(SEP.join(parts[:i])).visible
                                    for i in range(1, len(parts) + 1))  # fmt: skip
            return not hidden[layer]

        for it, t0, layer in drawing.walk():
            if not shown(layer):
                continue
            t = page @ t0
            if isinstance(it, Earth):
                for a, b, c, e in earth_strokes(it):
                    stroke_path(px(t, [(a, b), (c, e)]), SOIL, line_px(t, sw * 0.5), (), False, 1)
            elif isinstance(it, Rect):
                s = drawing.style(it, theme)
                styled(px(t, rect_points(it)), t, s, True)
                hatch(it, s, t)
            elif isinstance(it, Circle):
                s = drawing.style(it, theme)
                styled(px(t, _circle(it.cx, it.cy, it.r)), t, s, True)
                hatch(it, s, t)
            elif isinstance(it, Ring):
                mid, width = (it.r_outer + it.r_inner) / 2, it.r_outer - it.r_inner
                fill_poly(px(t, _circle(it.cx, it.cy, it.r_inner)), Style(fill=it.bore))
                stroke_path(px(t, _circle(it.cx, it.cy, mid)), it.color, line_px(t, width), (),
                            True, 1)  # fmt: skip
                if it.edge:
                    for r in (it.r_outer, it.r_inner):
                        stroke_path(px(t, _circle(it.cx, it.cy, r)), it.edge, line_px(t, sw * 0.6),
                                    (), True, 1)  # fmt: skip
            elif isinstance(it, Polygon):
                s = drawing.style(it, theme)
                styled(px(t, it.points), t, s, True)
                hatch(it, s, t)
            elif isinstance(it, Polyline):
                styled(px(t, it.points), t, drawing.style(it, theme), False)
            elif isinstance(it, Arc):
                styled(px(t, arc_points(it)), t, drawing.style(it, theme), False)
            elif isinstance(it, Line):
                s = drawing.style(it, theme)
                styled(px(t, [(it.x1, it.y1), (it.x2, it.y2)]), t, s, False)
                width = s.width if s.width is not None else sw
                for head in arrowheads(it, max(width * 6, drawing.font * 0.6)):
                    canvas.polygon(px(t, head), fill=_rgba(s.stroke or "#000000"))
            elif isinstance(it, Text):
                s = drawing.style(it, theme)
                text(t, it.x, it.y, it.text, it.size, s.color, it.anchor, it.rotate, it.valign,
                     it.line_spacing)  # fmt: skip
            elif isinstance(it, Dim):
                line, ext, ticks, (tx, ty, rot) = dim_geometry(it, drawing.font)
                for a, b, c, e in (line, *ext, *ticks):
                    stroke_path(px(t, [(a, b), (c, e)]), MUTED, line_px(t, sw), (), False, 1)
                text(t, tx, ty, it.text, drawing.font, MUTED, "middle", rot)
            else:
                raise TypeError(f"Cannot draw {type(it).__name__}.")
        return img

    if w * h <= MAX_PIXELS:  # at once
        img = _shrink(paint(0, h), supersample, paper[3] == 255)
    else:  # in bands, each drawn with a margin so the downsampling has no seams at their edges
        margin = 1  # a row of the image either side, so strokes cut at a band's edge are whole
        rows = MAX_PIXELS // (w * supersample) - 2 * margin
        if rows < 1:
            raise ValueError(f"The image is too wide to draw at {supersample} times its size; "
                             "lower supersample.")  # fmt: skip
        img = Image.new("RGBA", (out_w, out_h), paper)
        for top in range(0, out_h, rows):
            band = paint((top - margin) * supersample, (rows + 2 * margin) * supersample)
            band = _shrink(band, supersample, paper[3] == 255)
            img.paste(band.crop((0, margin, out_w, margin + min(rows, out_h - top))), (0, top))
    img.info["dpi"] = (dpi, dpi)
    return img


def png_file(drawing: Drawing, dpi: float = 200.0, theme: dict[str, Style] | None = None,
             background: str | None = "#ffffff", supersample: int = 2, font: str | None = None,
             width_px: int | None = None, *, compress_level: int = 6, optimize: bool = False,
             palette: bool = False) -> bytes:  # fmt: skip
    """The drawing as the bytes of a PNG file. The first parameters are those of
    ``to_image``; the rest say how the file is compressed.

    Parameters
    ----------
    compress_level
        zlib's level, 0 (none, fastest) to 9 (smallest, slowest). The default, 6, writes a
        23-sheet set about 2.5 times faster than ``optimize`` for files 1% larger.
    optimize
        Search harder for the smallest file: about as small as level 9, and slow.
    palette
        Reduce the image to 256 colors first. A line drawing on an opaque page looks the same
        in about a third of the bytes (its page color is kept exactly); translucent fills and
        gradients may band, and a transparent page (``background=None``) is approximated more
        coarsely, so look before using it for those.

    Raises
    ------
    ValueError
        ``compress_level`` is not 0 to 9, or as ``to_image``.
    """
    import io

    if not 0 <= compress_level <= 9:
        raise ValueError(f"compress_level must be 0 to 9, not {compress_level}.")
    img = to_image(drawing, dpi, theme, background, supersample, font, width_px)
    if palette:
        from PIL import Image

        if img.getextrema()[3][0] == 255:  # an opaque page: median cut keeps it exact
            img = img.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT,
                                              dither=Image.Dither.NONE)  # fmt: skip
        else:  # the only method Pillow has for transparency
            img = img.quantize(256, method=Image.Quantize.FASTOCTREE)
    buffer = io.BytesIO()
    img.save(buffer, "PNG", dpi=(dpi, dpi), compress_level=compress_level, optimize=optimize)
    return buffer.getvalue()


def png_files(drawings: list[Drawing], workers: int | None = None, **options) -> list[bytes]:
    """PNG files of many drawings, such as a sheet set's pages, in their order.

    Drawing a page is independent of the others and takes the processor, so they are drawn
    in ``workers`` processes at once (the number of processors by default); ``workers=1``
    draws them one after another in this process. ``options`` are ``png_file``'s.

    Run from a script, the calling code must sit under ``if __name__ == "__main__":``, as for
    any use of worker processes, so the workers can import the script without running it.

    >>> from ictdesigntools.draw import Drawing, Rect
    >>> pages = [Drawing().add(Rect(0, 0, 10, 10, fill="#000")).fit(1) for _ in range(2)]
    >>> [f[:4] for f in png_files(pages, workers=1, dpi=72)]
    [b'\\x89PNG', b'\\x89PNG']
    """
    _pillow()
    import os

    drawings = list(drawings)
    count = min(len(drawings), workers or os.process_cpu_count() or 1)
    if count <= 1:
        return [png_file(d, **options) for d in drawings]
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial

    with ProcessPoolExecutor(count) as pool:
        return list(pool.map(partial(_png_file, options), drawings))


def _png_file(options: dict, drawing: Drawing) -> bytes:
    """``png_file`` with its options first, for a worker process."""
    return png_file(drawing, **options)


def _turned(font, row: str, anchor: str, angle: float):
    """A label's coverage turned ``angle`` degrees counter-clockwise (an ``L`` image), and
    where its anchor point is in it. Only the label's own box is drawn and turned; a quarter
    turn is exact."""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = font.getbbox(row, anchor=anchor)
    label = Image.new("L", (max(1, x1 - x0), max(1, y1 - y0)), 0)
    ImageDraw.Draw(label).text((-x0, -y0), row, font=font, fill=255, anchor=anchor)
    ax, ay = -x0, -y0  # the anchor point, in the label's own pixels
    quarter = round(angle / 90)
    if abs(angle - 90 * quarter) < 0.01:
        w, h = label.size
        for _ in range(quarter % 4):  # each a quarter turn counter-clockwise
            label = label.transpose(Image.Transpose.ROTATE_90)
            ax, ay, w, h = ay, w - ax, h, w
        return label, (ax, ay)
    w, h = label.size
    turned = label.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    dx, dy = ax - w / 2, ay - h / 2  # y down: counter-clockwise on the page
    return turned, (turned.width / 2 + c * dx + s * dy, turned.height / 2 - s * dx + c * dy)


def _shrink(img, factor: int, opaque: bool):
    """``img`` made ``factor`` times smaller, each pixel the average of the ``factor`` ×
    ``factor`` it covers: as smooth as a Lanczos filter for a drawing at 2 or 3 times, and
    several times faster. On a see-through page they are weighted by their alpha, so the edges
    of what is drawn keep their color."""
    if factor == 1:
        return img
    if opaque:
        return img.convert("RGB").reduce(factor).convert("RGBA")
    return img.convert("RGBa").reduce(factor).convert("RGBA")


def _rgba(color: str, opacity: float | None = None) -> tuple[int, int, int, int]:
    c = hex6(color)[1:]
    alpha = 255 if opacity is None else round(255 * max(0.0, min(1.0, opacity)))
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha


def _circle(cx: float, cy: float, r: float, steps: int = 72) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(2 * math.pi * i / steps), cy + r * math.sin(2 * math.pi * i / steps))
            for i in range(steps)]  # fmt: skip


def _dashes(pts, on: float, off: float) -> list[list[tuple[float, float]]]:
    """A polyline cut into dashes ``on`` long with gaps ``off`` long, in pixels."""
    return _pattern(pts, [on, off])


def _pattern(pts, lengths) -> list[list[tuple[float, float]]]:
    """A polyline cut into runs by ``lengths`` in pixels, repeated: a dash, a gap, a dash, ….
    A repeat under half a pixel can't be drawn, and the line is drawn whole."""
    if len(lengths) % 2:
        lengths = [*lengths, *lengths]  # an odd count alternates on the repeat, as in SVG
    if sum(lengths) < 0.5:
        return [list(pts)]
    steps = itertools.cycle(lengths)
    runs: list[list[tuple[float, float]]] = []
    drawing, left = True, next(steps)
    current = [pts[0]]
    for (x0, y0), (x1, y1) in itertools.pairwise(pts):
        seg = math.hypot(x1 - x0, y1 - y0)
        pos = 0.0
        while seg - pos > left:
            pos += left
            p = (x0 + (x1 - x0) * pos / seg, y0 + (y1 - y0) * pos / seg)
            if drawing:
                current.append(p)
                runs.append(current)
            else:
                current = [p]
            drawing = not drawing
            left = next(steps)
        left -= seg - pos
        if drawing:
            current.append((x1, y1))
    if drawing and len(current) > 1:
        runs.append(current)
    return runs
