# Examples

Scripts that use the library end to end. Run any of them from the repository root with
`python examples/<folder>/<script>.py`; each says at the top what it writes. They are also the
source of the images in the docs (`python scripts/docs_images.py` regenerates those), so copy one
as a starting point for your own work.

| Script | What it does | Docs |
|---|---|---|
| `channel/draw_channel.py` | The tutorial's channel: two switches, LC cords and a 1.2 km link through two panels, drawn with its loss budget | [Tutorial](https://docs.ictdesign.tools/intro/tutorial01/) |
| `channel/link.toml` | A channel as TOML, for `ictutils channel` | [Command line](https://docs.ictdesign.tools/howto/command-line/) |
| `catalogue/make_catalogue.py` | A cable assembly catalogue from `catalogue/skus.toml`: index, spec sheets, kit sheets and a PDF | [Catalogue](https://docs.ictdesign.tools/howto/catalogue/) |
| `racks/cabinet_views.py` | A network cabinet in plan, side, front and rear views with its clearances, and its elevations with ports | [Data hall](https://docs.ictdesign.tools/howto/floor-plan/) |
| `floor/data_hall.py` | A data hall: floor, grids, spaces and the cabling hierarchy, rows in hot and cold aisles, perforated tiles, telecom and power pathways, cable routes to the MDA, layout checks (and a copy with a mistake for each), capacity studies both ways, NetBox JSON, DXF and a PDF set | [Data hall](https://docs.ictdesign.tools/howto/floor-plan/) |
| `floor/hall_views.py` | The same hall in height: pathway tiers, lights and sprinklers, cold aisle containment, ICT pathway zones that follow their spaces, height checks (and a copy with a mistake for each), row elevations and sections | [Coordinate a data hall in height](https://docs.ictdesign.tools/howto/hall-views/) |

PDF output needs `pip install ictdesigntools[pdf]` and DXF output `ictdesigntools[dxf]`; the scripts skip them without.
