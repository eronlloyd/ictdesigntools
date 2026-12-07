"""Draw the tutorial's channel: two switches joined by LC duplex OS2 cords and a 1.2 km
permanent link through two patch panels, with its loss budget at 1310 nm.

    python examples/channel/draw_channel.py [channel.svg]

The same channel as ``docs/intro/tutorial01.md``; the drawing is the tutorial's image.
"""

import sys
from dataclasses import replace
from pathlib import Path

from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.channels import Channel, Equipment, Part, channel_drawing
from ictdesigntools.draw import Drawing, svg_file


def channel() -> Channel:
    cord = assembly("lc-lc-duplex-os2-3m")
    link = replace(cord, name="Permanent link, OS2, 1.2 km", length=1200)
    return Channel((
        Equipment("Switch A", "lc", ports=2),
        cord,
        Part("lc-adapter", panel="1MC.AA01-40"),
        link,
        Part("lc-adapter", panel="2TR.AB01-40"),
        cord,
        Equipment("Switch B", "lc", ports=2),
    ), name="Building 1 to building 2")  # fmt: skip


def drawing() -> Drawing:
    return channel_drawing(channel(), wavelength_nm=1310)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "channel.svg")
    out.write_bytes(svg_file(drawing()))
    print(f"Wrote {out}")
