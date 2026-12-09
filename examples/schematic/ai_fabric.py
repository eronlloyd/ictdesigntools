"""GPU cluster compute fabrics after NVIDIA's DGX SuperPOD reference architectures, every
generation from DGX H100 to Vera Rubin NVL72, with the fiber they light, drawn, scheduled and
compared.

    python examples/schematic/ai_fabric.py [out_dir]

Writes ``b200-fabric.svg`` (127 DGX B200 at 400G NDR in four scalable units),
``b200-fiber-runs.svg`` (its fiber, rack by rack), ``b300-fabric.svg`` (576 DGX B300 at 800G
XDR in eight), ``gb200-fabric.svg`` (two SUs of GB200 NVL72 in three tiers),
``vera-rubin-fabric.svg`` (four SUs of Vera Rubin NVL72 on two planes) and
``superpod-generations.svg`` (every generation at four SUs, side by side) and
``fiber-per-gpu.svg`` (the fiber and scale-out bandwidth each GPU takes, by generation, AMD
Helios included), and PDFs of them when ``ictdesigntools[pdf]`` is installed.

The switch and cable counts match NVIDIA's published tables, which ``tests/test_rail.py``
checks. The rack placement and the XDR optics' fibers are assumptions (see
``data/optics.toml``), and two generations are provisional (``data/superpods.toml``).
"""

import sys
from pathlib import Path

from ictdesigntools.draw import MUTED, Drawing, Text
from ictdesigntools.draw.chart import Axis, BarChart, Series
from ictdesigntools.draw.svg import svg_file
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


PALE = "#b9d6f6"  # the first chart hue, paler: provisional generations


def per_gpu(sus: int = 4) -> list[tuple[str, float, float, int, bool]]:
    """Each generation's lit fibers and scale-out Tb/s per GPU at ``sus`` SUs, its tiers and
    whether it is provisional, in the order of ``data/superpods.toml``."""
    out = []
    for slug, row in superpods().items():
        c = fabric_counts(superpod(slug, sus))
        gpus = c.nodes * row["gpus_per_node"]
        tbps = row["rails"] * row["gbps"] * row.get("planes", 1) / row["gpus_per_node"] / 1000
        name = row["name"].removeprefix("DGX SuperPOD with ").replace(" (provisional)", "*")
        out.append((name, c.lit_fibers / gpus, tbps, row.get("tiers", 2), "*" in name))
    return out


def density(sus: int = 4) -> Drawing:
    """Lit fibers and scale-out bandwidth per GPU, by generation: two bar charts side by side
    (two measures, two scales), provisional rows pale."""
    rows = per_gpu(sus)
    names = [r[0] for r in rows]
    pale = [PALE if r[4] else None for r in rows]
    note = ("* Provisional: no published table to check against (#190, #191). NDR and XDR SR4 "
            "light 8 fibers a link, 800GBASE-DR8 16.")  # fmt: skip
    common = {"across": True, "value_labels": True, "width_mm": 105.0, "height_mm": 90.0}
    fibers = BarChart(names, [Series("Lit fibers per GPU", [r[1] for r in rows], colors=pale,
                                     labels=[f"{r[1]:.0f} ({r[3]} tiers)" for r in rows])],
                      title=f"Lit fibers per GPU at {sus} SUs",
                      value_axis=Axis("Lit fibers per GPU"), **common)  # fmt: skip
    tbps = BarChart(names, [Series("Scale-out Tb/s per GPU", [r[2] for r in rows], colors=pale)],
                    title="Scale-out bandwidth per GPU", value_axis=Axis("Tb/s per GPU"),
                    **common)  # fmt: skip
    d = Drawing(title=f"Scale-out fiber per GPU, by generation, at {sus} SUs",
                layers=fibers.layers())  # fmt: skip
    d.add(fibers.group(0, 0), tbps.group(115, 0),
          Text(0, 94, note, 2.25, color=MUTED, anchor="start", layer="notes"))  # fmt: skip
    return d.fit(4)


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
    out = {f"{stem}.svg": d.drawing() for stem, d in schematics().items()}
    out["fiber-per-gpu.svg"] = density()
    return out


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
    (out / "fiber-per-gpu.svg").write_bytes(svg_file(density()))
    print(f"Wrote {out / 'fiber-per-gpu.svg'}")
    try:
        from ictdesigntools.draw.pdf import pdf_file

        (out / "fiber-per-gpu.pdf").write_bytes(pdf_file(density()))
        print(f"Wrote {out / 'fiber-per-gpu.pdf'}")
    except ImportError as e:
        print(f"PDF output needs an extra: {e}")
