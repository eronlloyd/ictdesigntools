"""Splice diagrams for the splice diagram feature post: two closures on a feeder, drawn as
sheets to the Splice.me proposal for a splice diagram standard, a bedsheet of both, and a PDF.

    python examples/blog/splice_diagrams.py [out_dir]

Writes ``splice-sheet.svg`` (closure SC-12 on its own), ``splice-bedsheet.svg`` (both
closures on a grid of Letter pages) and ``splice-diagrams.pdf`` (the bedsheet's pages at 1:1,
which needs ``ictdesigntools[pdf]``).
"""

import sys
from pathlib import Path

from ictdesigntools.cabling.splices import (
    FiberCable,
    SplicePlan,
    Splitter,
    bedsheet,
    splice_diagram,
)
from ictdesigntools.draw import Drawing, svg_file


def sc12() -> SplicePlan:
    """Closure SC-12: the 24-fiber feeder F1 continues as F2 on its first twelve fibers, and
    fiber 13 feeds a 1×8 splitter whose outputs serve the distribution cable D1."""
    f1, d1 = FiberCable("F1", 24), FiberCable("D1", 12)
    f2, sp1 = FiberCable("F2", 24), Splitter("SP1", 8)
    plan = SplicePlan([f1, d1], [f2, sp1], name="SC-12 splice closure")
    plan.join(f1, 1, f2, 1, count=12)
    plan.join(f1, 13, sp1, sp1.input())
    plan.join(d1, 1, sp1, sp1.output(1), count=8)
    return plan


def sc13() -> SplicePlan:
    """Closure SC-13, downstream on F2: six fibers to each of two distribution cables."""
    f2, d2, d3 = FiberCable("F2", 24), FiberCable("D2", 12), FiberCable("D3", 12)
    plan = SplicePlan([f2], [d2, d3], name="SC-13 splice closure")
    plan.join(f2, 1, d2, 1, count=6)
    plan.join(f2, 7, d3, 1, count=6)
    return plan


def network() -> Drawing:
    """Both closures on one bedsheet, SC-12 first: it is nearer the central office."""
    return bedsheet([sc12(), sc13()], page="Letter", title="Feeder F1: splice diagrams")


def drawings() -> dict[str, Drawing]:
    """The post's images, by file name."""
    return {"splice-sheet.svg": splice_diagram(sc12()), "splice-bedsheet.svg": network()}


def pdf() -> bytes:
    """The bedsheet as a PDF, at 1:1."""
    from ictdesigntools.draw.pdf import pdf_pages

    return pdf_pages([network()], title="Feeder F1: splice diagrams")


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
    try:
        (out / "splice-diagrams.pdf").write_bytes(pdf())
        print(f"Wrote {out / 'splice-diagrams.pdf'}")
    except ImportError as exc:
        print(f"Skipped the PDF: {exc}")
