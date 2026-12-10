"""SVG output, with the standard library only.

Shapes carry their ``Meta`` as ``data-id``, ``data-kind`` and ``data-<key>`` attributes and
their titles as ``<title>`` (hover text and an accessible name), so a page can make parts
interactive with a small script and no framework. Components are written once in ``<defs>``
and placed with ``<use>``. Nothing is styled inline, so the SVG works under a strict
Content-Security-Policy.

A drawing with layers (see ``Drawing.layer_tree``) is written as Inkscape layers: a group for
each, bottom to top, with ``inkscape:groupmode="layer"``, its label as ``inkscape:label``, its
name as ``data-layer`` (for a page's script or stylesheet) and an id from its name, sublayers
nested inside their parent. Other SVG viewers draw the groups as usual.
"""

import re
from xml.sax.saxutils import escape, quoteattr

from .drawing import (
    MUTED,
    SEP,
    SOIL,
    Drawing,
    LayerNode,
    arc_points,
    arrowheads,
    dash_pattern,
    dim_geometry,
    earth_strokes,
    hatch_look,
    hatch_outline,
    hatch_segments,
)
from .shapes import (
    Arc,
    Circle,
    Component,
    Dim,
    Earth,
    Group,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
)
from .text import FONT_NAME, LINE_SPACING, baselines
from .transform import _f


def to_svg(drawing: Drawing, css_class: str = "", standalone: bool = False,
           theme: dict[str, Style] | None = None, id_prefix: str = "", classes: bool = False,
           class_prefix: str = "d-", interactive: bool = False,
           layers: bool = True) -> str:  # fmt: skip
    """The drawing as an ``<svg>`` element.

    ``standalone`` adds the namespace and a physical size for a file; ``id_prefix`` keeps
    component ids unique when a page holds several drawings; ``theme`` overrides named styles.
    ``classes`` also gives every shape with a named style the class ``<class_prefix><name>``, so
    a page's stylesheet can restyle it (a dark theme, a highlight) over the colors written as
    attributes, which stay as the fallback. ``interactive`` marks the drawing for the optional
    script (``interactive_script()``): hover, select, keyboard focus and a ``draw:select``
    event for parts that carry a ``Meta`` id. ``layers`` writes the drawing's layers as
    Inkscape layers; ``False`` keeps the content in drawing order, without them."""
    x, y, w, h = drawing.view
    tree = drawing.layer_tree() if layers else ()
    locked = any(n.layer.locked for top in tree for n in top.walk())
    out = [
        f'<svg viewBox="{_f(x)} {_f(y)} {_f(w)} {_f(h)}" role="img"',
        f' class="{escape(css_class)}"' if css_class else "",
        " data-draw-interactive" if interactive else "",
        ' xmlns="http://www.w3.org/2000/svg"' if standalone else "",
        f' xmlns:inkscape="{INKSCAPE}"' if tree else "",
        f' xmlns:sodipodi="{SODIPODI}"' if locked else "",
        f' width="{_f(w)}{drawing.units}" height="{_f(h)}{drawing.units}"' if standalone else "",
        f' font-family="{FONT_FAMILY}">',
        f"<title>{escape(drawing.title)}</title>" if drawing.title else "",
        f"<desc>{escape(drawing.desc)}</desc>" if drawing.desc else "",
    ]
    r = _Renderer(drawing, theme, id_prefix, class_prefix if classes else None)
    components = drawing.components()
    if components:
        out.append("<defs>")
        for c in components:
            out.append(f'<g id="{r.component_id(c)}">')
            r.items(c.items, out)
            out.append("</g>")
        out.append("</defs>")
    if tree:
        for node in tree:
            r.layer(node, out)
    else:
        r.items(drawing.items, out)
    out.append("</svg>")
    return "".join(out)


def svg_file(drawing: Drawing, theme: dict[str, Style] | None = None) -> bytes:
    """A standalone SVG file, at full size in the drawing's units."""
    body = to_svg(drawing, standalone=True, theme=theme)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n").encode("utf-8")


_KEY = re.compile(r"[^a-z0-9-]+")
# The bundled font first, then faces as wide or narrower, so fitted labels still fit.
FONT_FAMILY = f"'{FONT_NAME}', Helvetica, Arial, sans-serif"
INKSCAPE = "http://www.inkscape.org/namespaces/inkscape"
SODIPODI = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"


def meta_attrs(meta: Meta) -> str:
    """``data-`` attributes for a part's meta."""
    if not meta:
        return ""
    attrs = []
    if meta.id:
        attrs.append(f" data-id={quoteattr(meta.id)}")
    if meta.kind:
        attrs.append(f" data-kind={quoteattr(meta.kind)}")
    for key, value in meta.data:
        name = _KEY.sub("-", key.lower()).strip("-")
        if name and name not in ("id", "kind"):
            attrs.append(f" data-{name}={quoteattr(value)}")
    return "".join(attrs)


def _close(tag: str, title: str) -> str:
    return f"><title>{escape(title)}</title></{tag}>" if title else "/>"


class _Renderer:
    def __init__(self, drawing: Drawing, theme, prefix: str, class_prefix: str | None):
        self.d, self.theme, self.prefix = drawing, theme, prefix
        self.class_prefix = class_prefix
        self.sw = drawing.stroke

    def cls(self, it) -> str:
        """The class attribute for a shape's named style, when classes are on."""
        name = getattr(it, "style", "")
        if self.class_prefix is None or not name:
            return ""
        return f' class="{self.class_prefix}{_KEY.sub("-", name.lower()).strip("-")}"'

    def component_id(self, c: Component) -> str:
        return f"{self.prefix}c-" + _KEY.sub("-", c.name.lower()).strip("-")

    def stroke(self, s: Style) -> str:
        if not s.stroke:
            return ""
        width = s.width if s.width is not None else self.sw
        pattern = dash_pattern(s, width, self.sw)
        dash = f' stroke-dasharray="{" ".join(_f(v) for v in pattern)}"' if pattern else ""
        return f' stroke="{s.stroke}" stroke-width="{_f(width)}"{dash}'

    @staticmethod
    def fill(s: Style, closed: bool = True) -> str:
        if not (closed and s.fill):
            return ' fill="none"'
        alpha = f' fill-opacity="{_f(s.opacity)}"' if s.opacity is not None else ""
        return f' fill="{s.fill}"{alpha}'

    def hatch(self, it, s: Style, out: list[str]) -> None:
        """A closed shape's hatch pattern, as one path of strokes over its fill."""
        if s.hatch is None:
            return
        segs = hatch_segments(hatch_outline(it), s.hatch, self.d.units, self.sw * 0.5)
        if segs:
            color, width = hatch_look(self.d, s)
            d = "".join(f"M{_f(a)} {_f(b)}L{_f(c)} {_f(e)}" for a, b, c, e in segs)
            out.append(f'<path d="{d}" stroke="{color}" stroke-width="{_f(width)}" fill="none"'
                       ' data-hatch="' + escape(s.hatch.pattern.upper()) + '"/>')  # fmt: skip

    def layer_id(self, name: str) -> str:
        return f"{self.prefix}layer-" + _KEY.sub("-", name.replace(SEP, "--").lower()).strip("-")

    def layer(self, node: LayerNode, out: list[str]) -> None:
        """An Inkscape layer: hidden ones get ``display="none"`` (an attribute, not a style, for
        a strict Content-Security-Policy) and locked ones ``sodipodi:insensitive``."""
        out.append(
            f'<g id="{self.layer_id(node.name)}" inkscape:groupmode="layer"'
            f" inkscape:label={quoteattr(node.label)} data-layer={quoteattr(node.name)}"
            + ("" if node.layer.visible else ' display="none"')
            + (' sodipodi:insensitive="true"' if node.layer.locked else "")
            + ">"
        )  # fmt: skip
        self.items(node.items, out)
        for sub in node.sublayers:
            self.layer(sub, out)
        out.append("</g>")

    def items(self, items, out: list[str]) -> None:
        for it in items:
            self.item(it, out)

    def item(self, it, out: list[str]) -> None:
        sw = self.sw
        if isinstance(it, Group):
            tr = "" if it.transform.is_identity else f' transform="{it.transform.svg()}"'
            out.append(f"<g{tr}{meta_attrs(it.meta)}>")
            if it.title:
                out.append(f"<title>{escape(it.title)}</title>")
            self.items(it.items, out)
            out.append("</g>")
        elif isinstance(it, Use):
            tr = "" if it.transform.is_identity else f' transform="{it.transform.svg()}"'
            href = self.component_id(it.component)
            title = it.title or it.component.title
            out.append(f'<use href="#{href}"{tr}{meta_attrs(it.meta)}' + _close("use", title))
        elif isinstance(it, Earth):
            d = "".join(f"M{_f(a)} {_f(b)}L{_f(c)} {_f(e)}" for a, b, c, e in earth_strokes(it))
            out.append(f'<path d="{d}" stroke="{SOIL}" stroke-width="{_f(sw * 0.5)}"'
                       ' fill="none"/>')  # fmt: skip
        elif isinstance(it, Rect):
            s = self.d.style(it, self.theme)
            out.append(
                f'<rect x="{_f(it.x)}" y="{_f(it.y)}" width="{_f(it.w)}" height="{_f(it.h)}"'
                + (f' rx="{_f(it.rx)}"' if it.rx else "")
                + self.fill(s) + self.stroke(s) + self.cls(it)
                + meta_attrs(it.meta) + _close("rect", it.title)
            )  # fmt: skip
            self.hatch(it, s, out)
        elif isinstance(it, Circle):
            s = self.d.style(it, self.theme)
            out.append(
                f'<circle cx="{_f(it.cx)}" cy="{_f(it.cy)}" r="{_f(it.r)}"'
                + self.fill(s) + self.stroke(s) + self.cls(it)
                + meta_attrs(it.meta) + _close("circle", it.title)
            )  # fmt: skip
            self.hatch(it, s, out)
        elif isinstance(it, Ring):
            mid, width = (it.r_outer + it.r_inner) / 2, it.r_outer - it.r_inner
            c = f'cx="{_f(it.cx)}" cy="{_f(it.cy)}"'
            out.append(
                f"<g{self.cls(it)}{meta_attrs(it.meta)}>"
                + (f"<title>{escape(it.title)}</title>" if it.title else "")
                + f'<circle {c} r="{_f(it.r_inner)}" fill="{it.bore}"/>'
                + f'<circle {c} r="{_f(mid)}" fill="none" stroke="{it.color}"'
                f' stroke-width="{_f(width)}"/>'
                + "".join(f'<circle {c} r="{_f(r)}" fill="none" stroke="{it.edge}"'
                          f' stroke-width="{_f(sw * 0.6)}"/>'
                          for r in (it.r_outer, it.r_inner) if it.edge)
                + "</g>"
            )  # fmt: skip
        elif isinstance(it, (Polygon, Polyline)):
            s = self.d.style(it, self.theme)
            closed = isinstance(it, Polygon)
            d = "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in it.points) + ("Z" if closed else "")
            out.append(f'<path d="{d}"' + self.fill(s, closed) + self.stroke(s) + self.cls(it)
                       + meta_attrs(it.meta) + _close("path", it.title))  # fmt: skip
            if closed:
                self.hatch(it, s, out)
        elif isinstance(it, Arc):
            s = self.d.style(it, self.theme)
            pts = arc_points(it)
            d = "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in pts)
            out.append(f'<path d="{d}" fill="none"' + self.stroke(s) + self.cls(it)
                       + meta_attrs(it.meta) + "/>")  # fmt: skip
        elif isinstance(it, Line):
            s = self.d.style(it, self.theme)
            out.append(
                f'<line x1="{_f(it.x1)}" y1="{_f(it.y1)}" x2="{_f(it.x2)}" y2="{_f(it.y2)}"'
                + self.stroke(s) + self.cls(it) + meta_attrs(it.meta) + "/>"
            )  # fmt: skip
            width = s.width if s.width is not None else sw
            for head in arrowheads(it, max(width * 6, self.d.font * 0.6)):
                d = "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in head) + "Z"
                out.append(f'<path d="{d}" fill="{s.stroke}"/>')
        elif isinstance(it, Text):
            s = self.d.style(it, self.theme)
            out.append(svg_text(it.x, it.y, it.text, it.size, s.color, it.anchor, it.rotate,
                                self.cls(it) + meta_attrs(it.meta), it.valign,
                                it.line_spacing))  # fmt: skip
        elif isinstance(it, Dim):
            line, ext, ticks, (tx, ty, rot) = dim_geometry(it, self.d.font)
            d = "".join(f"M{_f(a)} {_f(b)}L{_f(c)} {_f(e)}" for a, b, c, e in [line, *ext, *ticks])
            out.append(f'<path d="{d}" stroke="{MUTED}" stroke-width="{_f(sw)}" fill="none"/>')
            out.append(svg_text(tx, ty, it.text, self.d.font, MUTED, "middle", rot))
        else:
            raise TypeError(f"Cannot draw {type(it).__name__}.")


def svg_text(x, y, text, size, color, anchor, rotate, attrs: str = "", valign: str = "middle",
             line_spacing: float = LINE_SPACING) -> str:  # fmt: skip
    """A ``<text>`` element set on its baselines (``draw.text.baselines``), so it lines up
    with the PDF and PNG; one ``<tspan>`` a line when there are more than one."""
    transform = f' transform="rotate({_f(-rotate)} {_f(x)} {_f(y)})"' if rotate else ""
    rows = baselines(text, size, valign, line_spacing)
    head = f'<text x="{_f(x)}" y="{_f(y + rows[0][1])}" font-size="{_f(size)}" fill="{color}"'
    head += f' text-anchor="{anchor}"{transform}{attrs}>'
    if len(rows) == 1:
        return head + f"{escape(text)}</text>"
    spans = "".join(f'<tspan x="{_f(x)}" y="{_f(y + below)}">{escape(row)}</tspan>'
                    for row, below in rows)  # fmt: skip
    return head + spans + "</text>"
