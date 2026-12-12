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

import math
import re
from xml.sax.saxutils import escape, quoteattr

from .drawing import SEP, Drawing
from .lower import (
    NO_META,
    ClipOp,
    GroupOp,
    PathOp,
    TextOp,
    as_rect,
    lower,
    lower_items,
)
from .shapes import Component, Meta, Style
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
        f" class={quoteattr(css_class)}" if css_class else "",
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
            r.ops(lower_items(drawing, c.items, theme), out)
            out.append("</g>")
        out.append("</defs>")
    r.ops(lower(drawing, theme, layers, tree), out)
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
        self.clips = 0

    def cls(self, source) -> str:
        """The class attribute for a shape's named style, when classes are on."""
        name = getattr(source, "style", "")
        if self.class_prefix is None or not name:
            return ""
        return f' class="{self.class_prefix}{_KEY.sub("-", name.lower()).strip("-")}"'

    def component_id(self, c: Component) -> str:
        return f"{self.prefix}c-" + _KEY.sub("-", c.name.lower()).strip("-")

    def layer_id(self, name: str) -> str:
        return f"{self.prefix}layer-" + _KEY.sub("-", name.replace(SEP, "--").lower()).strip("-")

    def ops(self, ops, out: list[str]) -> None:
        for op in ops:
            if isinstance(op, PathOp):
                out.append(self.path(op))
            elif isinstance(op, TextOp):
                attrs = self.cls(op.source) + meta_attrs(getattr(op.source, "meta", NO_META))
                out.append(_text(op, attrs, getattr(op.source, "title", "")))
            elif isinstance(op, GroupOp):
                self.group(op, out)
            else:
                self.clip(op, out)

    def clip(self, op: ClipOp, out: list[str]) -> None:
        """What a clip holds, in a group drawn through a ``<clipPath>`` of the clip's path."""
        self.clips += 1
        key = f"{self.prefix}clip-{self.clips}"
        box = as_rect(op.segments)
        shape = (f'<rect x="{_f(box[0])}" y="{_f(box[1])}" width="{_f(box[2])}"'
                 f' height="{_f(box[3])}"/>' if box and not box[4]
                 else f'<path d="{_d(op.segments)}"/>')  # fmt: skip
        out.append(f'<clipPath id="{key}">{shape}</clipPath><g clip-path="url(#{key})">')
        self.ops(op.items, out)
        out.append("</g>")

    def group(self, op: GroupOp, out: list[str]) -> None:
        tr = "" if op.transform.is_identity else f' transform="{op.transform.svg()}"'
        if op.kind == "layer":
            self.layer(op, out)
        elif op.kind == "use":
            href = self.prefix + "c-" + _KEY.sub("-", op.component.lower()).strip("-")
            out.append(f'<use href="#{href}"{tr}{meta_attrs(op.meta)}' + _close("use", op.title))
        else:  # a group, or a shape drawn in parts
            cls = self.cls(op.source) if op.kind == "shape" else ""
            out.append(f"<g{tr}{cls}{meta_attrs(op.meta)}>")
            if op.title:
                out.append(f"<title>{escape(op.title)}</title>")
            self.ops(op.items, out)
            out.append("</g>")

    def layer(self, op: GroupOp, out: list[str]) -> None:
        """An Inkscape layer: hidden ones get ``display="none"`` (an attribute, not a style, for
        a strict Content-Security-Policy) and locked ones ``sodipodi:insensitive``."""
        node = op.node
        out.append(
            f'<g id="{self.layer_id(node.name)}" inkscape:groupmode="layer"'
            f" inkscape:label={quoteattr(node.label)} data-layer={quoteattr(node.name)}"
            + ("" if node.layer.visible else ' display="none"')
            + (' sodipodi:insensitive="true"' if node.layer.locked else "")
            + ">"
        )  # fmt: skip
        self.ops(op.items, out)
        out.append("</g>")

    def path(self, op: PathOp) -> str:
        """A path as SVG's own rect, circle or line for a shape that is one, else a path."""
        tag = op.element[0] if op.element else "path"
        if tag == "rect":
            _, x, y, w, h, r = op.element
            geometry = (f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(w)}" height="{_f(h)}"'
                        + (f' rx="{_f(r)}"' if r else ""))  # fmt: skip
        elif tag == "circle":
            _, cx, cy, r = op.element
            geometry = f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}"'
        elif tag == "line":
            _, x1, y1, x2, y2 = op.element
            geometry = f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}"'
        else:
            geometry = f'<path d="{_d(op.segments)}"'
        if tag == "line":
            attrs = self.stroke(op)
        elif op.role == "hatch" or (not op.role and not hasattr(op.source, "style")):
            attrs = self.stroke(op) + self.fill(op)  # strokes with no look of their own, as before
        else:
            attrs = self.fill(op) + self.stroke(op)
        if op.hatch:
            return f"{geometry}{attrs} data-hatch={quoteattr(op.hatch)}/>"
        if op.role:
            return f"{geometry}{attrs}/>"
        it = op.source
        attrs += self.cls(it) + meta_attrs(getattr(it, "meta", NO_META))
        return geometry + attrs + _close(tag, getattr(it, "title", ""))

    @staticmethod
    def stroke(op: PathOp) -> str:
        if not op.stroke:
            return ""
        dash = f' stroke-dasharray="{" ".join(_f(v) for v in op.dash)}"' if op.dash else ""
        return f' stroke="{op.stroke}" stroke-width="{_f(op.width)}"{dash}'

    @staticmethod
    def fill(op: PathOp) -> str:
        if not (op.closed and op.fill):
            return ' fill="none"'
        alpha = f' fill-opacity="{_f(op.opacity)}"' if op.opacity is not None else ""
        return f' fill="{op.fill}"{alpha}'


def _d(segments) -> str:
    """A path's ``d``, its arcs as ``A`` commands (a full circle as two half turns)."""
    out = []
    pen: tuple[float, float] | None = None
    for seg in segments:
        kind = seg[0]
        if kind in ("M", "L"):
            out.append(f"{kind}{_f(seg[1])} {_f(seg[2])}")
            pen = (seg[1], seg[2])
        elif kind == "A":
            _, cx, cy, r, start, sweep = seg
            first = _on_circle(cx, cy, r, start)
            if pen is None:
                out.append(f"M{_f(first[0])} {_f(first[1])}")
            elif math.dist(pen, first) > 1e-9:  # the line to the arc's start, as flatten draws
                out.append(f"L{_f(first[0])} {_f(first[1])}")
            parts = 2 if abs(sweep) >= 360 else 1
            step = sweep / parts
            flag = f"{int(abs(step) > 180)} {int(step < 0)}"  # large arc; clockwise on the page
            for i in range(1, parts + 1):
                pen = _on_circle(cx, cy, r, start + step * i)
                out.append(f"A{_f(r)} {_f(r)} 0 {flag} {_f(pen[0])} {_f(pen[1])}")
        else:
            out.append("Z")
    return "".join(out)


def _on_circle(cx: float, cy: float, r: float, degrees: float) -> tuple[float, float]:
    a = math.radians(degrees)
    return cx + r * math.cos(a), cy - r * math.sin(a)


def _text(op: TextOp, attrs: str, title: str = "") -> str:
    """A ``<text>`` element on the baselines ``lower`` set it on, with its ``title``."""
    x, y, rows = op.x, op.y, op.rows
    transform = f' transform="rotate({_f(-op.rotate)} {_f(x)} {_f(y)})"' if op.rotate else ""
    head = f'<text x="{_f(x)}" y="{_f(y + rows[0][1])}" font-size="{_f(op.size)}"'
    head += f' fill="{op.color}" text-anchor="{op.anchor}"{transform}{attrs}>'
    if title:
        head += f"<title>{escape(title)}</title>"
    if len(rows) == 1:
        return head + f"{escape(op.text)}</text>"
    spans = "".join(f'<tspan x="{_f(x)}" y="{_f(y + below)}">{escape(row)}</tspan>'
                    for row, below in rows)  # fmt: skip
    return head + spans + "</text>"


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
