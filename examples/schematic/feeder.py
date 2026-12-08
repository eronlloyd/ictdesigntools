"""The diagram the "Draw a single line diagram" how-to builds: a utility feed through a main
breaker and a transformer to a panelboard, a branch breaker and a rack PDU on each of two
taps, a meter of our own on the feed, and the copper link between the PDUs, routed.

    python examples/schematic/feeder.py [out_dir]

Writes ``feeder.svg``.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Circle, Drawing, svg_file
from ictdesigntools.schematic import (
    Breaker,
    Context,
    Element2Term,
    Panelboard,
    RackPDU,
    Schematic,
    Transformer,
    Utility,
)


class Meter(Element2Term):
    """A revenue meter: a circle on the line. Text drawn in a symbol would turn with it, so
    the name goes in a label, which stays upright."""

    kind = "meter"
    default_layer = "power"
    symbol_mm = 6.0

    def symbol(self, ctx: Context) -> list:
        return [Circle(0, 0, 3.0, style="wire"), Circle(0, 0, 0.6, style="dot")]


def feeder() -> Schematic:
    d = Schematic("Feeder to PP-1")
    d += Utility("Utility").down()
    d += Meter(id="m-1").length(14).label("Meter")
    d += Breaker().length(14).label("400 A")
    d += Transformer().length(16).label("480–208Y/120 V")
    d += (pp := Panelboard("PP-1", taps=2))
    pdus = []
    for i in (1, 2):
        d += Breaker().down().at(pp.anchors[f"tap{i}"]).length(12).label("20 A")
        d += (pdu := RackPDU(f"PDU-{i}"))
        pdus.append(pdu)
    d.route(pdus[0].south, pdus[1].south, "cat6a")  # the PDUs' network link
    return d


def drawings() -> dict[str, Drawing]:
    return {"feeder.svg": feeder().drawing()}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
