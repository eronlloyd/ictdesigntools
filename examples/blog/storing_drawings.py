"""Stored revisions for the storing drawings feature post: the data hall of
examples/floor/data_hall.py as issued at revision A, and at revision C, where a cabinet of row
C moved to the end of row D (``visual_diff.relocation``), with the change log between them.

    python examples/blog/storing_drawings.py [out_dir]

Writes ``hall-rev-A.json`` (the model as canonical JSON), ``hall-rev-C.svg`` (the drawing,
with the model inside it, naming revision A as its parent) and ``hall-A-to-C.json`` (the
change log). ``draw.diff.compare`` reads the two revisions straight from their files.
"""

import json
import sys
from pathlib import Path

from ictdesigntools.draw.store import Revision, content_hash, dumps, svg_with_model

sys.path.insert(0, str(Path(__file__).resolve().parent))
import visual_diff


def files() -> dict[str, bytes]:
    """The two stored revisions and the change log between them, as bytes."""
    diff = visual_diff.relocation()
    rev_a = Revision("A", issued="2026-12-01", by="EL", note="Issued for construction")
    rev_c = Revision("C", issued="2026-12-09", by="EL", note="Cabinet moved to the end of row D",
                     parent=content_hash(diff.old))  # fmt: skip
    return {
        "hall-rev-A.json": (dumps(diff.old, rev_a, indent=1) + "\n").encode(),
        "hall-rev-C.svg": svg_with_model(diff.new, rev_c),
        "hall-A-to-C.json": (json.dumps(diff.log(), indent=1, ensure_ascii=False) + "\n").encode(),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, data in files().items():
        (out / name).write_bytes(data)
        print(out / name)
