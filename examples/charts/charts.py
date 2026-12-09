"""Charts from the library's own numbers: the fiber each GPU takes in every DGX SuperPOD
generation, the switches each one needs by tier, and how lit fiber grows with the number of
scalable units (a parameter sweep).

    python examples/charts/charts.py [out_dir]

Writes ``fiber-per-gpu-chart.svg`` (a bar chart across the page, provisional generations
paler), ``switches-by-tier.svg`` (stacked bars) and ``fiber-by-sus.svg`` (a line chart), and
PDFs of them, with a layer for each series, when ``ictdesigntools[pdf]`` is installed.
"""

import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.draw.chart import Axis, BarChart, LineChart, Series
from ictdesigntools.draw.svg import svg_file
from ictdesigntools.network.rail import fabric_counts, superpod, superpods

PALE = "#b9d6f6"  # the first palette hue, paler: values with no published table behind them
NOTE = "Paler bars are provisional: no published table to check them against."


def short(name: str) -> str:
    return name.removeprefix("DGX SuperPOD with DGX ").replace(" (provisional)", "")


def per_gpu(sus: int = 4) -> BarChart:
    """Lit fibers per GPU at ``sus`` SUs, one bar per generation."""
    names, values, colors, labels = [], [], [], []
    for slug, row in superpods().items():
        c = fabric_counts(superpod(slug, sus))
        fibers = c.lit_fibers / (c.nodes * row["gpus_per_node"])
        names.append(short(row["name"]))
        values.append(round(fibers, 1))
        colors.append(PALE if "provisional" in row["name"] else None)
        labels.append(f"{fibers:.0f} ({row.get('tiers', 2)} tiers)")
    return BarChart(names, [Series("Lit fibers per GPU", values, colors=colors, labels=labels)],
                    title=f"Scale-out fiber per GPU, by generation, at {sus} SUs",
                    value_axis=Axis("Lit fibers per GPU"), across=True, value_labels=True,
                    notes=(NOTE,), height_mm=100)  # fmt: skip


def switches(sus: int = 4) -> BarChart:
    """Leaf, spine and core switches at ``sus`` SUs, stacked by generation."""
    rows = {short(r["name"]): fabric_counts(superpod(slug, sus))
            for slug, r in superpods().items()}  # fmt: skip
    tiers = [Series(tier.title(), [getattr(c, tier) for c in rows.values()])
             for tier in ("leaves", "spines", "cores")]  # fmt: skip
    return BarChart(list(rows), tiers, title=f"Compute fabric switches at {sus} SUs",
                    value_axis=Axis("Switches"), stacked=True, value_labels=True,
                    width_mm=180, height_mm=100)  # fmt: skip


def sweep(sizes=(1, 2, 4, 8, 16)) -> LineChart:
    """Lit fibers against the number of SUs, a line for each NVL72 generation."""
    slugs = [s for s, r in superpods().items() if "NVL72" in r["name"]]
    series = [Series(short(superpods()[s]["name"]),
                     [fabric_counts(superpod(s, n)).lit_fibers / 1000 for n in sizes])
              for s in slugs]  # fmt: skip
    return LineChart(sizes, series, title="Lit fiber as an NVL72 fabric grows",
                     x_axis=Axis("Scalable units", ticks=(0, 4, 8, 12, 16)),
                     y_axis=Axis("Lit fibers (thousands)", lo=0), end_labels=True)  # fmt: skip


def drawings() -> dict[str, Drawing]:
    return {
        "fiber-per-gpu-chart.svg": per_gpu().drawing(),
        "switches-by-tier.svg": switches().drawing(),
        "fiber-by-sus.svg": sweep().drawing(),
    }


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, d in drawings().items():
        (out / name).write_bytes(svg_file(d))
        print(f"Wrote {out / name}")
        try:
            from ictdesigntools.draw.pdf import pdf_file

            pdf = out / name.replace(".svg", ".pdf")
            pdf.write_bytes(pdf_file(d))
            print(f"Wrote {pdf}")
        except ImportError as e:
            print(f"PDF output needs an extra: {e}")
