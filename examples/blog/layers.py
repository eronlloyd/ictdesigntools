"""Layers for the drawing layers feature post: the data hall of examples/floor/hall_views.py,
its plan with every layer on and with only what a cabling crew needs, and a PDF of the plan,
an elevation and a section whose layers a viewer can switch.

    python examples/blog/layers.py [out_dir]

Writes ``layers-plan.svg``, ``layers-cabling.svg`` and ``hall-layers.pdf`` (at 1:100, which
needs ``ictdesigntools[pdf]``). Open the SVGs in Inkscape to see the same layers there.
"""

import sys
from dataclasses import replace
from pathlib import Path

from ictdesigntools.draw import Drawing, svg_file

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "floor"))
import data_hall
import hall_views


def hide(d: Drawing, *names: str) -> Drawing:
    """A copy of ``d`` with the named layers hidden (and still in the file)."""
    layers = {n: d.layer(n) for n in dict.fromkeys([*d.layers, *names])}
    for n in names:
        layers[n] = replace(layers[n], visible=False)
    return replace(d, layers=layers)


def drawings() -> dict[str, Drawing]:
    plan = hall_views.drawings()["hall-plan.svg"]
    return {
        "layers-plan.svg": plan,
        "layers-cabling.svg": hide(plan, "grid", "spaces", "dimensions", "notes", "power"),
    }


def pdf() -> bytes:
    """The plan, row B's front and section A–A at 1:100, sharing one set of layer switches."""
    from ictdesigntools.draw.pdf import pdf_pages

    views = hall_views.drawings()
    pages = [views[n] for n in ("hall-plan.svg", "row-b-front.svg", "section-a.svg")]
    return pdf_pages([data_hall._scaled(d, 100) for d in pages], title="Data hall 1 · layers")


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
    try:
        (out / "hall-layers.pdf").write_bytes(pdf())
        print(f"Wrote {out / 'hall-layers.pdf'}")
    except ImportError:
        print("PDF output needs ictdesigntools[pdf]")
