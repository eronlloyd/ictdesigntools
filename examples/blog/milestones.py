"""Draw the images in the milestone posts on the docs blog, from the same values the posts use.

    python examples/blog/milestones.py [out_dir]

Writes ``conduit-fill.svg`` (0.1: a conduit too small for its cables and the size that
passes), ``pull-tension.svg`` (0.2: tension along a duct run, pulled each way),
``patch-panel.svg`` (0.3: a part drawn once and placed many times) and ``breakout.svg``
(0.4: a cable assembly drawn from the catalog).
"""

import sys
from pathlib import Path

from ictdesigntools.cabling.assemblies import assembly, assembly_drawing
from ictdesigntools.cabling.cables import CableLine
from ictdesigntools.draw import (
    Circle,
    Component,
    Dim,
    Drawing,
    Line,
    Polyline,
    Rect,
    Style,
    Text,
    Use,
    svg_file,
    translate,
)
from ictdesigntools.geometry.packing import CircleContainer, pack
from ictdesigntools.pathways import conduit, pull

INK, MUTED, GRID = "#1f2933", "#616e7c", "#d9dee3"
BLUE, ORANGE, YELLOW = "#2f6fb0", "#d9822b", "#e3b505"


# --- 0.1: conduit fill ---------------------------------------------------------------------


def cables() -> list[CableLine]:
    """Twelve Category 6A cables and two outside plant fiber cables, as in the 0.1 post."""
    return [CableLine.of("cat6a", 12), CableLine.of("fiber-osp", 2)]


def conduit_fill() -> Drawing:
    """The cables packed in 1-1/2 and 2 EMT: the first is over the NEC limit, the second
    passes."""
    lines = cables()
    colors = [BLUE, YELLOW]
    d = Drawing(title="Conduit fill: 12 Cat 6A and 2 OSP fiber cables in EMT")
    x = 0.0
    for size in (41, 53):
        fill = conduit.calculate("emt", size, lines)
        r = fill.bore_mm / 2
        radii = tuple((ln.od_mm / 2, i) for i, ln in enumerate(lines) for _ in range(ln.count))
        placed, _ = pack(CircleContainer(r), radii)
        cx = x + r
        d.add(Circle(cx, 0, r + 1.5, fill="#eef1f4", stroke=INK, width=0.6))
        d.add(Circle(cx, 0, r, fill="#ffffff", stroke=INK, width=0.3))
        for px, py, pr, i in placed:
            d.add(Circle(cx + px, py, pr, fill=colors[i], stroke=INK, width=0.2))
        verdict = "passes" if fill.passes else "over the limit"
        color = INK if fill.passes else ORANGE
        d.add(Text(cx, r + 9, f"{fill.trade_size} {fill.conduit_label}", 4.5, color=INK))
        d.add(Text(cx, r + 15, f"{fill.fill_pct:.1f}% of {fill.limit_pct:.0f}%: {verdict}", 3.5,
                   color=color))  # fmt: skip
        x += 2 * r + 25
    for i, line in enumerate(lines):
        y = -50 + 7 * i
        d.add(Circle(4, y, 2.4, fill=colors[i], stroke=INK, width=0.2))
        d.add(Text(9, y + 1.1, f"{line.count} × {line.label}, {line.od_mm:g} mm OD", 3.2,
                   color=INK, anchor="start"))  # fmt: skip
    return d.fit(6)


# --- 0.2: pulling tension along a run --------------------------------------------------------


def run() -> pull.Run:
    """120 m, a 90° sweep of 0.3 m radius, 80 m, another sweep and 40 m, as in the 0.2 post."""
    return pull.Run((
        pull.Section.straight(120),
        pull.Section.bend(90, radius_m=0.3),
        pull.Section.straight(80),
        pull.Section.bend(90, radius_m=0.3),
        pull.Section.straight(40),
    ))  # fmt: skip


def pull_tension() -> Drawing:
    """Tension along the run, fed in at each end, with the two sweeps marked."""
    r = run()
    p = pull.pull("Fiber", [CableLine.of("fiber-osp", 1)], 27.0, r)
    w, h = 160.0, 80.0
    length = r.length_m
    top_n = 20.0 * (int(max(p.forward_tension_n, p.backward_tension_n) // 20) + 1)
    d = Drawing(title="Pulling tension along a 240 m duct run, pulled each way")

    def xy(m: float, n: float) -> tuple[float, float]:
        return (m / length * w, h - n / top_n * h)

    for n in range(0, int(top_n) + 1, 20):
        y = xy(0, n)[1]
        d.add(Line(0, y, w, y, stroke=GRID, width=0.2))
        d.add(Text(-2, y + 1.2, f"{n}", 3.2, color=MUTED, anchor="end"))
    for m in range(0, int(length) + 1, 40):
        x = xy(m, 0)[0]
        d.add(Text(x, h + 5, f"{m}", 3.2, color=MUTED))
    d.add(Line(0, h, w, h, stroke=INK, width=0.3), Line(0, 0, 0, h, stroke=INK, width=0.3))
    d.add(Text(w / 2, h + 11, "Distance from end A (m)", 3.5, color=INK))
    d.add(Text(-12, h / 2, "Tension (N)", 3.5, color=INK, rotate=90))

    def profile(steps, forward: bool) -> list[tuple[float, float]]:
        at, points = 0.0, [xy(0 if forward else length, 0)]
        for st in steps:
            at += 0 if st.section.kind == pull.BEND else st.section.length_m
            points.append(xy(at if forward else length - at, st.tension_n))
        return points

    for steps, forward, color, label in ((p.forward, True, BLUE, "Fed in at A"),
                                         (p.backward, False, ORANGE, "Fed in at B")):  # fmt: skip
        pts = profile(steps, forward)
        d.add(Polyline(tuple(pts), stroke=color, width=0.8))
        lx, ly = pts[-1]
        d.add(Text(lx + (-2 if forward else 2), ly - 3, f"{label}: {steps[-1].tension_n:.0f} N",
                   3.4, color=color, anchor="end" if forward else "start"))  # fmt: skip
    for at in (120, 200):
        x = xy(at, 0)[0]
        d.add(Line(x, 0, x, h, stroke=MUTED, width=0.25, dash=True))
        d.add(Text(x + 1.5, h - 3, "90° sweep", 3.0, color=MUTED, anchor="start"))
    return d.fit(8)


# --- 0.3: the drawing engine -----------------------------------------------------------------


# --8<-- [start:panel]
def patch_panel(ports: int = 24) -> Drawing:
    """A 1U, 24-port patch panel: the port is a component drawn once and placed 24 times."""
    d = Drawing(title="24-port patch panel, 1U")
    d.styles["panel"] = Style(fill="#e4e7eb", stroke="#1f2933", width=0.4)
    d.styles["jack"] = Style(fill="#1f2933", stroke="#1f2933", width=0.2)
    port = Component("rj45", (Rect(0, 0, 11.7, 9.5, rx=0.8, style="jack"),
                              Rect(3.9, 7.6, 3.9, 1.9, fill="#e4e7eb")))  # fmt: skip
    d.add(Rect(0, 0, 482.6, 44.45, rx=1.5, style="panel"))
    for x in (7.9, 474.7):  # mounting slots on the ears
        d.add(Rect(x - 3.5, 22.2 - 3.2, 7, 6.4, rx=3.2, fill="#ffffff", stroke="#1f2933"))
    for i in range(ports):
        col, row = i % 12, i // 12
        x = 144.2 + col * 15.5 + (col // 6) * 12
        y = 8 + row * 17
        d.add(Use(port, translate(x, y)))
        d.add(Text(x + 5.85, y + 13.6, str(i + 1), 3.0))
    d.add(Dim(0, 44.45, 482.6, 44.45, "482.6", offset=-8))
    return d.fit(4)


# --8<-- [end:panel]


# --- 0.4: connections ------------------------------------------------------------------------


def breakout() -> Drawing:
    """The catalog's MPO-8 to LC breakout, drawn with detailed plugs."""
    return assembly_drawing(assembly("mpo8-lc-breakout-os2-5m"))


def drawings() -> dict[str, Drawing]:
    """Every image in the milestone posts, by file name."""
    return {
        "conduit-fill.svg": conduit_fill(),
        "pull-tension.svg": pull_tension(),
        "patch-panel.svg": patch_panel(),
        "breakout.svg": breakout(),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
