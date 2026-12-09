"""GPU cluster compute fabrics after NVIDIA's DGX SuperPOD reference architectures, every
generation from DGX H100 to Vera Rubin NVL72, with the fiber they light, drawn, scheduled and
compared.

    python examples/schematic/ai_fabric.py [out_dir]

Writes ``b200-fabric.svg`` (127 DGX B200 at 400G NDR in four scalable units),
``b200-fiber-runs.svg`` (its fiber, rack by rack), ``b300-fabric.svg`` (576 DGX B300 at 800G
XDR in eight), ``gb200-fabric.svg`` (two SUs of GB200 NVL72 in three tiers),
``vera-rubin-fabric.svg`` (four SUs of Vera Rubin NVL72 on two planes) and
``superpod-generations.svg`` (every generation at four SUs, side by side), and PDFs of them
when ``ictdesigntools[pdf]`` is installed.

The switch and cable counts match NVIDIA's published tables, which ``tests/test_rail.py``
checks. The rack placement and the XDR optics' fibers are assumptions (see
``data/optics.toml``), and two generations are provisional (``data/superpods.toml``).
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.network.rail import by_su, fabric_counts, superpod, superpods
from ictdesigntools.network.topology import Topology, fiber_runs, group
from ictdesigntools.schematic import Label, Schematic
from ictdesigntools.schematic.models import from_fiber_runs, from_topology

NOTES = [
    "After NVIDIA's DGX SuperPOD reference architecture: switch and cable counts as it "
    "publishes them; rack placement and optics as data/optics.toml states.",
    "Fibers lit: transmit and receive, 8 per 4-lane port; each port's MPO-12 holds 12.",
]


def fabric(t: Topology):
    d = from_topology(group(t, by_su))
    d.legend()
    d.notes(NOTES)
    return d


def runs():
    """The DGX B200 fabric's fiber, rack to rack."""
    t = superpod("dgx-b200", nodes=127)
    return from_fiber_runs(fiber_runs(t), "DGX B200 SuperPOD fiber, rack to rack")


def generations(sus: int = 4):
    """Every generation's compute fabric at ``sus`` SUs: GPUs, switches, cables, transceivers
    and fiber, and the fiber each GPU takes."""
    d = Schematic(f"DGX SuperPOD compute fabrics at {sus} SUs")
    heads = ("Generation", "GPUs", "Leaves", "Spines", "Cores", "Cables", "Transceivers",
             "Fibers lit", "Strands", "Fibers per GPU")  # fmt: skip
    xs = (0, 62, 76, 90, 104, 118, 136, 158, 178, 198)
    for x, text in zip(xs, heads, strict=True):
        d += Label(text, align="start", size_mm=2.2).at((x, 0.0))
    y = 5.0
    for slug, row in superpods().items():
        c = fabric_counts(superpod(slug, sus))
        gpus = c.nodes * row["gpus_per_node"]
        cables = c.node_links + c.spine_links + c.core_links
        cols = (row["name"].removeprefix("DGX SuperPOD with "), f"{gpus:,}", f"{c.leaves:,}",
                f"{c.spines:,}", f"{c.cores:,}" if c.cores else "", f"{cables:,}",
                f"{c.modules:,}", f"{c.lit_fibers:,}", f"{c.strands:,}",
                f"{c.lit_fibers / gpus:.1f}")  # fmt: skip
        for x, text in zip(xs, cols, strict=True):
            if text:
                d += Label(text, align="start", size_mm=2.0).at((x, y))
        y += 3.8
    d.notes([
        *NOTES,
        "Provisional rows have no published table to check against (#190). Transceivers "
        "count twin-port modules, two ports each, in nodes and switches.",
    ])  # fmt: skip
    return d


def schematics() -> dict[str, Schematic]:
    return {
        "b200-fabric": fabric(superpod("dgx-b200", nodes=127)),
        "b200-fiber-runs": runs(),
        "b300-fabric": fabric(superpod("dgx-b300-xdr", 8)),
        "gb200-fabric": fabric(superpod("dgx-gb200", 2)),
        "vera-rubin-fabric": fabric(superpod("dgx-vera-rubin-nvl72", 4)),
        "superpod-generations": generations(),
    }


def drawings() -> dict[str, Drawing]:
    return {f"{stem}.svg": d.drawing() for stem, d in schematics().items()}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for slug in superpods():
        print(slug, fabric_counts(superpod(slug, 4)))
    for stem, d in schematics().items():
        for ext in (".svg", ".pdf"):
            try:
                print(f"Wrote {d.save(out / (stem + ext))}")
            except ImportError as e:
                print(f"{ext[1:].upper()} output needs an extra: {e}")
