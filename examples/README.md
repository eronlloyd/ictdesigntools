# Examples

Scripts that use the library end to end. Run any of them from the repository root with
`python examples/<folder>/<script>.py`; each says at the top what it writes. They are also the
source of the images in the docs (`python scripts/docs_images.py` regenerates those), so copy one
as a starting point for your own work.

| Script | What it does | Docs |
|---|---|---|
| `channel/draw_channel.py` | The tutorial's channel: two switches, LC cords and a 1.2 km link through two panels, drawn with its loss budget | [Tutorial](https://docs.ictdesign.tools/intro/tutorial01/) |
| `channel/link.toml` | A channel as TOML, for `ictutils channel` | [Command line](https://docs.ictdesign.tools/howto/command-line/) |
| `catalog/make_catalog.py` | A cable assembly catalog from `catalog/skus.toml`: index, spec sheets, kit sheets and a PDF | [Catalog](https://docs.ictdesign.tools/howto/catalog/) |
| `racks/cabinet_views.py` | A network cabinet in plan, side, front and rear views with its clearances, and its elevations with ports | [Data hall](https://docs.ictdesign.tools/howto/floor-plan/) |
| `floor/data_hall.py` | A data hall: floor, grids, spaces and the cabling hierarchy, rows in hot and cold aisles, perforated tiles, telecom and power pathways, cable routes to the MDA, layout checks (and a copy with a mistake for each), capacity studies both ways, NetBox JSON, DXF and a PDF set | [Data hall](https://docs.ictdesign.tools/howto/floor-plan/) |
| `floor/hall_views.py` | The same hall in height: pathway tiers, lights and sprinklers, cold aisle containment, ICT pathway zones that follow their spaces, height checks (and a copy with a mistake for each), row elevations and sections | [Coordinate a data hall in height](https://docs.ictdesign.tools/howto/hall-views/) |
| `sheets/h100_su.py` | A 23-sheet Division 27 construction set for one NVIDIA DGX H100 scalable unit in a fictional colocation hall: cover and index, notes and design basis, plans, enlarged plans, elevations, a section, rack elevations, bonding and single lines, schedules and MEP coordination sheets, with a title block on every sheet, as one PDF | [Drawing sets](https://docs.ictdesign.tools/howto/drawing-sets/) |
| `blog/trace.py` | The path trace of one channel through two patch panels and an MPO trunk, drawn from the sample TRACE record `docs/blog/files/row-a.trace.toml` | [Introducing TRACE](https://docs.ictdesign.tools/blog/2026/12/10/trace/) |
| `capacity/plan.py` | A building's capacity plan from `capacity/dc1-rev-a.toml` and `dc1-rev-b.toml`: each discipline's figures with the parameters behind them, the problems found, open assumptions by owner and the changes between revisions, as Markdown | [Capacity plan](https://docs.ictdesign.tools/howto/capacity-plan/) |

PDF output needs `pip install ictdesigntools[pdf]` and DXF output `ictdesigntools[dxf]`; the scripts skip them without.
