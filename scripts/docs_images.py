"""Regenerate every image in the docs, and the PDFs they link to, from the example scripts, so
they never drift from the library.

    python scripts/docs_images.py           # write the images
    python scripts/docs_images.py --check   # exit 1 if any image is out of date

Each image comes from a function in ``examples/`` (or, for the catalog guide's spec sheet,
the same SKUs the guide reads), so the scripts double as starting points for your own work.
"""

import argparse
import importlib.util
import sys
from pathlib import Path

from ictdesigntools.cabling import catalog
from ictdesigntools.draw import Drawing, svg_file

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"

GUIDE_SKUS = """
[catalog]
title = "Single-mode assemblies"
company = "Example Cabling Co."
date = "2026-12-06"

[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"

[[sku]]
part_number = "2LCU-2LCU-OS2-1.2KM-B"
name = "Permanent link, OS2, 1.2 km"

[[sku]]
a = "mpo"
a_polish = "apc"
a_pins = "pinned"
b = "lc"
b_polish = "upc"
type = "smf-os2"
fibers = 8
length = 5
leg_length_m = 0.5
"""  # as in docs/howto/catalog.md


def example(path: str):
    """Import an example script as a module."""
    file = EXAMPLES / path
    spec = importlib.util.spec_from_file_location(file.stem, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def images() -> dict[Path, Drawing]:
    cat = catalog.read(GUIDE_SKUS)
    out = {
        ROOT / "docs/intro/images/channel.svg": example("channel/draw_channel.py").drawing(),
        ROOT / "docs/howto/images/spec-sheet.svg": catalog.spec_sheet(cat.assemblies[2], cat,
                                                                         sheet="3 of 4"),
    }  # fmt: skip
    for name, d in example("floor/data_hall.py").drawings().items():
        out[ROOT / "docs/howto/images" / name] = d
    views = example("floor/hall_views.py").drawings()
    for name in ("hall-plan.svg", "row-b-front.svg", "section-a.svg", "section-b.svg",
                 "section-checks.svg"):  # fmt: skip
        out[ROOT / "docs/howto/images" / name] = views[name]
    out[ROOT / "docs/howto/images/backbone-riser.svg"] = example(
        "schematic/backbone.py"
    ).drawings()["backbone-riser.svg"]
    for name, d in example("schematic/ai_fabric.py").drawings().items():
        out[ROOT / "docs/howto/images" / name] = d
    for name, d in example("planning/size_hall.py").drawings().items():
        out[ROOT / "docs/howto/images" / name] = d
    for name, d in example("charts/charts.py").drawings().items():
        out[ROOT / "docs/howto/images" / name] = d
    for name, d in example("schematic/crossconnect.py").drawings().items():
        out[ROOT / "docs/howto/images" / name] = d
    for name, d in example("schematic/network.py").drawings().items():
        out[ROOT / "docs/howto/images" / name] = d
    out[ROOT / "docs/howto/images/bonding-riser.svg"] = example("schematic/bonding.py").drawings()[
        "bonding-riser.svg"
    ]
    out[ROOT / "docs/howto/images/feeder.svg"] = example("schematic/feeder.py").drawings()[
        "feeder.svg"
    ]
    for name, d in example("schematic/gallery.py").drawings().items():
        out[ROOT / "docs/topics/images" / name] = d
    for script in ("single_line", "from_models", "class3"):
        for name, d in example(f"schematic/{script}.py").drawings().items():
            out[ROOT / "docs/blog/images" / name] = d
    for script in ("milestones", "assemblies", "splice_diagrams", "drawing_engine", "layers",
                   "visual_diff", "trace"):  # fmt: skip
        for name, d in example(f"blog/{script}.py").drawings().items():
            out[ROOT / "docs/blog/images" / name] = d
    for name, d in example("sheets/h100_su.py").drawings().items():
        out[ROOT / "docs/blog/images" / name] = d
    return out


def files() -> dict[Path, bytes]:
    """Every image as SVG, and the PDFs the docs link to. PDFs are written with ReportLab's
    invariant mode (a fixed date and document id), so the same drawing gives the same bytes."""
    from reportlab import rl_config

    out = {path: svg_file(d) for path, d in images().items()}
    rl_config.invariant = 1
    try:
        out[ROOT / "docs/blog/files/splice-diagrams.pdf"] = example("blog/splice_diagrams.py").pdf()
        out[ROOT / "docs/blog/files/hall-layers.pdf"] = example("blog/layers.py").pdf()
        out[ROOT / "docs/blog/files/building-risers.pdf"] = example("schematic/bonding.py").pdf()
        out[ROOT / "docs/blog/files/class3-single-lines.pdf"] = example("schematic/class3.py").pdf()
        for name, data in example("blog/visual_diff.py").pdfs().items():
            out[ROOT / "docs/blog/files" / name] = data
        out[ROOT / "docs/blog/files/h100-su-division-27.pdf"] = example("sheets/h100_su.py").pdf()
        for name, data in example("blog/storing_drawings.py").files().items():
            out[ROOT / "docs/blog/files" / name] = data
        # the planning how-to's case file, offered to download beside its PDFs
        out[ROOT / "docs/blog/files/dc2.case.toml"] = (
            EXAMPLES / "planning/dc2.case.toml"
        ).read_bytes()
    finally:
        rl_config.invariant = 0
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report stale images; write none")
    args = parser.parse_args(argv)
    stale = []
    for path, data in files().items():
        if path.exists() and path.read_bytes() == data:
            continue
        stale.append(path.relative_to(ROOT))
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    verb = "out of date" if args.check else "written"
    for p in stale:
        print(f"{p}: {verb}")
    print(f"{len(stale)} image(s) {verb}.")
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
