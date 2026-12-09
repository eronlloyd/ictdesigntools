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

from ictdesigntools.draw import Drawing, Line, Rect, Text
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


BLUE, PALE, INK, MUTED, GRID = "#257de0", "#b9d6f6", "#191919", "#666666", "#e7e7e7"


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
    """Lit fibers and scale-out bandwidth per GPU, by generation: two bar charts side by side,
    provisional rows pale."""
    rows = per_gpu(sus)
    d = Drawing(title=f"Scale-out fiber per GPU, by generation, at {sus} SUs")
    rh, w, x1, x2 = 8.0, 80.0, 0.0, 112.0
    panels = ((x1, 160.0, (0, 40, 80, 120, 160), "Lit fibers per GPU"),
              (x2, 2.4, (0, 0.8, 1.6, 2.4), "Scale-out Tb/s per GPU"))  # fmt: skip
    bottom = rh * len(rows)
    for x0, top, ticks, title in panels:
        d.add(Text(x0, -5, title, 3.4, color=INK, anchor="start"))
        for t in ticks:
            x = x0 + w * t / top
            d.add(Line(x, -2, x, bottom, color=GRID, width=0.2))
            d.add(Text(x, bottom + 4.5, f"{t:g}", 2.8, color=MUTED))
    for i, (name, fibers, tbps, tiers, provisional) in enumerate(rows):
        y = i * rh + 1.5
        d.add(Text(-3, y + 3.4, name, 3.0, color=INK, anchor="end"))
        fill = PALE if provisional else BLUE
        for (x0, top, _, _), value, text in zip(
            panels, (fibers, tbps), (f"{fibers:.0f} ({tiers} tiers)", f"{tbps:g}"), strict=True
        ):
            bar = w * value / top
            d.add(Rect(x0, y, bar, rh - 3, fill=fill, stroke=BLUE, width=0.2, rx=1.0))
            d.add(Text(x0 + bar + 1.5, y + 3.4, text, 2.8, color=INK, anchor="start"))
    d.add(Text(-60, bottom + 11, "* Provisional: no published table to check against "
               "(#190, #191). NDR and XDR SR4 light 8 fibers a link, 800GBASE-DR8 16.",
               2.8, color=MUTED, anchor="start"))  # fmt: skip
    return d.fit(6)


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
