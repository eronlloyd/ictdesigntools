"""Detailed connector plugs: a side view and a mating-face view of each plug in
``data/plugs.toml``, as engine components, for drawings where the detail earns its place
(assembly drawings, spec sheets, close-ups). Panels and elevations keep the light footprints of
``cabling.connectors``.

The face view shows what the plug carries: its ferrule or ferrules, an MT ferrule's fiber
positions numbered from 1 (on the left with the key up, looking at the face, as TIA-568 counts
them), its guide pins (pinned) or holes (unpinned), and an RJ45's eight contacts. Ferrule and
contact sizes and pitches are from the cited sources; the plug bodies are proportions for
drawing (each row lists them under ``schematic``).

Housings take the TIA-568 connector colours by ``tone``: ``smf-upc`` blue, ``smf-apc`` green,
``mmf`` (OM1, OM2) beige, ``mmf-om3`` and ``mmf-om4`` aqua, ``mmf-om5`` lime, ``copper`` clear
grey; ``tone_for`` picks one from a NetBox cable type and a polish.

>>> plug("mpo").ferrule_w_mm, plug("mpo").fiber_pitch_mm
(6.4, 0.25)
>>> fiber_positions(8)  # an MPO-8 uses the outer four of each side of twelve
[1, 2, 3, 4, 9, 10, 11, 12]
"""

from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..draw import Circle, Component, Polygon, Polyline, Rect, Style, Text

TONES = {
    "smf-upc": "#2f6db5",
    "smf-apc": "#3c9a4b",
    "smf": "#2f6db5",
    "mmf": "#d9c7a0",
    "mmf-om3": "#3fb7b7",
    "mmf-om4": "#3fb7b7",
    "mmf-om5": "#9bcb3c",
    "copper": "#c9c8c2",
    "": "#c9c8c2",
}
PART_STYLES = {
    **{f"housing-{k or 'plain'}": Style(fill=v, stroke="#2b2a27", width=0.12)
       for k, v in TONES.items()},
    "ferrule": Style(fill="#f6f4ec", stroke="#55534d", width=0.08),
    "boot": Style(fill="#4a4945", stroke="#2b2a27", width=0.12),
    "latch": Style(stroke="#2b2a27", width=0.35),
    "key": Style(fill="#2b2a27"),
    "fiber": Style(fill="#2f6db5"),
    "fiber-dark": Style(fill="#ffffff", stroke="#8f8e84", width=0.04),
    "pin": Style(fill="#8f8e84", stroke="#2b2a27", width=0.05),
    "hole": Style(fill="#ffffff", stroke="#2b2a27", width=0.08),
    "contact": Style(fill="#c9a227"),
    "thread": Style(stroke="#55534d", width=0.15),
    "part-label": Style(color="#2b2a27"),
    "cable-jacket": Style(fill="#5f5e58"),
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Plug:
    slug: str
    name: str
    ferrule: str  # round, mt, contacts or pin
    housing_w_mm: float
    housing_h_mm: float
    body_mm: float
    boot_mm: float
    cable_mm: float
    latch: str
    source: str
    ferrule_mm: float = 0.0
    ferrules: int = 1
    ferrule_pitch_mm: float = 0.0
    ferrule_w_mm: float = 0.0
    ferrule_h_mm: float = 0.0
    fiber_pitch_mm: float = 0.0
    row_pitch_mm: float = 0.0
    guide_pitch_mm: float = 0.0
    pin_mm: float = 0.0
    contacts: int = 0
    contact_pitch_mm: float = 0.0
    thread_mm: float = 0.0
    schematic: tuple[str, ...] = ()


@cache
def plugs() -> dict[str, Plug]:
    """The plugs in ``data/plugs.toml``, by slug."""
    out = {}
    for r in rows("plugs", "plug"):
        r = dict(r)
        r["schematic"] = tuple(r.get("schematic", ()))
        out[r["slug"]] = Plug(**r)
    return out


def plug(slug: str) -> Plug:
    try:
        return plugs()[slug]
    except KeyError:
        raise ValueError(f"No detailed plug for “{slug}”.") from None


def tone_for(cable_type: str, polish: str = "") -> str:
    """The TIA-568 housing colour key for a NetBox cable type and a polish."""
    if cable_type.startswith("smf"):
        return "smf-apc" if polish == "apc" else "smf-upc"
    if cable_type in ("mmf-om3", "mmf-om4", "mmf-om5"):
        return cable_type
    if cable_type.startswith("mmf"):
        return "mmf"
    return "copper"


def fiber_positions(positions: int) -> list[int]:
    """Which of an MT ferrule's places carry fibers: all of them, except an MPO-8, which uses
    the outer four of each side of a twelve-fiber row (IEEE 802.3 parallel optics)."""
    return [1, 2, 3, 4, 9, 10, 11, 12] if positions == 8 else list(range(1, positions + 1))


def _row_layout(positions: int) -> tuple[int, int]:
    """Columns and rows of an MT ferrule's fiber places."""
    if positions == 8:
        return 12, 1
    if positions > 16:
        return (positions + 1) // 2, 2
    return positions, 1


@cache
def plug_side(slug: str, tone: str = "") -> Component:
    """A plug from the side, mating face at x = 0 pointing left (-x), the boot and cord to the
    right; its centre line on y = 0."""
    p = plug(slug)
    h, body, boot = p.housing_h_mm, p.body_mm, p.boot_mm
    items: list = []
    # What stands out of the mating face.
    if p.ferrule == "round":
        d = p.ferrule_mm
        offsets = ([0.0] if p.ferrules == 1 else
                   [(k - (p.ferrules - 1) / 2) * p.ferrule_pitch_mm for k in range(p.ferrules)])  # fmt: skip
        for y in offsets:
            items.append(Rect(-2.2, y - d / 2, 3.2, d, rx=d * 0.2, style="ferrule"))
    elif p.ferrule == "mt":
        items.append(Rect(-1.0, -p.ferrule_h_mm / 2, 2.0, p.ferrule_h_mm, style="ferrule"))
    elif p.ferrule == "pin":
        items.append(Rect(-3.0, -p.ferrule_mm / 2, 3.2, p.ferrule_mm, style="pin"))
    housing = f"housing-{tone or 'plain'}"
    items.append(Rect(0, -h / 2, body, h, rx=min(0.6, h * 0.1), style=housing))
    if p.latch == "latch":  # LC, SN: a lever over the top, free at the back
        items.append(Polyline(((body * 0.25, -h / 2), (body * 0.85, -h / 2 - h * 0.35),
                               (body * 0.95, -h / 2 - h * 0.35)), style="latch"))  # fmt: skip
    elif p.latch == "tab":  # RJ45: the tab under the plug
        items.append(Polyline(((body * 0.12, h / 2), (body * 0.75, h / 2 + h * 0.3)),
                              style="latch"))  # fmt: skip
    elif p.latch == "key":  # MPO, MMC: the key on top of the inner housing
        items.append(Rect(body * 0.08, -h / 2 - 0.7, body * 0.35, 0.7, style="key"))
    elif p.latch == "grip":  # SC: the outer grip's ribs
        for k in range(4):
            x = body * (0.45 + 0.1 * k)
            items.append(Polyline(((x, -h / 2), (x, h / 2)), style="thread"))
    elif p.latch == "thread":  # F: the hex nut and its thread
        t = p.thread_mm
        for k in range(6):
            x = 0.6 + k * 0.9
            items.append(Polyline(((x, -t / 2), (x + 0.45, t / 2)), style="thread"))
    # The boot tapers from the body to the cord.
    c = p.cable_mm
    items.append(Polygon(((body, -h * 0.36), (body + boot, -c * 0.62),
                          (body + boot, c * 0.62), (body, h * 0.36)), style="boot"))  # fmt: skip
    items.append(Rect(body + boot, -c / 2, 6.0, c, style="cable-jacket"))
    return Component(f"plug-side-{slug}-{tone or 'plain'}", tuple(items), title=f"{p.name} plug")


@cache
def plug_face(slug: str, positions: int = 0, pins: str = "", tone: str = "",
              numbers: bool = True) -> Component:  # fmt: skip
    """A plug's mating face, centred: housing, ferrules, an MT ferrule's fiber places (fibers
    filled, unused places open, 1 and the last numbered), guide pins or holes, the key on top,
    or an RJ45's contacts with pin 1 marked."""
    p = plug(slug)
    w, h = p.housing_w_mm, p.housing_h_mm
    items: list = [Rect(-w / 2, -h / 2, w, h, rx=min(0.8, h * 0.12),
                        style=f"housing-{tone or 'plain'}")]  # fmt: skip
    small = 0.45
    if p.ferrule == "round":
        d = p.ferrule_mm
        for k in range(p.ferrules):
            y = (k - (p.ferrules - 1) / 2) * p.ferrule_pitch_mm
            items.append(Circle(0, y, d / 2, style="ferrule"))
            items.append(Circle(0, y, d * 0.07, style="fiber"))
    elif p.ferrule == "mt":
        fw, fh = p.ferrule_w_mm, p.ferrule_h_mm
        items.append(Rect(-fw / 2, -fh / 2, fw, fh, rx=0.15, style="ferrule"))
        n = positions or 12
        cols, nrows = _row_layout(n)
        used = set(fiber_positions(n))
        r = min(p.fiber_pitch_mm * 0.38, 0.1)
        place = 0
        for row in range(nrows):
            y = (row - (nrows - 1) / 2) * p.row_pitch_mm
            for col in range(cols):
                place += 1
                x = (col - (cols - 1) / 2) * p.fiber_pitch_mm
                style = "fiber" if place in used else "fiber-dark"
                items.append(Circle(x, y, r, style=style))
        for x in (-p.guide_pitch_mm / 2, p.guide_pitch_mm / 2):
            style = "pin" if pins == "pinned" else "hole"
            items.append(Circle(x, 0, p.pin_mm / 2, style=style))
        items.append(Rect(-1.2, -h / 2 - 0.8, 2.4, 0.8, style="key"))  # key up
        if numbers:
            first = (-(cols - 1) / 2 * p.fiber_pitch_mm, -fh / 2 - 0.35)
            last = ((cols - 1) / 2 * p.fiber_pitch_mm, -fh / 2 - 0.35)
            items.append(Text(*first, "1", small, style="part-label"))
            items.append(Text(*last, str(cols), small, style="part-label"))
    elif p.ferrule == "contacts":
        cw = p.contact_pitch_mm * 0.55
        for k in range(p.contacts):
            x = (k - (p.contacts - 1) / 2) * p.contact_pitch_mm
            items.append(Rect(x - cw / 2, -h / 2 + 0.6, cw, h * 0.3, style="contact"))
        if numbers:
            x1 = -(p.contacts - 1) / 2 * p.contact_pitch_mm
            items.append(Text(x1, -h / 2 + 0.6 + h * 0.3 + small + 0.2, "1", small,
                              style="part-label"))  # fmt: skip
        items.append(Rect(-w * 0.2, h / 2, w * 0.4, 0.8, style="key"))  # the tab, underneath
    elif p.ferrule == "pin":
        items.append(Circle(0, 0, p.thread_mm / 2, style="ferrule"))
        items.append(Circle(0, 0, p.ferrule_mm / 2, style="pin"))
    name = f"plug-face-{slug}-{positions}-{pins or 'none'}-{tone or 'plain'}-{int(numbers)}"
    return Component(name, tuple(items), title=f"{p.name} plug face")


def catalogue() -> object:
    """Every plug from the side and from its face, with its tone, for review."""
    from ..draw import Drawing, Use, scale, translate

    rows_ = list(plugs().values())
    pitch = 36.0
    d = Drawing(view=(-8, -14, 220, pitch * len(rows_) + 4), units="mm", stroke=0.2, font=3,
                title="Detailed plugs", styles=dict(PART_STYLES),
                desc="Side views at 1:1 and faces enlarged as marked. Plug bodies are "
                "schematic; ferrules, pitches and contacts follow the cited sources.")  # fmt: skip
    for k, p in enumerate(rows_):
        y = k * pitch + 8
        copper = p.ferrule in ("contacts", "pin")
        mag = min(3.0, (pitch - 8) / max(p.housing_w_mm, p.housing_h_mm + 1.6))
        multi = 12 if p.ferrule == "mt" else 0
        d.add(Text(-6, y - 12, f"{p.name} ({p.slug})", 3, anchor="start", style="part-label"))
        d.add(Use(plug_side(p.slug, "copper" if copper else "smf-upc"), translate(8, y)))
        d.add(Use(plug_face(p.slug, multi, "unpinned"), translate(120, y) @ scale(mag)))
        d.add(Text(120, y + pitch / 2 - 1, f"face ×{mag:.3g}", 2.4, style="part-label"))
        if p.ferrule == "mt":
            d.add(Use(plug_face(p.slug, 8, "pinned", "smf-apc", False),
                      translate(180, y) @ scale(mag)))  # fmt: skip
            d.add(Text(180, y + pitch / 2 - 1, "8 fibers, pinned, APC", 2.4,
                       style="part-label"))  # fmt: skip
    return d


__all__ = [
    "PART_STYLES", "TONES", "Plug", "catalogue", "fiber_positions", "plug", "plug_face",
    "plug_side", "plugs", "tone_for",
]  # fmt: skip
