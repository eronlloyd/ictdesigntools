"""The path trace for the TRACE introduction post, drawn from the sample TRACE record.

    python examples/blog/trace.py [out_dir]

Writes ``trace-path.svg``: the channel from the leaf switch's first port to the storage
server, through both patch panels and the MPO trunk, from ``docs/blog/files/row-a.trace.json``;
and ``trace-rack-sheet.svg``: the rack sheet of both racks, front and rear, at 1:10.
"""

import sys
from pathlib import Path

from ictdesigntools.cabling import trace
from ictdesigntools.cabling.racksheet import rack_sheet
from ictdesigntools.draw import Drawing, svg_file

RECORD = Path(__file__).resolve().parents[2] / "docs" / "blog" / "files" / "row-a.trace.json"


def drawings() -> dict[str, Drawing]:
    """The post's images, by file name."""
    doc = trace.load(RECORD)
    return {
        "trace-path.svg": doc.path_drawing("LEAF-1 front Eth1"),
        "trace-rack-sheet.svg": rack_sheet(doc, scale="1:10").drawing,
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(out / name)
