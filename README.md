# ictdesigntools

Calculations and reference data for ICT design: pathways, cabling, optical links and networks.
It is the engine behind the [ICT Design Tools](https://github.com/eronlloyd/ictdesigntoolsweb)
website, and it is meant to be used directly in scripts, notebooks and computational design
tools.

> Not yet published on PyPI. Until then, install from Git.

## Install

```sh
uv add "ictdesigntools @ git+https://github.com/eronlloyd/ictdesigntools"
```

Python 3.14 or later. No runtime dependencies.

## Use

```python
from ictdesigntools.cabling.cables import CableLine
from ictdesigntools.pathways import conduit

cables = [CableLine.of("cat6a", 12), CableLine.custom(7.1, 3)]  # outside diameter in mm
result = conduit.calculate("emt", 53, cables)  # metric designator 53 is trade size 2
print(f"{result.fill_pct:.1f}% of {result.limit_pct:.0f}% allowed")
```

The library is metric-native: values are in mm, mm², m, kg/m and N, and every name carries
its unit (`od_mm`, `weight_kg_per_m`). Conduit sizes are metric designators. Imperial values
are a translation layer: `ictdesigntools.units` has the exact conversion factors, and tables
published in imperial units are converted when they load, with the published figures kept in
the source.

| Module | What it does | Sources |
| --- | --- | --- |
| `pathways.conduit` | Conduit fill | NEC Chapter 9, Tables 1 and 4 |
| `pathways.pull` | Cable pulling tension along a run | Capstan equation, IEEE 1185 practice |
| `pathways.tray` | Cable tray fill and load | NEC 392.22(A), TIA-569 / BICSI practice |
| `pathways.ductbank` | Concrete-encased duct bank layout | ASTM F512, NEMA TC 2, TC 6/8 |
| `pathways.microtrench` | Microduct and FuturePath layout in a microtrench | Dura-Line data sheets |
| `cabling.cables` | Cable types, cable lines, weights and tension limits | Manufacturer typicals |
| `optical.fiber` | Fibre performance classes, ITU-T recommendations, WDM bands | IEC 60793, ITU-T G.65x |
| `optical.budget` | Optical loss and power budgets | ITU-T G.957, G.959.1, G.984.2, G.Sup39 |
| `units` | Exact metric and imperial conversions | |
| `network.subnet` | IPv4 and IPv6 subnets | Python `ipaddress` |
| `geometry.packing` | Circle packing for cable cross-sections | |

The notebooks in `notebooks/` derive the formulas with SymPy and are the start of the reference
material for each tool.

## Develop

```sh
uv sync
uv run pytest
uv run ruff check src tests
uv build && uv run twine check dist/*   # builds only; nothing is uploaded
```
