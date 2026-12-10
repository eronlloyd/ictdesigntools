"""PDF output through reportlab, an optional dependency: ``pip install ictdesigntools[pdf]``.

``to_reportlab`` gives a reportlab ``Drawing`` to place in a document of your own (a platypus
flowable); ``pdf_file`` gives a one-page PDF of the drawing on its own; ``pdf_pages`` a PDF of
drawings that are whole pages already (a sheet with its frame and title block), one a page, at
their own size.

A drawing with layers (see ``Drawing.layer_tree``) is written with PDF optional content: an
optional content group for each layer, named by its label, nested under its parent in the
viewer's layer panel, on or off as the layer is visible, printed or not as it is printable, and
locked as it is locked. A layer of the same name on several pages is one group, so one switch
shows or hides it on every page. The groups are made by whichever reportlab canvas draws the
drawing, so a ``to_reportlab`` drawing placed in a document of your own keeps its layers too.
"""

import functools

from .drawing import (
    MUTED,
    SEP,
    SOIL,
    Drawing,
    Layer,
    LayerNode,
    arc_points,
    arrowheads,
    dash_pattern,
    dim_geometry,
    earth_strokes,
    hatch_look,
    hatch_outline,
    hatch_segments,
    hex6,
)
from .shapes import (
    Arc,
    Circle,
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
from .text import FONT_FILE, LINE_SPACING, baselines
from .transform import Transform


def _reportlab():
    try:
        import reportlab  # noqa: F401
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("PDF output needs reportlab: pip install ictdesigntools[pdf]") from e


# The name the bundled font is registered under in reportlab; PDFs embed the glyphs they use.
PDF_FONT = "DejaVuSans"


def _font() -> str:
    """Register the bundled font with reportlab, once, and give its name."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if PDF_FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(PDF_FONT, FONT_FILE))
    return PDF_FONT


@functools.cache
def _shapes() -> tuple[type, ...]:
    """reportlab's Circle, Group, Line, Path, String and Rect, without the check of every
    attribute as it is set (reportlab's ``shapeChecking``): the writer sets only valid values,
    and the checks took a fifth of the time. They are subclasses, so reportlab draws them as
    its own, and reportlab's own classes keep checking for everyone else."""
    from reportlab.graphics import shapes

    def unchecked(cls):
        return type(cls.__name__, (cls,), {"__setattr__": object.__setattr__})

    names = ("Circle", "Group", "Line", "Path", "String", "Rect")
    return tuple(unchecked(getattr(shapes, n)) for n in names)


def _t(t: Transform) -> tuple[float, ...]:
    return (t.a, t.b, t.c, t.d, t.e, t.f)


def to_reportlab(drawing: Drawing, max_width: float, max_height: float,
                 theme: dict[str, Style] | None = None, layers: bool = True):  # fmt: skip
    """A reportlab ``Drawing`` of ``drawing``, scaled to fit ``max_width`` × ``max_height``
    points. ``layers`` writes the drawing's layers as optional content when it is drawn on a
    PDF canvas; ``False`` draws everything, in drawing order, without them."""
    _reportlab()
    from reportlab.graphics.shapes import Drawing as RDrawing
    from reportlab.lib import colors

    RCircle, RGroup, RLine, Path, String, RRect = _shapes()  # noqa: N806 (classes, named as such)

    vx, vy, vw, vh = drawing.view
    k = min(max_width / vw, max_height / vh)
    out = RDrawing(vw * k, vh * k)
    root = RGroup()
    root.transform = (k, 0, 0, -k, -vx * k, (vh + vy) * k)  # y down, in drawing units
    out.add(root)
    sw = drawing.stroke

    def col(c):
        return colors.HexColor(hex6(c)) if c else None

    def fill(s: Style):
        """The fill color, with its opacity as alpha."""
        c = col(s.fill)
        if c is not None and s.opacity is not None:
            c = colors.Color(c.red, c.green, c.blue, alpha=s.opacity)
        return c

    def stroked(shape, s: Style):
        shape.strokeColor = col(s.stroke)
        width = s.width if s.width is not None else sw
        shape.strokeWidth = width if s.stroke else 0
        pattern = dash_pattern(s, width, sw) if s.stroke else ()
        if pattern:
            shape.strokeDashArray = list(pattern)
        return shape

    face = _font()

    def text(group, x, y, s, size, color, anchor, rotate, valign="middle",
             line_spacing=LINE_SPACING):  # fmt: skip
        place = Transform.translate(x, y) @ Transform.rotate(rotate) @ Transform.scale(1, -1)
        g = RGroup(*(String(0, -below, row, fontName=face, fontSize=size, fillColor=col(color),
                            textAnchor=anchor)
                     for row, below in baselines(s, size, valign, line_spacing)))  # fmt: skip
        g.transform = _t(place)
        group.add(g)

    def path(points, closed, fill_color, s: Style | None, stroke=None, width=0.0):
        p = Path(fillColor=fill(s) if s is not None and fill_color else col(fill_color))
        (x0, y0), *rest = points
        p.moveTo(x0, y0)
        for x, y in rest:
            p.lineTo(x, y)
        if closed:
            p.closePath()
        if s is not None:
            stroked(p, s)
        else:
            p.strokeColor, p.strokeWidth = col(stroke), width if stroke else 0
        return p

    def segments(group, segs, color, width):
        p = Path(strokeColor=col(color), strokeWidth=width, fillColor=None)
        for a, b, c, e in segs:
            p.moveTo(a, b)
            p.lineTo(c, e)
        group.add(p)

    def hatch(group, it, s: Style):
        if s.hatch is not None:
            segs = hatch_segments(hatch_outline(it), s.hatch, drawing.units, sw * 0.5)
            if segs:
                segments(group, segs, *hatch_look(drawing, s))

    def build(items, group):
        for it in items:
            if isinstance(it, (Group, Use)):
                child = RGroup()
                child.transform = _t(it.transform)
                build(it.items if isinstance(it, Group) else it.component.items, child)
                group.add(child)
            elif isinstance(it, Earth):
                segments(group, earth_strokes(it), SOIL, sw * 0.5)
            elif isinstance(it, Rect):
                s = drawing.style(it, theme)
                group.add(stroked(RRect(it.x, it.y, it.w, it.h, rx=it.rx, ry=it.rx,
                                        fillColor=fill(s)), s))  # fmt: skip
                hatch(group, it, s)
            elif isinstance(it, Circle):
                s = drawing.style(it, theme)
                group.add(stroked(RCircle(it.cx, it.cy, it.r, fillColor=fill(s)), s))
                hatch(group, it, s)
            elif isinstance(it, Ring):
                mid, width = (it.r_outer + it.r_inner) / 2, it.r_outer - it.r_inner
                group.add(RCircle(it.cx, it.cy, it.r_inner, fillColor=col(it.bore),
                                  strokeColor=None, strokeWidth=0))  # fmt: skip
                group.add(RCircle(it.cx, it.cy, mid, fillColor=None, strokeColor=col(it.color),
                                  strokeWidth=width))  # fmt: skip
                if it.edge:
                    for r in (it.r_outer, it.r_inner):
                        edge = RCircle(it.cx, it.cy, r, fillColor=None)
                        edge.strokeColor, edge.strokeWidth = col(it.edge), sw * 0.6
                        group.add(edge)
            elif isinstance(it, Polygon):
                s = drawing.style(it, theme)
                group.add(path(it.points, True, s.fill, s))
                hatch(group, it, s)
            elif isinstance(it, Polyline):
                group.add(path(it.points, False, None, drawing.style(it, theme)))
            elif isinstance(it, Arc):
                group.add(path(arc_points(it), False, None, drawing.style(it, theme)))
            elif isinstance(it, Line):
                s = drawing.style(it, theme)
                group.add(stroked(RLine(it.x1, it.y1, it.x2, it.y2), s))
                width = s.width if s.width is not None else sw
                for head in arrowheads(it, max(width * 6, drawing.font * 0.6)):
                    group.add(path(head, True, s.stroke, None))
            elif isinstance(it, Text):
                s = drawing.style(it, theme)
                text(group, it.x, it.y, it.text, it.size, s.color, it.anchor, it.rotate,
                     it.valign, it.line_spacing)  # fmt: skip
            elif isinstance(it, Dim):
                line, ext, ticks, (tx, ty, rot) = dim_geometry(it, drawing.font)
                segments(group, [line, *ext, *ticks], MUTED, sw)
                text(group, tx, ty, it.text, drawing.font, MUTED, "middle", rot)
            else:
                raise TypeError(f"Cannot draw {type(it).__name__}.")

    def layer(node: LayerNode, group):
        child = RGroup()
        build(node.items, child)
        for sub in node.sublayers:
            layer(sub, child)
        group.add(_marked(node.name, node.label, node.layer, child))

    tree = drawing.layer_tree() if layers else ()
    if tree:
        for node in tree:
            layer(node, root)
    else:
        build(drawing.items, root)
    return out


def _marked(name: str, label: str, settings: Layer, group):
    """``group`` as one layer's marked content: ``/OC /name BDC … EMC`` around it on a PDF
    canvas, the group alone on any other."""
    from reportlab.graphics.shapes import DirectDraw
    from reportlab.pdfgen.canvas import Canvas

    class Marked(DirectDraw):
        def drawDirectly(self, renderer):  # noqa: N802 (reportlab's name)
            canvas = getattr(renderer, "_canvas", None)
            if not isinstance(canvas, Canvas):
                renderer.drawNode(group)
                return
            key = _OptionalContent.of(canvas).use(name, label, settings)
            canvas._code.append(f"/OC /{key} BDC")
            renderer.drawNode(group)
            canvas._code.append("EMC")

    return Marked()


class _OptionalContent:
    """The optional content groups of one canvas's document: the groups, which page uses
    which, and the catalog's ``/OCProperties``. reportlab has no optional content of its own,
    so this adds each page's ``/Properties`` resource and the catalog entry as they are
    written."""

    def __init__(self, canvas):
        from reportlab.pdfbase.pdfdoc import PDFCatalog, PDFPage

        self.canvas, self.doc = canvas, canvas._doc
        self.groups: dict[str, tuple[str, object, Layer]] = {}  # name: key, group, settings
        self.order: list[str] = []  # every page's layers merged, in drawing order
        self.last = ""  # the layer drawn last on this page
        self.page: dict[str, object] = {}  # key: reference, for the page being drawn
        oc = self

        class Page(PDFPage):
            def check_format(self, document):
                super().check_format(document)
                if self.Resources is not None and getattr(self, "_oc", None):
                    self.Resources.Properties.update(self._oc)

        class Catalog(PDFCatalog):
            __NoDefault__ = (*PDFCatalog.__NoDefault__, "OCProperties")

            def format(self, document):
                self.OCProperties = oc.properties()
                return super().format(document)

        self.page_class = Page
        self.doc.Catalog.__class__ = Catalog
        show = canvas.showPage

        def show_page():
            pages = self.doc.Pages.pages
            before = len(pages)
            show()
            if self.page and len(pages) > before:
                pages[-1].__class__ = Page
                pages[-1]._oc = dict(self.page)
            self.page, self.last = {}, ""

        canvas.showPage = show_page

    @classmethod
    def of(cls, canvas) -> _OptionalContent:
        oc = getattr(canvas, "_ict_optional_content", None)
        if oc is None:
            oc = canvas._ict_optional_content = cls(canvas)
        return oc

    def use(self, name: str, label: str, settings: Layer) -> str:
        """The resource name of layer ``name``'s group on this page, made on first use."""
        from reportlab.pdfbase.pdfdoc import PDFDictionary, PDFName, PDFString

        if name not in self.groups:
            key = f"OC{len(self.groups) + 1}"
            state = {True: PDFName("ON"), False: PDFName("OFF")}
            group = PDFDictionary({
                "Type": PDFName("OCG"),
                "Name": PDFString(label),
                "Usage": PDFDictionary({
                    "View": PDFDictionary({"ViewState": state[settings.visible]}),
                    "Print": PDFDictionary({"PrintState": state[settings.printable]}),
                }),
            })  # fmt: skip
            self.doc.Reference(group, f"ictOCG.{key}")
            self.groups[name] = (key, group, settings)
            # After the layer drawn before it on this page, so the panel keeps each page's order.
            at = self.order.index(self.last) + 1 if self.last else 0
            self.order.insert(at, name)
        self.last = name
        key, group, _ = self.groups[name]
        self.page[key] = self.doc.Reference(group)
        return key

    def properties(self):
        """The catalog's ``/OCProperties``: every group, the default configuration with the
        panel's nesting, which groups start off and are locked, and print by ``PrintState``."""
        from reportlab.pdfbase.pdfdoc import PDFArray, PDFDictionary, PDFName, PDFString

        ref = {name: self.doc.Reference(self.groups[name][1]) for name in self.order}

        def order(names: list[str]) -> list:
            out: list = []
            for name in names:
                out.append(ref[name])
                subs = [n for n in ref if SEP in n and n.rsplit(SEP, 1)[0] == name]
                if subs:
                    out.append(PDFArray(order(subs)))
            return out

        settings = {name: s for name, (_, _, s) in self.groups.items()}
        everything = PDFArray(list(ref.values()))
        config = {
            "Name": PDFString("Layers"),
            "Order": PDFArray(order([n for n in ref if n.rsplit(SEP, 1)[0] not in ref
                                     or SEP not in n])),
            "ON": PDFArray([ref[n] for n, s in settings.items() if s.visible]),
            "OFF": PDFArray([ref[n] for n, s in settings.items() if not s.visible]),
            "AS": PDFArray([PDFDictionary({
                "Event": PDFName("Print"), "OCGs": everything,
                "Category": PDFArray([PDFName("Print")]),
            })]),
        }  # fmt: skip
        locked = [ref[n] for n, s in settings.items() if s.locked]
        if locked:
            config["Locked"] = PDFArray(locked)
        return PDFDictionary({"OCGs": everything, "D": PDFDictionary(config)})


def pdf_file(drawing: Drawing, page: tuple[float, float] = (612.0, 792.0), margin: float = 36.0,
             theme: dict[str, Style] | None = None, layers: bool = True) -> bytes:  # fmt: skip
    """A one-page PDF (US letter unless ``page`` says otherwise, in points) with the drawing
    fitted inside the margins, its layers as optional content unless ``layers`` is False."""
    _reportlab()
    import io

    from reportlab.graphics import renderPDF
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=page)
    canvas.setTitle(drawing.title or "Drawing")
    rd = to_reportlab(drawing, page[0] - 2 * margin, page[1] - 2 * margin, theme, layers)
    renderPDF.draw(rd, canvas, (page[0] - rd.width) / 2, page[1] - margin - rd.height)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


MM_TO_PT = 72 / 25.4


def pdf_pages(drawings: list[Drawing], title: str = "",
              theme: dict[str, Style] | None = None, layers: bool = True) -> bytes:  # fmt: skip
    """A PDF with each drawing on a page of its own size: a drawing in millimeters (or inches)
    whose ``view`` is the page prints at 1:1, as vector graphics. Layers of the same name on
    several pages share one switch in the viewer."""
    _reportlab()
    import io

    from reportlab.graphics import renderPDF
    from reportlab.pdfgen.canvas import Canvas

    if not drawings:
        raise ValueError("A PDF needs at least one page.")
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    canvas.setTitle(title or drawings[0].title or "Drawings")
    canvas.setCreator("ictdesigntools")
    for d in drawings:
        k = MM_TO_PT if d.units == "mm" else 72.0
        w, h = d.view[2] * k, d.view[3] * k
        canvas.setPageSize((w, h))
        renderPDF.draw(to_reportlab(d, w, h, theme, layers), canvas, 0, 0)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()
