"""Draw the cable assemblies in the cable assemblies feature post.

    python examples/blog/assemblies.py [out_dir]

Writes ``duplex-cord.svg`` (an LC duplex OS2 patch cord, detailed), ``mpo-trunk.svg`` (an
MPO-12 OM4 trunk) and ``cord-simple.svg`` (the duplex cord with ``detail="simple"``).
"""

import sys
from pathlib import Path

from ictdesigntools.cabling.assemblies import assembly, assembly_drawing
from ictdesigntools.draw import Drawing, svg_file


def drawings() -> dict[str, Drawing]:
    """The post's images, by file name."""
    cord = assembly("lc-lc-duplex-os2-3m")
    return {
        "duplex-cord.svg": assembly_drawing(cord),
        "mpo-trunk.svg": assembly_drawing(assembly("mpo12-trunk-om4-15m")),
        "cord-simple.svg": assembly_drawing(cord, detail="simple"),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
