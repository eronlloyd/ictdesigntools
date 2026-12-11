"""Visual regression: reference drawings drawn as PNG and compared with golden images.

The other draw tests check what a drawing is made of; these check what it looks like, so a
change to line types, hatches, text or the PNG pipeline shows up as pixels. Each case is drawn
at a small size with the bundled font (``draw.text``), the same on every machine for one
Pillow version, and compared with ``tests/visual/<case>.png``. A case fails when more than
``TOLERANCE`` of its pixels differ by more than ``LEVEL`` in any channel; the failure writes the
image drawn and an overlay of the two (``draw.diff.raster_overlay``: gray in both, blue only
golden, red only new) next to the test's temporary folder, and names them.

When a change is meant to change how drawings look, regenerate the golden images and review
them in the pull request::

    ICTDESIGNTOOLS_UPDATE_GOLDEN=1 uv run pytest tests/test_draw_visual.py
"""

import io
import math
import os
from pathlib import Path

import networkx as nx
import pytest

from ictdesigntools.draw import (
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
    Use,
    linetypes,
    rotate,
    scale,
    translate,
)
from ictdesigntools.draw import png as draw_png
from ictdesigntools.draw.chart import Axis, BarChart, LineChart, Series
from ictdesigntools.draw.diff import compare, raster_overlay
from ictdesigntools.draw.graph import topology
from ictdesigntools.draw.sheets import Project, Sheet, SheetSet, View
from ictdesigntools.draw.store import Revision

pytest.importorskip("PIL")

from PIL import Image, ImageChops

GOLDEN = Path(__file__).parent / "visual"
UPDATE = os.environ.get("ICTDESIGNTOOLS_UPDATE_GOLDEN") == "1"
WIDTH_PX = 480  # small, so the golden images stay a few kilobytes each
LEVEL = 64  # a channel difference that counts as a changed pixel
TOLERANCE = 0.002  # the share of changed pixels allowed: antialiasing, not drawing


def shapes() -> Drawing:
    d = Drawing(styles={"wall": Style(fill="#d9d6cf", stroke="#0b0b0b", width=0.5),
                        "glass": Style(fill="#1f5fd1", opacity=0.4)})  # fmt: skip
    return d.add(
        Rect(5, 5, 30, 20, style="wall"),
        Rect(40, 5, 30, 20, rx=4, fill="#e8710a", stroke="#000", dash=True),
        Rect(20, 15, 30, 20, style="glass"),
        Circle(85, 15, 10, fill="#ffffff", stroke="#d7263d", width=1.0),
        Polygon(((5, 45), (25, 35), (35, 55), (10, 60)), fill="#7d3cb5", stroke="#000"),
        Polyline(((40, 40), (50, 55), (60, 40), (70, 55)), stroke="#1f5fd1", width=0.8),
        Arc(85, 50, 10, 0, 225, stroke="#0b0b0b", width=0.6),
        Line(5, 70, 45, 70, arrow="end"),
        Line(50, 70, 95, 70, arrow="both", dash=True, stroke="#d7263d"),
    ).fit(3)


def text() -> Drawing:
    d = Drawing()
    for i, anchor in enumerate(("start", "middle", "end")):
        d.add(Circle(50, 8 + i * 10, 0.6, fill="#d7263d"),
              Text(50, 8 + i * 10, f"Anchor {anchor} 12-port", 4, anchor=anchor))  # fmt: skip
    for k, angle in enumerate((0, 30, 90, -45)):
        d.add(Text(15 + k * 22, 55, f"{angle}°", 4, rotate=angle, color="#1f5fd1"))
    d.add(Text(50, 75, "Small 2 mm · µ ± × ⌀ −", 2), Text(50, 85, "Large 6 mm", 6))
    for k, valign in enumerate(("top", "middle", "bottom", "baseline")):  # each on the red line
        x = 4 + k * 24
        d.add(Line(x, 105, x + 18, 105, stroke="#d7263d", width=0.2),
              Text(x, 105, f"{valign}\nline two", 3, anchor="start", valign=valign))  # fmt: skip
    d.add(Text(50, 125, "Rotated\nthree\nlines", 3, rotate=20, line_spacing=1.5))
    return d.fit(4)


def components() -> Drawing:
    port = Component("port", (Rect(0, 0, 8, 6, fill="#fcfcfb", stroke="#000"),
                              Circle(4, 3, 2, fill="#0b0b0b")))  # fmt: skip
    panel = Group(tuple(Use(port, translate(4 + i * 10, 4), meta=Meta.of(f"P{i}", "port"))
                        for i in range(6)), title="Panel")  # fmt: skip
    return (
        Drawing()
        .add(
            Rect(0, 0, 66, 14, stroke="#000"),
            panel,
            Group((Rect(0, 0, 66, 14, stroke="#1f5fd1"), panel), translate(80, 40) @ rotate(90)),
            Group((panel,), translate(0, 70) @ scale(-1, 1) @ translate(-66, 0)),
            Group((panel,), translate(0, 90) @ scale(0.5)),
        )
        .fit(3)
    )


def layers() -> Drawing:
    hidden = Layer(visible=False)
    d = Drawing(layers={"equipment": Layer(), "cabling": Layer(), "cabling/labels": hidden,
                        "notes": hidden})  # fmt: skip
    return d.add(
        Rect(0, 0, 40, 20, fill="#d9d6cf", layer="equipment"),
        Line(0, 10, 80, 10, stroke="#e8710a", width=1.0, layer="cabling"),
        Text(60, 6, "Hidden label", 4, layer="cabling/labels"),
        Text(20, 30, "Hidden note", 4, layer="notes"),
        Rect(50, 0, 30, 20, stroke="#000", layer="equipment"),
    ).fit(3)


def earth_rings_and_dims() -> Drawing:
    d = Drawing(font=3.0)
    d.add(Earth(0, 0, 200, 120, holes=((40, 30, 120, 60),)))
    for i, color in enumerate(("#e8710a", "#1f5fd1", "#7d3cb5")):
        d.add(Ring(65 + i * 35, 60, 14, 11, color, edge="#000"))
    d.add(Dim(40, 30, 160, 30, "120", 12), Dim(160, 30, 160, 90, "60", -12, vertical=True))
    return d.fit(5)


def hatched() -> Drawing:
    d = Drawing()
    for i, name in enumerate(("ANSI31", "ANSI37", "EARTH", "GRAVEL", "DOTS", "NET")):
        d.styles[name] = Style(fill="#f4f1ea", stroke="#0b0b0b", width=0.35, hatch=Hatch(name))
        d.add(Rect((i % 3) * 40, (i // 3) * 30, 34, 24, style=name))
    d.styles["turned"] = Style(stroke="#1f5fd1", hatch=Hatch("ANSI31", scale=2, angle=90, color=5))
    corners = ((128, 32), (152, 30), (150, 54), (126, 50))
    return d.add(Circle(140, 12, 12, style="turned"), Polygon(corners, style="ANSI37")).fit(3)


def line_types() -> Drawing:
    """Each named line type, straight, along a curve and round an arc, at two widths."""
    d = Drawing()
    for i, name in enumerate(linetypes()):
        d.styles[name] = Style(stroke="#0b0b0b", width=0.5, linetype=name)
        y = 6 + i * 6
        d.add(Text(0, y, name, 2.5, anchor="start"), Line(26, y, 110, y, style=name))
    d.styles["wide"] = Style(stroke="#1f5fd1", width=1.0, linetype="CENTER")
    wave = tuple((120 + x, 20 + 12 * math.sin(x / 8)) for x in range(0, 60, 2))
    return d.add(Polyline(wave, style="wide"), Arc(150, 45, 16, 0, 270, style="PHANTOM")).fit(3)


def themed() -> Drawing:
    d = shapes()
    d.styles["wall"] = Style(fill="#2b2b2b", stroke="#fcfcfb", width=0.5)
    return d


def charts() -> Drawing:
    racks = Axis("Racks", lo=0)
    bars = BarChart(("A", "B", "C"), [Series("2025", (3, 5, 2)), Series("2026", (4, 6, 1))],
                    stacked=True, value_axis=racks, title="Racks by hall")  # fmt: skip
    line = LineChart((1, 2, 4, 8), (Series("Leaves", (2, 4, 8, 16)),
                                    Series("Spines", (1, 2, 4, 8), dash=True)),
                     x_axis=Axis("SUs"), y_axis=Axis("Switches", lo=0), markers=True)  # fmt: skip
    return Drawing().add(bars.group(0, 0), line.group(130, 0)).fit(3)


def network() -> Drawing:
    g = nx.Graph()
    for s in range(2):
        g.add_node(f"spine{s + 1}", tier=0)
    for leaf in range(4):
        g.add_node(f"leaf{leaf + 1}", tier=1)
        for s in range(2):
            g.add_edge(f"spine{s + 1}", f"leaf{leaf + 1}")
    return topology(g, title="Leaf and spine")


def sheet() -> Drawing:
    plan = Drawing().add(Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
                         Text(9600, 6600, "Data hall 1", 400))  # fmt: skip
    project = Project("Example data center", "P-001", firm="Example Design Group",
                      date="2026-12-10", drawn="CDG", checked="EL")  # fmt: skip
    ss = SheetSet(project, [], "ARCH D", [Revision("A", "2026-12-01", note="Issued for review")])
    box = ss.split(notes=True)[0]
    ss.sheets.append(Sheet("T-101", "Floor plan", [View(plan, box, "1:50", "Floor plan", "1")],
                           notes=["Dimensions are in millimeters."]))  # fmt: skip
    return ss.pages()[-1]


def revision_diff() -> Drawing:
    def box(x, title, fill="#d9d6cf"):
        return Group((Rect(x, 0, 60, 40, fill=fill, stroke="#000"), Text(x + 30, 20, title, 6)),
                     title=title)  # fmt: skip

    old = Drawing().add(box(0, "A"), box(100, "B"), box(200, "C"))
    new = Drawing().add(box(0, "A"), box(100, "B", "#e8710a"), box(300, "D"))
    return compare(old, new).drawing()


CASES = {f.__name__: f for f in (shapes, text, components, layers, earth_rings_and_dims, hatched,
                                 line_types, themed, charts, network, sheet,
                                 revision_diff)}  # fmt: skip


def draw(case: str) -> Image.Image:
    data = draw_png.png_file(CASES[case](), width_px=WIDTH_PX, dpi=96)
    return Image.open(io.BytesIO(data)).convert("RGB")


def changed_share(a: Image.Image, b: Image.Image) -> float:
    worst = ImageChops.difference(a, b).convert("RGB").split()
    mask = ImageChops.lighter(ImageChops.lighter(worst[0], worst[1]), worst[2])
    hist = mask.histogram()
    return sum(hist[LEVEL + 1 :]) / (a.width * a.height)


@pytest.mark.parametrize("case", list(CASES))
def test_drawings_look_as_they_did(case, tmp_path):
    img = draw(case)
    golden = GOLDEN / f"{case}.png"
    if UPDATE:
        GOLDEN.mkdir(exist_ok=True)
        img.save(golden, optimize=True)
        pytest.skip(f"Wrote {golden.name}.")
    assert golden.exists(), (f"No golden image for {case!r}; make it with "
                             "ICTDESIGNTOOLS_UPDATE_GOLDEN=1.")  # fmt: skip
    want = Image.open(golden).convert("RGB")
    if want.size != img.size:
        img.save(tmp_path / f"{case}.png")
        pytest.fail(f"{case} is {img.size}, its golden image {want.size}; drawn: "
                    f"{tmp_path / f'{case}.png'}")  # fmt: skip
    share = changed_share(want, img)
    if share > TOLERANCE:
        drawn, overlay = tmp_path / f"{case}.png", tmp_path / f"{case}-overlay.png"
        img.save(drawn)
        raster_overlay(want, img).save(overlay)
        pytest.fail(f"{case}: {share:.2%} of pixels changed (at most {TOLERANCE:.2%}). "
                    f"Drawn: {drawn}; overlay: {overlay}")  # fmt: skip


def test_the_comparison_notices_a_small_change(monkeypatch):
    # A guard on the guard: a 2 mm move of one shape must fail the tolerance.
    a = draw("shapes")
    moved = shapes()
    moved.items[3] = Circle(83, 15, 10, fill="#ffffff", stroke="#d7263d", width=1.0)
    monkeypatch.setitem(CASES, "moved", lambda: moved)
    b = draw("moved")
    assert a.size == b.size and changed_share(a, b) > TOLERANCE


def test_every_golden_image_has_a_case():
    assert {p.stem for p in GOLDEN.glob("*.png")} <= set(CASES)
