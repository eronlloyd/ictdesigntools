"""Connectors and the ports of panels, as parameterised drawing components.

``connectors()`` reads the footprints in ``data/connectors.toml`` (RJ45 keystone, LC duplex, SC,
MPO and F, each with its NetBox port type). ``connector_component`` is one connector's face as
an engine ``Component``, so every port of that type is one SVG ``<use>`` target and one DXF
block. ``panel_layout`` places a number of ports on a panel face in rows and groups, and
``patch_panel`` builds a whole panel face from its parameters: panels with the same parameters
share one component, and a 24-port and a 48-port panel come from the same function.

>>> [p.n for p in panel_layout(24, "8p8c", 1)][:3], len(panel_layout(48, "8p8c", 2))
([1, 2, 3], 48)
>>> patch_panel(24, "8p8c") is patch_panel(24, "8p8c")
True
"""

import math
from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..draw import (
    INK,
    RACK_UNIT_MM,
    RACK_WIDTH_MM,
    Circle,
    Component,
    Drawing,
    Rect,
    Style,
    Text,
    Use,
    translate,
)

# The opening between the rails of a 19 in rack (EIA/ECA-310: 17.75 in), centred on the panel.
OPENING_MM = 450.85
GROUP_GAP_MM = 4.0  # between groups of ports, as panels group them in sixes
MIN_GAP_MM = 1.2  # between neighbouring ports


@dataclass(frozen=True, slots=True)
class Connector:
    slug: str
    name: str
    netbox_type: str
    shape: str  # "rect" or "round"
    width_mm: float
    height_mm: float
    positions: int = 1
    source: str = ""

    def __post_init__(self):
        if self.shape not in ("rect", "round"):
            raise ValueError(f"{self.slug}: shape must be rect or round.")
        if self.width_mm <= 0 or self.height_mm <= 0 or self.positions < 1:
            raise ValueError(f"{self.slug}: sizes and positions must be positive.")


@cache
def connectors() -> dict[str, Connector]:
    """The connector footprints, by slug."""
    return {
        r["slug"]: Connector(
            r["slug"],
            r["name"],
            r["netbox_type"],
            r["shape"],
            r["width_mm"],
            r["height_mm"],
            r.get("positions", 1),
            r["source"],
        )  # fmt: skip
        for r in rows("connectors", "connector")
    }


def connector(slug: str) -> Connector:
    try:
        return connectors()[slug]
    except KeyError:
        raise ValueError(f"Unknown connector “{slug}” (use {', '.join(connectors())}).") from None


@cache
def connector_component(slug: str) -> Component:
    """One connector's face, centred on (0, 0), in mm: the cutout and the opening inside it."""
    c = connector(slug)
    w, h = c.width_mm, c.height_mm
    if c.shape == "round":
        items = (Circle(0, 0, w / 2, style="port"), Circle(0, 0, w * 0.12, style="port-core"))
    elif slug == "8p8c":
        # The jack's opening, with the latch notch, inside the keystone.
        jw, jh = w * 0.78, h * 0.5
        items = (
            Rect(-w / 2, -h / 2, w, h, rx=0.8, style="port"),
            Rect(-jw / 2, -jh / 2 + h * 0.08, jw, jh, rx=0.4, style="port-core"),
            Rect(-w * 0.17, -jh / 2 + h * 0.08 - 1.4, w * 0.34, 1.6, style="port-core"),
        )
    else:
        # An adapter: its body and the ferrule openings (one per fiber pair or the MPO slot).
        holes = 2 if c.positions == 2 else 1
        hole_h = h * 0.32 if holes == 2 else h * 0.4
        hole_w = w * (0.6 if c.positions > 2 else 0.5)
        ys = (-h * 0.2, h * 0.2) if holes == 2 else (0.0,)
        items = (Rect(-w / 2, -h / 2, w, h, rx=0.6, style="port"),) + tuple(
            Rect(-hole_w / 2, y - hole_h / 2, hole_w, hole_h, rx=0.3, style="port-core") for y in ys
        )
    return Component(f"connector-{slug}", items, title=c.name)


@dataclass(frozen=True, slots=True)
class PortPlace:
    n: int  # port number, 1.. left to right along the top row, then the next row
    x: float  # centre, mm from the panel's left edge
    y: float  # centre, mm from the panel's top edge


def panel_layout(ports: int, slug: str, u_height: float = 1.0, rows_: int | None = None,
                 group: int = 6, label_mm: float = 0.0, right_mm: float = 0.0
                 ) -> list[PortPlace]:  # fmt: skip
    """Where ``ports`` connectors of type ``slug`` go on a panel ``u_height`` units high: in
    ``rows_`` rows (as few as fit when None), numbered left to right and top to bottom, in groups
    of ``group`` with a wider gap between groups, centred in the rack opening after
    ``label_mm`` kept free on its left and ``right_mm`` on its right. Raises ValueError when
    they do not fit."""
    if ports < 1:
        raise ValueError("A panel needs at least one port.")
    c = connector(slug)
    height = u_height * RACK_UNIT_MM
    x0 = (RACK_WIDTH_MM - OPENING_MM) / 2 + label_mm + 2.0
    room = OPENING_MM - label_mm - right_mm - 4.0

    def width(n: int, gap: float) -> float:
        groups = math.ceil(n / group) if group else 1
        return n * c.width_mm + (n - 1) * gap + (groups - 1) * GROUP_GAP_MM

    most_rows = max(1, int((height - 2.0) // (c.height_mm + 1.0)))
    if rows_ is None:
        fits = [r for r in range(1, most_rows + 1)
                if width(math.ceil(ports / r), MIN_GAP_MM) <= room]  # fmt: skip
        # As few rows as fit, preferring rows of whole groups (4 × 24 over 3 × 32).
        whole = [r for r in fits[:2] if group and ports % r == 0 and (ports // r) % group == 0]
        rows_ = (whole or fits or [most_rows + 1])[0]
    per_row = math.ceil(ports / rows_)
    if rows_ > most_rows or width(per_row, MIN_GAP_MM) > room:
        raise ValueError(f"{ports} {c.name} ports do not fit a {u_height:g}U panel face.")
    # Spread a row up to twice the minimum gap, then centre it.
    spare = room - width(per_row, MIN_GAP_MM)
    gap = MIN_GAP_MM + (min(spare / max(per_row - 1, 1), MIN_GAP_MM) if per_row > 1 else 0)
    used = width(per_row, gap)
    start = x0 + (room - used) / 2 + c.width_mm / 2
    pitch_y = height / rows_
    out = []
    for n in range(ports):
        r, k = divmod(n, per_row)
        g = k // group if group else 0
        x = start + k * (c.width_mm + gap) + g * GROUP_GAP_MM
        out.append(PortPlace(n + 1, x, pitch_y * (r + 0.5)))
    return out


PORT_STYLES = {
    "panel": Style(fill="#3d3c39", stroke=INK, width=0.35),
    "port": Style(fill="#1d1c1a", stroke="#8f8e84", width=0.3),
    "port-core": Style(fill="#5f5e58"),
    "port-label": Style(color="#e3e3df"),
}


@cache
def patch_panel(ports: int, slug: str, u_height: float = 1.0, rows_: int | None = None,
                numbers: bool = True) -> Component:  # fmt: skip
    """A panel face built from its parameters: the faceplate, and each port as a placement of
    the connector's component, with port numbers above. Calls with the same parameters return
    the same component, so a page or a DXF file holds it once."""
    c = connector(slug)
    height = u_height * RACK_UNIT_MM
    items: list = [Rect(0, 0, RACK_WIDTH_MM, height, rx=1.0, style="panel")]
    comp = connector_component(slug)
    for p in panel_layout(ports, slug, u_height, rows_):
        items.append(Use(comp, translate(p.x, p.y), title=f"Port {p.n}"))
        if numbers:
            items.append(Text(p.x, p.y - c.height_mm / 2 - 1.6, str(p.n), 2.2,
                              style="port-label"))  # fmt: skip
    rows_label = f", {rows_} rows" if rows_ else ""
    return Component(f"panel-{slug}-{ports}-{u_height:g}u{rows_label.replace(', ', '-')}",
                     tuple(items), title=f"{ports}-port {c.name} panel, {u_height:g}U")  # fmt: skip


def panel_drawing(ports: int, slug: str, u_height: float = 1.0, rows_: int | None = None
                  ) -> Drawing:  # fmt: skip
    """A panel on its own, for a data sheet or a check of the layout."""
    height = u_height * RACK_UNIT_MM
    d = Drawing(
        view=(-4, -4, RACK_WIDTH_MM + 8, height + 8),
        units="mm",
        stroke=0.3,
        title=f"{ports}-port {connector(slug).name} panel",
        styles=dict(PORT_STYLES),
    )
    d.add(Use(patch_panel(ports, slug, u_height, rows_)))
    return d


__all__ = [
    "Connector", "PortPlace", "PORT_STYLES", "connector", "connector_component", "connectors",
    "panel_drawing", "panel_layout", "patch_panel",
]  # fmt: skip
