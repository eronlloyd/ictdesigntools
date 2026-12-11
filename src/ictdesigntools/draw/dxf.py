"""DXF output through ezdxf, an optional dependency: ``pip install ictdesigntools[dxf]``.

The drawing is written at full size in its units (AutoCAD 2018 format). Layers carry over
with their settings (see ``Layer``): a sublayer ``"cabling/fiber"`` becomes ``"cabling-fiber"``,
as CAD names have no slash and no nesting; its label is the layer's description; hidden layers
are off, unprintable ones don't plot and locked ones are locked. Components become blocks
placed by INSERTs, closed shapes with a ``Hatch`` style are hatched, dimensions are native
DIMENSIONs and soil is a native EARTH hatch, so it stays editable in CAD.
DXF has y up, so the drawing is flipped on the way out. Circles must not be scaled unevenly.
"""

import io
from pathlib import Path

from ..data import rows
from .drawing import (
    SEP,
    Drawing,
    _linetypes,
    arc_points,
    arrowheads,
    check_layer_name,
    earth_pieces,
    hex6,
)
from .shapes import (
    Arc,
    Circle,
    Component,
    Dim,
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
)
from .text import CAP_HEIGHT, FONT_FILE, baselines
from .transform import Transform

FLIP = Transform.scale(1, -1)
_ALIGN = {"start": "LEFT", "middle": "CENTER", "end": "RIGHT"}  # on the baseline
_ATTACH = {"start": 1, "middle": 2, "end": 3}  # MTEXT top left, center and right


def _ezdxf():
    try:
        import ezdxf  # noqa: F401
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("DXF output needs ezdxf: pip install ictdesigntools[dxf]") from e


def _m44(t: Transform):
    from ezdxf.math import Matrix44

    return Matrix44([t.a, t.b, 0, 0, t.c, t.d, 0, 0, 0, 0, 1, 0, t.e, t.f, 0, 1])


def layer_name(name: str) -> str:
    """A layer's name in DXF: sublayers joined with a hyphen (``"cabling-fiber"``)."""
    return check_layer_name(name).replace(SEP, "-")


def block_name(c: Component) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in c.name)


def to_dxf(drawing: Drawing, theme: dict[str, Style] | None = None, *,
           layer_names=None) -> bytes:  # fmt: skip
    """The drawing as DXF text, encoded UTF-8. ``layer_names`` maps a layer to the name it
    takes in CAD (a dict, or a function returning ``None`` to keep the usual name), for a
    project's layer standard."""
    _ezdxf()
    import ezdxf
    from ezdxf import units
    from ezdxf.enums import TextEntityAlignment

    doc = ezdxf.new("R2018", setup=True)
    doc.units = units.MM if drawing.units == "mm" else units.IN
    doc.styles.get("Standard").dxf.font = Path(FONT_FILE).name  # the outputs' face, if installed
    doc.header["$MEASUREMENT"] = 1 if drawing.units == "mm" else 0

    def rename(name: str) -> str | None:
        if layer_names is None:
            return None
        return layer_names(name) if callable(layer_names) else layer_names.get(name)

    def layer(name: str) -> str:
        cad = rename(name) or layer_name(name)
        if cad not in doc.layers:
            settings = drawing.layer(name)
            attribs = {"linetype": settings.linetype} if settings.linetype else {}
            entry = doc.layers.add(cad, color=settings.color, dxfattribs=attribs)
            if settings.label:
                entry.description = settings.label
            if not settings.visible:
                entry.off()
            if settings.locked:
                entry.lock()
            if not settings.printable:
                entry.dxf.plot = 0
        return cad

    for name, pattern in _linetypes().items():  # ISO 128-2 proportions, a width of one unit
        if not pattern:
            continue
        if name in doc.linetypes:
            doc.linetypes.remove(name)
        description = next(r["description"] for r in rows("linetypes", "linetype")
                           if r["name"] == name)  # fmt: skip
        doc.linetypes.add(name, [sum(abs(v) for v in pattern), *pattern],
                          description=f"{description} (ISO 128-2)")  # fmt: skip
    for name in drawing.layers:
        layer(name)

    font = drawing.font

    def emit(space, items, t: Transform, inherited: str, in_block: bool):
        """Add items to a layout or block. ``t`` maps item coordinates to the space's (y down);
        the flip to DXF's y up is applied last."""
        world = FLIP @ t
        k = t.scale_factor
        turn = -1.0 if world.mirrored else 1.0  # arcs run the other way once mirrored

        # Entities are written in world coordinates rather than transformed afterwards: a
        # mirrored transform (as the flip to y up is) would give circles and polylines a
        # downward extrusion, which CAD programs show with odd coordinates.
        def P(x, y):
            return world.apply(x, y)

        def xyb(pts):
            return [(*P(x, y), b * turn) for x, y, b in pts]

        def radius(r, it):
            if not t.is_similarity:
                raise ValueError(f"{type(it).__name__} cannot be scaled unevenly in DXF.")
            return r * k

        def attrs(it, s: Style | None = None, color: str | None = None):
            a = {"layer": layer(drawing.layer_of(it, inherited or "0"))}
            if s is not None and s.linetype:  # the pattern is in widths: scale it by this one's
                a["linetype"] = s.linetype.upper()
                a["ltscale"] = (s.width if s.width is not None else drawing.stroke) * k
            elif s is not None and s.dash:  # the library's dash: 6 of the drawing's widths
                a["linetype"] = "DASHED"
                a["ltscale"] = drawing.stroke * k / 2
            if color:
                a["true_color"] = int(hex6(color)[1:], 16)
            return a

        def hatch(it, s: Style, add_path):
            h = s.hatch
            if h is None:
                return
            entity = space.add_hatch(color=h.color if h.color is not None else 256,
                                     dxfattribs=attrs(it))  # fmt: skip
            if h.pattern.upper() == "SOLID":
                entity.set_solid_fill(color=h.color if h.color is not None else 256)
            else:
                entity.set_pattern_fill(h.pattern, scale=h.scale, angle=h.angle,
                                        color=h.color if h.color is not None else 256)  # fmt: skip
            add_path(entity)

        for it in items:
            if isinstance(it, Group):
                kids = it.items
                if it.clip is not None:  # CAD has no clip to use: cut the geometry
                    from .sheets import clip

                    kids = tuple(c for kid in kids for c in clip(kid, it.clip))
                emit(space, kids, t @ it.transform, drawing.layer_of(it, inherited), in_block)
            elif isinstance(it, Use):
                name = block_name(it.component)
                on = layer(drawing.layer_of(it, inherited or "0"))
                ref = space.add_blockref(name, (0, 0), dxfattribs={"layer": on})
                place = FLIP @ t @ it.transform @ FLIP  # the block is already flipped inside
                if not place.is_identity:
                    ref.transform(_m44(place))
            elif isinstance(it, Earth):
                # One hatch per rectangle around the holes: hatch islands are read
                # inconsistently by CAD programs, plain rectangles are not.
                for rx, ry, rw, rh in earth_pieces(it):
                    e = space.add_hatch(color=52, dxfattribs=attrs(it))
                    e.set_pattern_fill("EARTH", scale=it.tile * 4)  # its tile is 1/4 unit
                    corners = [P(rx, ry), P(rx + rw, ry), P(rx + rw, ry + rh), P(rx, ry + rh)]
                    e.paths.add_polyline_path(corners, is_closed=True, flags=1)
            elif isinstance(it, (Rect, Polygon)):
                s = drawing.style(it, theme)
                local = _rect_xyb(it) if isinstance(it, Rect) else [(x, y, 0) for x, y in it.points]
                pts = xyb(local)
                if s.stroke or s.hatch is None or s.hatch.outline:
                    color = (s.stroke or s.fill) if s.cad_color else None
                    space.add_lwpolyline(pts, format="xyb", close=True,
                                         dxfattribs=attrs(it, s, color))  # fmt: skip
                hatch(it, s, lambda e, pts=pts: e.paths.add_polyline_path(pts, is_closed=True))
            elif isinstance(it, Circle):
                s = drawing.style(it, theme)
                if s.stroke or s.hatch is None or s.hatch.outline:
                    color = (s.stroke or s.fill) if s.cad_color else None
                    space.add_circle(P(it.cx, it.cy), radius(it.r, it),
                                     dxfattribs=attrs(it, s, color))  # fmt: skip

                def arc_path(e, it=it):
                    e.paths.add_edge_path().add_arc(P(it.cx, it.cy), radius(it.r, it), 0, 360)

                hatch(it, s, arc_path)
            elif isinstance(it, Ring):
                color = it.stroke if it.cad_color else None
                for r in (it.r_outer, it.r_inner):
                    space.add_circle(P(it.cx, it.cy), radius(r, it),
                                     dxfattribs=attrs(it, None, color))  # fmt: skip
            elif isinstance(it, (Polyline, Arc)):
                s = drawing.style(it, theme)
                pts = it.points if isinstance(it, Polyline) else arc_points(it)
                color = s.stroke if s.cad_color else None
                space.add_lwpolyline([P(x, y) for x, y in pts], dxfattribs=attrs(it, s, color))
            elif isinstance(it, Line):
                s = drawing.style(it, theme)
                color = s.stroke if s.cad_color else None
                space.add_line(P(it.x1, it.y1), P(it.x2, it.y2), dxfattribs=attrs(it, s, color))
                width = s.width if s.width is not None else drawing.stroke
                for head in arrowheads(it, max(width * 6, font * 0.6)):
                    e = space.add_hatch(dxfattribs=attrs(it))
                    e.paths.add_polyline_path([P(x, y) for x, y in head], is_closed=True)
            elif isinstance(it, Text):
                spin = Transform.rotate(it.rotate)
                rotation = (t @ spin).rotation
                rows = baselines(it.text, it.size, it.valign, it.line_spacing)
                # DXF text heights are of the capitals; placed by the first baseline (TEXT)
                # or the top of the capitals (MTEXT, for more than one line).
                below = rows[0][1] - (it.size * CAP_HEIGHT if len(rows) > 1 else 0.0)
                ox, oy = spin.vector(0.0, below)
                at = P(it.x + ox, it.y + oy)
                if len(rows) == 1:
                    e = space.add_text(it.text, height=it.size * CAP_HEIGHT * k,
                                       dxfattribs=attrs(it) | {"rotation": rotation})  # fmt: skip
                    e.set_placement(at, align=TextEntityAlignment[_ALIGN[it.anchor]])
                else:
                    e = space.add_mtext(it.text, dxfattribs=attrs(it) | {
                        "char_height": it.size * CAP_HEIGHT * k, "rotation": rotation,
                        "insert": at, "attachment_point": _ATTACH[it.anchor],
                        # MTEXT's single spacing is 5/3 of the capitals' height.
                        "line_spacing_factor": it.line_spacing / (CAP_HEIGHT * 5 / 3),
                    })  # fmt: skip
            elif isinstance(it, Dim):
                if it.vertical:
                    base = (it.x1 + it.offset, (it.y1 + it.y2) / 2)
                    angle = 90.0
                else:
                    base = ((it.x1 + it.x2) / 2, it.y1 - it.offset)
                    angle = 0.0
                dfont = it.size or font
                dim = space.add_linear_dim(
                    base=world.apply(*base), p1=world.apply(it.x1, it.y1),
                    p2=world.apply(it.x2, it.y2), angle=angle + t.rotation, text=it.text,
                    dxfattribs=attrs(it),
                    override={"dimtxt": dfont * 0.7 * k, "dimasz": dfont * 0.5 * k,
                              "dimexe": dfont * 0.3 * k, "dimexo": dfont * 0.2 * k,
                              "dimtsz": dfont * 0.4 * k, "dimgap": dfont * 0.2 * k},
                )  # fmt: skip
                dim.render()
            else:
                raise TypeError(f"Cannot draw {type(it).__name__}.")

    for c in drawing.components():
        block = doc.blocks.new(name=block_name(c))
        emit(block, c.items, Transform(), "0", True)
    emit(doc.modelspace(), drawing.items, Transform(), "0", False)
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")


def _rect_xyb(it: Rect) -> list[tuple[float, float, float]]:
    """A rectangle's corners as (x, y, bulge), its corners rounded to ``rx`` by arcs. In y-down
    coordinates the corners run clockwise on the page, which turns anticlockwise once flipped."""
    import math

    x0, x1, y0, y1 = it.x, it.x + it.w, it.y + it.h, it.y  # y0: bottom on the page
    r = min(it.rx, it.w / 2, it.h / 2)
    if r <= 0:
        return [(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)]
    b = -math.tan(math.pi / 8)  # a quarter circle; negative as the flip reverses it
    pts = [(x0 + r, y0, 0), (x1 - r, y0, b), (x1, y0 - r, 0), (x1, y1 + r, b),
           (x1 - r, y1, 0), (x0 + r, y1, b), (x0, y1 + r, 0), (x0, y0 - r, b)]  # fmt: skip
    n = len(pts)
    return [pt for i, pt in enumerate(pts)  # drop zero-length straight sides
            if math.dist(pt[:2], pts[(i + 1) % n][:2]) > 1e-9 or pt[2]]  # fmt: skip
