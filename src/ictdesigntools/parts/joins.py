"""Parts that join cable assemblies in a channel: adapters (couplers), cassettes, splitters,
fusion and mechanical splices, and copper jacks (an 8P8C socket on solid cable punched down at
the back), from ``data/joins.toml``, each drawn from the side as an engine
component for ``cabling.channels``.

A part's side view starts at its A face (x = 0) and ends at its B face (x = ``length_mm``),
with one row per port at the heights a drawing gives it, so plugs drawn with
``parts.plugs.plug_side`` meet it at ``depth_mm`` inside each face. Adapters take the TIA-568
connector colors like the plugs; cassettes and splitters show their internal fibers fanning
from the rear ports to the front.

>>> j = join("cassette-mpo12-lc12")
>>> j.kind, j.a, j.b, j.a_ports, j.b_ports, j.connections
('cassette', 'mpo', 'lc', 1, 12, 2)
>>> join("plc-splitter-1x8").loss_db
10.7
"""

from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..draw import Component, Polyline, Rect, Style
from ..draw.route import s_curve
from .plugs import TONES, _shade

KINDS = ("adapter", "cassette", "splitter", "fusion-splice", "mechanical-splice", "jack")
SPLICES = ("fusion-splice", "mechanical-splice")

JOIN_STYLES = {
    **{f"adapter-{k or 'plain'}": Style(fill=_shade(v, 0.86), stroke="#2b2a27", width=0.15)
       for k, v in TONES.items()},
    "flange": Style(fill="#77766e", stroke="#2b2a27", width=0.12),
    "module": Style(fill="#3a3936", stroke="#1d1c1a", width=0.2),
    "module-light": Style(fill="#d9d8d2", stroke="#55534d", width=0.2),
    "inner-fiber": Style(stroke="#b9b8b0", width=0.25),
    "sleeve": Style(fill="#e3ebee", stroke="#7d8a8d", width=0.15),
    "rod": Style(stroke="#8f8e84", width=0.6),
    "clamp": Style(fill="#c9c8c2", stroke="#55534d", width=0.15),
    "idc": Style(fill="#f1f0ea", stroke="#55534d", width=0.15),
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Join:
    slug: str
    name: str
    kind: str
    a: str  # a connectors.toml slug, "fiber" at a splice, or "wire" at a jack's back
    b: str
    length_mm: float
    height_mm: float
    source: str
    depth_mm: float = 0.0  # a splice has no face to enter
    a_ports: int = 1
    b_ports: int = 1
    a_positions: int = 0
    connections: int = 0
    splices: int = 0
    loss_db: float = 0.0
    keying: str = ""
    transition: str = ""
    schematic: tuple[str, ...] = ()
    category: str = ""  # a copper part's category, a copper_cables slug
    # The least return loss of each mated pair, by "mm", "upc" or "apc", and the part's own
    # (a splitter body, a fusion splice); None where none is known (0 dB would be total
    # reflection, not an unknown).
    mated_return_loss_db: tuple[tuple[str, float], ...] = ()
    return_loss_db: float | None = None
    return_loss_source: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"{self.slug}: a join is one of {', '.join(KINDS)}.")
        if self.a_ports < 1 or self.b_ports < 1:
            raise ValueError(f"{self.slug}: a join has at least one port on each side.")

    @property
    def splice(self) -> bool:
        return self.kind in SPLICES

    def mated_return_loss(self, multimode: bool, polish: str = "upc") -> float | None:
        """The least return loss of one of the part's mated pairs, dB: multimode, or single-mode
        by ``polish`` (``pc`` counts as ``upc``); None when the part gives none."""
        key = "mm" if multimode else ("apc" if polish == "apc" else "upc")
        return dict(self.mated_return_loss_db).get(key)


@cache
def joins() -> dict[str, Join]:
    """The parts in ``data/joins.toml``, by slug."""
    out = {}
    for r in rows("joins", "join"):
        r = dict(r)
        r["schematic"] = tuple(r.get("schematic", ()))
        r["mated_return_loss_db"] = tuple(r.get("mated_return_loss_db", {}).items())
        out[r["slug"]] = Join(**r)
    return out


def join(slug: str) -> Join:
    try:
        return joins()[slug]
    except KeyError:
        raise ValueError(f"No join part “{slug}”.") from None


@cache
def join_side(slug: str, a_rows: tuple[float, ...], b_rows: tuple[float, ...],
              tone: str = "") -> Component:  # fmt: skip
    """A join from the side, A face at x = 0 and B face at ``length_mm``, with a port at each
    height in ``a_rows`` and ``b_rows`` (one row each for an adapter or a splice)."""
    j = join(slug)
    L, h = j.length_mm, j.height_mm
    items: list = []
    adapter = f"adapter-{tone or 'plain'}"
    if j.kind == "adapter":
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L, h, rx=0.6, style=adapter))
            items.append(Rect(L / 2 - 0.9, y - h / 2 - 1.6, 1.8, h + 3.2, style="flange"))
    elif j.kind in ("cassette", "splitter"):
        ys = a_rows + b_rows
        top, bottom = min(ys) - h / 2 - 3, max(ys) + h / 2 + 3
        box = "module" if j.kind == "cassette" else "module-light"
        items.append(Rect(0, top, L, bottom - top, rx=1.0, style=box))
        port = 7.0
        for ya in a_rows:  # the fibers inside, fanning from the rear ports to the front
            for yb in b_rows:
                items.append(Polyline(tuple(s_curve((port, ya), (L - port, yb), 16)),
                                      style="inner-fiber"))  # fmt: skip
        for y in a_rows:
            items.append(Rect(-1.0, y - h / 2, port + 1.0, h, rx=0.4, style=adapter))
        for y in b_rows:
            items.append(Rect(L - port, y - h / 2, port + 1.0, h, rx=0.4, style=adapter))
    elif j.kind == "fusion-splice":
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L, h, rx=h / 2, style="sleeve"))
            items.append(Polyline(((2.0, y - h * 0.22), (L - 2.0, y - h * 0.22)), style="rod"))
    elif j.kind == "jack":  # the socket at A, the punch-down block behind it
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L * 0.6, h, rx=0.6, style=adapter))
            items.append(Rect(L * 0.6, y - h / 2 + 1.0, L * 0.4, h - 2.0, rx=0.4, style="idc"))
            items.append(Rect(L * 0.5 - 0.9, y - h / 2 - 1.6, 1.8, h + 3.2, style="flange"))
    elif j.kind == "mechanical-splice":
        for y in a_rows:
            items.append(Rect(0, y - h / 2, L, h, rx=0.6, style="clamp"))
            items.append(Rect(L * 0.3, y - h / 2 - 1.0, L * 0.4, 1.0, rx=0.3, style="flange"))
    return Component(f"join-{slug}-{tone or 'plain'}-{hash((a_rows, b_rows)) & 0xFFFFFF:06x}",
                     tuple(items), title=j.name)  # fmt: skip


__all__ = ["JOIN_STYLES", "KINDS", "SPLICES", "Join", "join", "join_side", "joins"]
