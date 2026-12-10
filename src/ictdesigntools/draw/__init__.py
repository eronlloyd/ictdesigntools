"""Drawings described once and written out as SVG, PDF or DXF.

A ``Drawing`` holds shapes (``Rect``, ``Circle``, ``Ring``, ``Polygon``, ``Polyline``, ``Arc``,
``Line``, ``Text``, ``Dim``, ``Earth``) in real units, millimeters by default, with y down as
in SVG. ``Group`` moves, turns or scales shapes together; a ``Component`` is a part drawn
once and placed many times with ``Use``. Shapes take their look from named ``Style``\\s, so
color and line weight live in one place and a ``theme`` can restyle a drawing for a dark page
or for print. ``Meta`` marks what a part is (an id, a kind and data) so a page can make it
interactive.

Outputs:

* ``to_svg`` / ``svg_file``: the standard library only.
* ``draw.pdf.to_reportlab`` / ``pdf_file`` / ``pdf_pages``: needs ``ictdesigntools[pdf]``.
* ``draw.dxf.to_dxf``: needs ``ictdesigntools[dxf]``; components become blocks.
* ``draw.png.png_file`` / ``png_files`` / ``to_image``: needs ``ictdesigntools[png]`` (Pillow).

``to_svg(classes=True)`` names each styled shape's class after its style, so a page's CSS can
theme it (dark mode); ``to_svg(interactive=True)`` with ``interactive_script()`` served on the
page makes parts with a ``Meta`` id hoverable, focusable and selectable.

``draw.graph`` draws network topologies (a networkx graph, node-link JSON or its own
``Graph``) in layered or tree layouts with attribute styles and highlighted routes.

Shapes go on layers, by their own ``layer``, their style's or their group's, and one ``Layer``
model serves every output: optional content groups a PDF viewer can switch, Inkscape layers in
SVG and layers in DXF. ``standard_layers()`` gives the names and order, bottom to top, that the
generated drawings share: frame, spaces, grid, underfloor, equipment, pathways, power, cabling,
labels, dimensions, checks and notes. Annotations go on a sublayer of what they annotate
(``annotation("cabling")`` is ``"cabling/labels"``), so they show and hide with it.

``draw.chart`` draws bar charts (grouped, stacked or across the page) and line charts, with
axes, ticks, a legend and notes, each series on its own layer.

``draw.diff`` compares two versions of a drawing shape by shape and draws the comparison: the
unchanged in gray, the old in blue, the new in red, each change clouded, numbered and on a
layer of its own to switch on and off. ``draw.store`` saves a drawing's model as canonical JSON
(or inside its SVG) with a revision and a content hash, and loads it back to compare later.

``draw.sheets`` puts drawings on sheets as a construction set: ISO, ANSI and ARCH paper,
standard scales, views at scale, a title block with revisions, UDS sheet numbers, a cover sheet
and sheet index, and checks for what would print wrong.

``draw.text`` estimates text widths to fit labels, and ``draw.layout`` places things in
grids, stacks and rack units and wraps outlines around circles.

>>> from ictdesigntools.draw import Drawing, Rect, Text, to_svg
>>> d = Drawing(title="Panel").add(Rect(0, 0, 482.6, 44.45, stroke="#000"),
...                                Text(241.3, 22.2, "24-port patch panel", 8))
>>> to_svg(d.fit(5)).startswith("<svg")
True
"""

from .assets import interactive_css, interactive_script
from .drawing import (
    ANNOTATIONS,
    INK,
    MUTED,
    PAPER,
    SOIL,
    STANDARD_LAYERS,
    Drawing,
    Layer,
    LayerError,
    LayerNode,
    annotation,
    hatches,
    linetype_pattern,
    linetypes,
    standard_layers,
)
from .layout import RACK_UNIT_MM, RACK_WIDTH_MM, circle_hull, convex_hull, grid, rack_y, stack
from .shapes import (
    Arc,
    Circle,
    Component,
    Dim,
    Earth,
    Group,
    Hatch,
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
from .svg import svg_file, to_svg
from .text import fit_size, text_width, truncate, wrap
from .transform import IDENTITY, Transform, rotate, scale, translate

__all__ = [
    "INK", "MUTED", "PAPER", "SOIL", "Drawing",
    "ANNOTATIONS", "STANDARD_LAYERS", "Layer", "LayerError", "LayerNode", "annotation",
    "standard_layers", "hatches", "linetypes", "linetype_pattern",
    "RACK_UNIT_MM", "RACK_WIDTH_MM", "circle_hull", "convex_hull", "grid", "rack_y", "stack",
    "Arc", "Circle", "Component", "Dim", "Earth", "Group", "Hatch", "Line", "Meta", "Polygon",
    "Polyline", "Rect", "Ring", "Style", "Text", "Use",
    "svg_file", "to_svg", "fit_size", "text_width", "truncate", "wrap",
    "IDENTITY", "Transform", "rotate", "scale", "translate",
    "interactive_css", "interactive_script",
]  # fmt: skip
