"""TRACE rack sheets: what is cabled in a rack, and where it leaves, drawn to scale from a
`TRACE <https://docs.ictdesign.tools/standards/trace/>`_ record (``cabling.trace``).

``rack_sheet(doc, racks)`` draws one or more racks of a record, each face's racks side by side
(front on the left, rear on the right, with a corridor between them), and every connection with
an end on the sheet, following the rack sheet's rules:

* **Equipment** (E-1 to E-5): plain gray outlines; ports as uniform cells in banks, each bank
  labeled once; unit numbers on both rails; patch panels marked ``IC`` (interconnect: cabled
  to equipment) or ``XC`` (cross-connect: cabled to another panel).
* **Corridors** (C-1 to C-5): each rack has a gutter on each side, sized from the tracks it
  carries, and the racks of a face share a bus above the top unit (``bus="top"``) or below the
  first (``bus="bottom"``). A connection leaves its port by a horizontal stub to the edge of the
  rack, on a lane of its own within the device, then takes the gutter on the side of its far
  end, or of its plane when the record's ``gutters`` is ``"plane"``. No line crosses the face of
  a device it doesn't end on.
* **Routing** (G-1 to G-4): stub, gutter, stub within a rack (2 turns); stub, gutter, bus,
  gutter, stub between racks (4 turns). Gutters and buses are packed by the left-edge
  algorithm at ``pitch_mm`` on paper (1.5 mm), exits ordered by the height of their far ends.
  Where two lines cross, the upper is cased in white (``crossings="case"``), or the lower is
  broken (``crossings="break"``, for DXF, which has no casing).
* **Encoding** (K-1 to K-6): color by plane (``Trace.plane_colors``), dash by media (solid
  single-mode, long dash multimode, short dash copper and twinax), weight by strand class
  (duplex, array); physical jacket colors only as text, in each connection's badge: its
  identifier and specification beside its gutter, on a leader to its line.
* **Net flags** (F-1, F-2): a connection whose far end is on the other face or not on the
  sheet ends in a flag naming the far port's identifier and the connection's identifier.
* **Sheet** (S-1, S-2, S-4, S-5): drawn in millimeters at full size, sized to print at a
  standard ``scale`` with text ``text_mm`` high (2.5 mm), with a graphic scale and notes for
  any departure from the defaults; ``RackSheet.table()`` and ``schedule_csv()`` give the
  patching schedule of the connections on the sheet.

Identifiers come from the record (``Trace.identifier`` and ``Trace.label``, rule ID-1), so a
flag, a badge and a schedule row name a port the same way. ``RackSheet.problems`` reports what
the drawing breaks: a line over equipment (C-1), a route over its turn budget (G-1), and a
stub, flag or badge with no room (G-2, track overflow), which a larger scale or a port-patch
detail sheet resolves; ``RackSheet.details`` names the devices whose ports are closer than the
track pitch (V-2).

>>> from ictdesigntools.cabling import trace
>>> doc = trace.loads('''{
...   "trace": "1.0", "admin_class": 1, "planes": [{"name": "storage"}],
...   "device_types": {"leaf": {"model": "Leaf", "front_ports": [
...     {"type": "lc", "count": 8, "name": "Eth{n}", "positions": 2}]}},
...   "racks": [{"id": "AD02", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
...     {"name": "PP-A", "device_type": "fiber-enclosure-1u", "position": 42},
...     {"name": "LEAF-1", "device_type": "leaf", "position": 40}]}],
...   "connections": [{"a": ["LEAF-1 front Eth1"], "b": ["PP-A front 1", "PP-A front 2"],
...                    "assembly": "lc-lc-duplex-om4-2m", "plane": "storage"}]
... }''')
>>> sheet = rack_sheet(doc, "AD02")
>>> sheet.problems, sheet.scale.label
([], '1:10')
>>> turns(sheet.routes[0])
2
>>> sheet.details  # 48 LC ports across 1U: a port-patch detail sheet (V-2)
['PP-A']
"""

import csv
import io
import math
from dataclasses import dataclass, field
from itertools import pairwise

from ..draw import (
    INK,
    MUTED,
    RACK_UNIT_MM,
    RACK_WIDTH_MM,
    Circle,
    Drawing,
    Group,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    standard_layers,
)
from ..draw.route import _crosses, simplify
from ..draw.sheets import Column, Scale, Table, scale_bar
from ..draw.sheets import scale as standard_scale
from ..draw.text import text_width
from ..draw.transform import Transform
from ..spaces.racks import DeviceType, PortTemplate, rack_types
from .assemblies import assemblies
from .splices import jacket
from .trace import SCHEDULE_COLUMNS, Problem, Trace, port

Point = tuple[float, float]

PITCH_MM = 1.5  # G-2: track pitch on the printed sheet
TEXT_MM = 2.5  # S-2: the smallest text on the printed sheet
RAIL_MM = 15.875  # EIA/ECA-310 rail flange
CASING_MM = 0.4  # G-4: the white each side of a line where it crosses over another
WEIGHTS_MM = {"duplex": 0.35, "array": 0.6, "bundle": 0.9}  # K-4, on paper
DOT_MM = 0.5  # the dot where a line leaves its port, on paper
EQUIPMENT = {"fill": "#e6e6e3", "stroke": "#7a7a75"}  # E-1: neutral gray
TURN_BUDGET = {"rack": 2, "row": 4}  # G-1
_INF = math.inf
_EPS = 1e-6


@dataclass(frozen=True, slots=True)
class Flag:
    """A net flag (F-1, F-2): where connection ``connection`` leaves the sheet at port
    ``at``, naming the far port ``to`` and the connection's identifier ``label``."""

    connection: int
    at: str
    to: str
    label: str


@dataclass
class RackSheet:
    """A drawn rack sheet: the ``drawing`` (in millimeters, full size, to print at ``scale``),
    each drawn connection's route by connection index, the net flags, the schedule ``rows``
    of the connections on the sheet, what the drawing breaks, and the devices that need a
    port-patch detail sheet (V-2)."""

    drawing: Drawing
    scale: Scale
    routes: dict[int, tuple[Point, ...]] = field(default_factory=dict)
    flags: list[Flag] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    details: list[str] = field(default_factory=list)

    def schedule_csv(self) -> str:
        """The patching schedule of the connections on the sheet as CSV (rule S-4)."""
        out = io.StringIO()
        w = csv.DictWriter(out, SCHEDULE_COLUMNS, lineterminator="\n")
        w.writeheader()
        for row in self.rows:
            w.writerow({k: "" if v is None else v for k, v in row.items()})
        return out.getvalue()

    def table(self, size: float = TEXT_MM) -> Table:
        """The patching schedule as a ``draw.sheets.Table``, to place on a sheet."""
        cols = [Column("ID", 52), Column("Kind", 12), Column("A", 36), Column("B", 36),
                Column("Assembly", 40), Column("Media", 22), Column("Plane", 20),
                Column("Polarity", 20), Column("Length", 14, "end"),
                Column("Status", 22)]  # fmt: skip
        rows = [(r["id"], r["kind"], r["a"], r["b"], r["assembly"], r["media"], r["plane"],
                 r["polarity"], f"{r['length_m']:g} m" if r["length_m"] else "", r["status"])
                for r in self.rows]  # fmt: skip
        return Table("Patching schedule", cols, rows, size)


def turns(points) -> int:
    """The turns a route makes (G-1): its changes of direction in quarter turns, so a
    chamfered corner (two eighth turns) counts as one turn."""
    total, last = 0.0, None
    for (x1, y1), (x2, y2) in pairwise(points):
        if math.isclose(x1, x2) and math.isclose(y1, y2):
            continue
        a = math.atan2(y2 - y1, x2 - x1)
        if last is not None:
            d = abs(a - last) % (2 * math.pi)
            total += min(d, 2 * math.pi - d)
        last = a
    return round(total / (math.pi / 2))


def over_equipment(points, boxes) -> list[int]:
    """The indexes of the ``boxes`` (x, y, width, height) whose inside a route's runs cross."""
    out = []
    for k, b in enumerate(boxes):
        if any(_crosses(p, q, b) for p, q in pairwise(points)):
            out.append(k)
    return out


# --- the layout of a rack -------------------------------------------------------------------


@dataclass
class _Dev:
    """A device as one column shows it: its box (column coordinates), its ports' x, and the
    stubs that leave it."""

    name: str
    col: int
    y: float
    h: float
    side: str  # which of its ports show here: front or rear
    templates: tuple[PortTemplate, ...]
    ports: dict[str, float] = field(default_factory=dict)
    cells: list[tuple[float, float]] = field(default_factory=list)  # x, width
    banks: list[tuple[float, str]] = field(default_factory=list)  # label x, text
    label: str = ""
    dense: bool = False


@dataclass
class _Col:
    """One rack's face: a column of the sheet."""

    rack: str  # the rack's identifier
    face: str
    block: int
    rack_type_slug: str
    devices: dict[str, _Dev] = field(default_factory=dict)
    x: float = 0.0  # the frame's left edge, set once the gutters are packed
    gutters: dict[str, float] = field(default_factory=lambda: {"left": 0.0, "right": 0.0})
    zones: dict[str, float] = field(default_factory=lambda: {"left": 0.0, "right": 0.0})


@dataclass(eq=False)
class _End:
    """A connection's end as drawn: its column, device, port x and the gutter side it takes."""

    conn: int
    col: int
    dev: str
    x: float
    side: str = "left"
    lane_y: float = 0.0
    track: int = -1
    is_a: bool = True


def _bank_label(t: PortTemplate) -> str:
    names = t.names()
    if len(names) == 1:
        return names[0]
    if t.name.endswith("{n}"):
        return f"{names[0]}–{t.count}"
    return f"{names[0]}–{names[-1]}"


def _other(face: str) -> str:
    return "rear" if face == "front" else "front"


def _is_panel(dt: DeviceType) -> bool:
    return bool(dt.front_ports and dt.rear_ports)


def _pack(intervals: list[tuple[float, float, object]], gap: float) -> dict[object, int]:
    """Left-edge track packing: each (lo, hi, key) on the first track free from ``lo``, in the
    order given (sorted by ``lo`` by the caller)."""
    ends: list[float] = []
    out: dict[object, int] = {}
    for lo, hi, key in intervals:
        for t, end in enumerate(ends):
            if end + gap <= lo:
                ends[t] = hi
                out[key] = t
                break
        else:
            ends.append(hi)
            out[key] = len(ends) - 1
    return out


class _Zone:
    """The label zone beside a gutter: flags and badges stacked down it without overlap."""

    def __init__(self, gap: float):
        self.gap = gap
        self.taken: list[tuple[float, float]] = []

    def place(self, want: float, h: float, lo: float, hi: float) -> float | None:
        """The center nearest ``want`` in [lo, hi] for an item ``h`` high, or None."""
        lo, hi = lo + h / 2, hi - h / 2
        if lo > hi:
            return None
        tries = [want] + [y for a, b in self.taken
                          for y in (a - self.gap - h / 2, b + self.gap + h / 2)]  # fmt: skip
        best = None
        for c in sorted(tries, key=lambda y: abs(y - want)):
            c = min(max(c, lo), hi)
            if all(c + h / 2 + self.gap <= a or c - h / 2 - self.gap >= b for a, b in self.taken):
                best = c
                break
        if best is not None:
            self.taken.append((best - h / 2, best + h / 2))
        return best


# --- the sheet ------------------------------------------------------------------------------


def rack_sheet(doc: Trace, racks: str | list[str] | None = None, *,
               faces: tuple[str, ...] = ("front", "rear"), scale: str | Scale = "1:10",
               pitch_mm: float = PITCH_MM, text_mm: float = TEXT_MM, bus: str = "top",
               crossings: str = "case", title: str = "") -> RackSheet:  # fmt: skip
    """The rack sheet of ``racks`` (identifiers, as the record writes them or without their
    space: ``"AD02"`` for ``1DC.AD02``, when no other rack has that name; all the record's
    racks when None), showing ``faces``, to print at ``scale`` with tracks ``pitch_mm`` apart
    and text ``text_mm`` high on paper. Options after ``racks`` are keyword-only.
    ``bus`` is ``"top"`` (overhead pathway) or ``"bottom"`` (underfloor); ``crossings`` is
    ``"case"`` (a white casing under the upper line, for SVG, PDF and PNG) or ``"break"`` (a
    gap in the lower line, for DXF)."""
    if bus not in ("top", "bottom"):
        raise ValueError('bus is "top" or "bottom".')
    if crossings not in ("case", "break"):
        raise ValueError('crossings is "case" or "break".')
    if not faces or any(f not in ("front", "rear") for f in faces):
        raise ValueError("faces are front, rear or both.")
    s = standard_scale(scale)
    if s.nts:
        raise ValueError("A rack sheet is drawn to scale (rule S-1), not NTS.")
    k = s.ratio
    pitch, text = pitch_mm * k, text_mm * k
    entries = _racks(doc, racks)
    rows = doc.schedule()
    colors = doc.plane_colors()
    plant = doc.plant()
    types = rack_types()

    # Columns: each face's racks, left to right.
    cols: list[_Col] = []
    for b, face in enumerate(faces):
        for e in entries:
            cols.append(_Col(e.id, face, b, e.rack_type))
    where = {p.name: (r, p) for r in doc.racks for p in r.devices}
    rack_order = {r.id: n for n, r in enumerate(doc.racks)}
    roles = _panel_roles(doc)
    num_w = text_width("00", text) + text * 0.4
    frame_w = 2 * num_w + RACK_WIDTH_MM
    for n, col in enumerate(cols):
        rt = types[col.rack_type_slug]
        entry = next(e for e in entries if e.id == col.rack)
        for p in entry.devices:
            if p.position is None:
                continue
            dt = doc.device_type(p.device_type)
            mine = p.face == col.face
            if not mine and not (dt.is_full_depth or dt.rear_ports):
                continue
            side = "front" if mine else "rear"
            if dt.u_height == 0:
                continue
            y = _unit_top(rt, p.position, dt.u_height)
            dev = _Dev(p.name, n, y, dt.u_height * RACK_UNIT_MM, side,
                       dt.front_ports if side == "front" else dt.rear_ports)  # fmt: skip
            dev.label = p.name + (f" · {roles[p.name]}" if p.name in roles else "")
            _lay_out(dev, num_w, text, pitch)
            col.devices[p.name] = dev
    details = sorted({d.name for c in cols for d in c.devices.values() if d.dense})

    # Each connection's ends on the sheet.
    def end_of(i: int, terms: tuple[str, ...], is_a: bool = True) -> _End | None:
        t = port(terms[0])
        found = where.get(t.device)
        if not found:
            return None
        entry, placed = found
        face = placed.face if t.side == "front" else _other(placed.face)
        for n, col in enumerate(cols):
            if col.rack == entry.id and col.face == face and t.device in col.devices:
                dev = col.devices[t.device]
                if dev.side != t.side:
                    return None
                xs = [dev.ports[port(x).port] for x in terms
                      if port(x).device == t.device and port(x).port in dev.ports]  # fmt: skip
                if not xs:
                    return None
                return _End(i, n, t.device, sum(xs) / len(xs), is_a=is_a)
        return None

    planes = [p.name for p in doc.planes]
    kinds: dict[int, str] = {}  # rack, row or flag
    ends: dict[int, list[_End]] = {}
    for i, c in enumerate(doc.connections):
        a, b = end_of(i, c.a), end_of(i, c.b, is_a=False)
        if a is None and b is None:
            continue
        if a and b and cols[a.col].block == cols[b.col].block:
            kinds[i] = "rack" if a.col == b.col else "row"
            if doc.gutters == "plane":
                a.side = b.side = _plane_side(c.plane, planes)
            elif a.col == b.col:
                middle = num_w + RACK_WIDTH_MM / 2
                a.side = b.side = "left" if (a.x + b.x) / 2 < middle else "right"
            else:
                a.side = "right" if b.col > a.col else "left"
                b.side = _flip(a.side)
            ends[i] = [a, b]
            continue
        kinds[i] = "flag"
        here = [e for e in (a, b) if e is not None]
        for e in here:
            far_terms = c.b if e is a else c.a
            far = end_of(i, far_terms)
            if doc.gutters == "plane":
                e.side = _plane_side(c.plane, planes)
            elif far is not None:  # the other face: towards its block
                e.side = "right" if cols[far.col].block > cols[e.col].block else "left"
            else:
                found = where.get(port(far_terms[0]).device)
                there = rack_order.get(found[0].id, -1) if found else -1
                mine = rack_order[cols[e.col].rack]
                e.side = ("right" if there > mine else "left") if there != mine else (
                    "right" if cols[e.col].face == "front" else "left")  # fmt: skip
        ends[i] = here

    # Stub lanes within each device; a connection with no free lane at an end isn't drawn.
    problems: list[Problem] = []
    dropped: set[int] = set()
    while True:
        over = _lanes(cols, ends, dropped, frame_w, pitch)
        if not over:
            break
        for i, dev in over:
            dropped.add(i)
            problems.append(Problem("G-2", f"Connection {i + 1} ({rows[i]['id']}): no free stub "
                                    f"lane on {dev} at {s.label}; draw it at a larger scale or "
                                    "on a port-patch detail sheet."))  # fmt: skip

    # Flags and badges in the label zones beside the gutters.
    line_h = text * 1.2
    item_h = 2 * line_h + text * 0.3
    zones = {(n, side): _Zone(pitch) for n in range(len(cols)) for side in ("left", "right")}
    heights = [types[c.rack_type_slug].u_height * RACK_UNIT_MM for c in cols]
    tallest = max(heights)
    zone_lo, zone_hi = (0.0, _INF) if bus == "top" else (-_INF, tallest)
    flags: list[Flag] = []
    flag_items: list[tuple[_End, float, list[str], float]] = []  # end, slot y, lines, width
    badge_items: list[tuple[_End, float, list[str], float, float]] = []
    bus_badges: list[tuple[int, list[str], float]] = []
    live = [i for i in ends if i not in dropped]
    for i in live:
        if kinds[i] != "flag":
            continue
        c = doc.connections[i]
        for e in ends[i]:
            near, far = (c.a, c.b) if e.is_a else (c.b, c.a)
            at, to = doc.identifier(near[0]), doc.identifier(far[0])
            lines = [f"to {to}", rows[i]["id"]]
            w = max(text_width(x, text) for x in lines) + text * 0.8 + item_h / 2
            slot = zones[(e.col, e.side)].place(e.lane_y, item_h, zone_lo, zone_hi)
            if slot is None:  # pragma: no cover - the zone is unbounded on one side
                continue
            flag_items.append((e, slot, lines, w))
            flags.append(Flag(i, at, to, rows[i]["id"]))
    for i in live:
        if kinds[i] == "flag":
            continue
        lines = [rows[i]["id"], _spec(doc, i, rows[i])]
        w = max(text_width(x, text) for x in lines) + text * 0.8
        if kinds[i] == "row":  # on its bus run, in a band beside the bus
            bus_badges.append((i, lines, w))
            continue
        e = ends[i][0]
        lo, hi = sorted(x.lane_y for x in ends[i])
        zone = zones[(e.col, e.side)]
        slot = zone.place(e.lane_y, item_h, max(lo, zone_lo), min(hi, zone_hi))
        if slot is None:  # beside its run there's no room: nearby, on a bent leader
            slot = zone.place((lo + hi) / 2, item_h, zone_lo, zone_hi)
        if slot is None:  # pragma: no cover - the zone is unbounded on one side
            problems.append(Problem("G-2", f"Connection {i + 1} ({rows[i]['id']}): no room "
                                    "for its badge beside its gutter."))  # fmt: skip
            continue
        badge_items.append((e, slot, lines, w, min(max(slot, lo), hi)))

    # Gutter tracks (C-2): left-edge packing, bus-bound runs first, lower stubs further out.
    for n in range(len(cols)):
        for side in ("left", "right"):
            runs: list[tuple[float, float, object]] = []
            for i in live:
                mine = [e for e in ends[i] if e.col == n and e.side == side]
                if not mine:
                    continue
                if kinds[i] == "rack":
                    a, b = ends[i]
                    runs.append((min(a.lane_y, b.lane_y), max(a.lane_y, b.lane_y), (i, 0)))
                elif kinds[i] == "row":
                    e = mine[0]
                    runs.append((-_INF, e.lane_y, (i, ends[i].index(e))) if bus == "top"
                                else (e.lane_y, _INF, (i, ends[i].index(e))))  # fmt: skip
            for e, slot, _, _ in flag_items:
                if e.col == n and e.side == side and abs(slot - e.lane_y) > _EPS:
                    lo, hi = sorted((slot, e.lane_y))
                    runs.append((lo, hi, (e.conn, "flag", id(e))))
            order = sorted(runs, key=lambda r: (r[0], r[1] if bus == "top" else -r[1]))
            tracks = _pack(order, pitch)
            for key, t in tracks.items():
                if key[1] == "flag":
                    for e in ends[key[0]]:
                        if id(e) == key[2]:
                            e.track = t
                elif kinds[key[0]] == "rack":
                    for e in ends[key[0]]:
                        e.track = t
                else:
                    ends[key[0]][key[1]].track = t
            used = (max(tracks.values()) + 1) if tracks else 0
            cols[n].gutters[side] = (used + 1) * pitch
            zone_items = [it[3] for it in (*flag_items, *badge_items)
                          if it[0].col == n and it[0].side == side]  # fmt: skip
            cols[n].zones[side] = (max(zone_items) + 2 * pitch) if zone_items else pitch

    # Columns left to right, with a corridor between faces (E-4).
    x = 0.0
    for n, col in enumerate(cols):
        if n and col.block != cols[n - 1].block:
            x += 2 * text
        x += col.zones["left"] + col.gutters["left"]
        col.x = x
        x += frame_w + col.gutters["right"] + col.zones["right"]
    width = x

    def track_x(e: _End) -> float:
        col = cols[e.col]
        if e.side == "left":
            return col.x - (e.track + 1) * pitch
        return col.x + frame_w + (e.track + 1) * pitch

    def zone_x(col: _Col, side: str) -> float:
        return (col.x - col.gutters["left"] if side == "left"
                else col.x + frame_w + col.gutters["right"])  # fmt: skip

    def port_pt(e: _End) -> Point:
        return (cols[e.col].x + e.x, e.lane_y)

    def edge_x(e: _End) -> float:
        return cols[e.col].x + (0.0 if e.side == "left" else frame_w)

    # Bus tracks over each face's racks, ordered by the far end's height (G-3).
    bus_track: dict[int, int] = {}
    for blk in range(len(faces)):
        spans = []
        for i in live:
            if kinds[i] == "row" and cols[ends[i][0].col].block == blk:
                xa, xb = track_x(ends[i][0]), track_x(ends[i][1])
                spans.append((min(xa, xb), max(xa, xb), i))
        spans.sort(key=lambda r: (r[0], ends[r[2]][1].lane_y))
        bus_track.update(_pack(spans, pitch))
    n_bus = (max(bus_track.values()) + 1) if bus_track else 0

    def bus_y(t: int) -> float:
        return -(t + 2) * pitch if bus == "top" else tallest + (t + 2) * pitch

    # Badges of runs between racks: on their bus run, in rows of a band beyond the bus.
    band: list[list[tuple[float, float]]] = []
    placed_bus: list[tuple[int, float, int, list[str], float]] = []  # i, x, row, lines, w
    for i, lines, w in sorted(bus_badges, key=lambda b: min(track_x(e) for e in ends[b[0]])):
        lo, hi = sorted(track_x(e) for e in ends[i])
        want = (lo + hi) / 2
        for r in range(len(band) + 1):
            if r == len(band):
                band.append([])
            taken = band[r]
            tries = [want] + [x for a, b in taken for x in (a - pitch - w / 2, b + pitch + w / 2)]
            ok = [c for c in tries if lo - _EPS <= c <= hi + _EPS
                  and all(c + w / 2 + pitch <= a or c - w / 2 - pitch >= b
                          for a, b in taken)]  # fmt: skip
            if ok:
                c = min(ok, key=lambda x: abs(x - want))
                taken.append((c - w / 2, c + w / 2))
                placed_bus.append((i, c, r, lines, w))
                break
    over = (n_bus + 2) * pitch + len(band) * (item_h + pitch)

    def band_y(r: int) -> float:
        d = (n_bus + 2) * pitch + item_h / 2 + r * (item_h + pitch)
        return -d if bus == "top" else tallest + d

    # Routes.
    routes: dict[int, list[Point]] = {}
    for i in live:
        if kinds[i] == "rack":
            a, b = ends[i]
            gx = track_x(a)
            routes[i] = simplify([port_pt(a), (gx, a.lane_y), (gx, b.lane_y), port_pt(b)])
        elif kinds[i] == "row":
            a, b = ends[i]
            by = bus_y(bus_track[i])
            ga, gb = track_x(a), track_x(b)
            routes[i] = simplify([port_pt(a), (ga, a.lane_y), (ga, by), (gb, by),
                                  (gb, b.lane_y), port_pt(b)])  # fmt: skip
    flag_routes: list[tuple[int, list[Point], _End, float, list[str], float]] = []
    for e, slot, lines, w in flag_items:
        zx = zone_x(cols[e.col], e.side)
        tip = zx - pitch if e.side == "left" else zx + pitch
        if abs(slot - e.lane_y) > _EPS:
            gx = track_x(e)
            pts = [port_pt(e), (gx, e.lane_y), (gx, slot), (tip, slot)]
        else:
            pts = [port_pt(e), (tip, slot)]
        flag_routes.append((e.conn, simplify(pts), e, slot, lines, w))

    # Checks: nothing over equipment (C-1), the turn budget (G-1).
    boxes = []
    for col in cols:
        for d in col.devices.values():
            boxes.append(((col.x + num_w, d.y, RACK_WIDTH_MM, d.h), col.x, d.name))
    for i, pts in [*routes.items(), *((r[0], r[1]) for r in flag_routes)]:
        mine = {(cols[e.col].x, e.dev) for e in ends[i]}
        own = [b for b, cx, name in boxes if (cx, name) not in mine]
        if over_equipment(pts, own):
            problems.append(Problem("C-1", f"Connection {i + 1} ({rows[i]['id']}) crosses "
                                    "equipment it doesn't end on."))  # fmt: skip
        budget = TURN_BUDGET["row" if kinds[i] == "row" else "rack"]
        if turns(pts) > budget:
            problems.append(Problem("G-1", f"Connection {i + 1} ({rows[i]['id']}) makes "
                                    f"{turns(pts)} turns; the budget is {budget}."))  # fmt: skip

    # Drawing.
    styles, style_of = _styles(doc, rows, plant, colors, k)
    items: list = []
    for col in cols:
        items += _rack_items(col, types[col.rack_type_slug], num_w, text, k)
    for blk, face in enumerate(faces):
        xs = [c.x for c in cols if c.block == blk]
        top = -over - text * 1.4 if bus == "top" else -text * 1.4
        items.append(Text(min(xs) + (max(xs) + frame_w - min(xs)) / 2, top,
                          f"{face.upper()} ELEVATIONS", text * 1.2, INK,
                          layer="notes"))  # fmt: skip
    # Leaders and badges under the lines, flags at their ends.
    for e, slot, lines, w, attach in badge_items:
        zx = zone_x(cols[e.col], e.side)
        gx = track_x(e)
        bx = zx + pitch if e.side == "right" else zx - pitch - w
        lead_to = bx if e.side == "right" else bx + w
        bend = zx + pitch / 2 if e.side == "right" else zx - pitch / 2
        lead = simplify([(gx, attach), (bend, attach), (bend, slot), (lead_to, slot)])
        items.append(Polyline(tuple(lead), MUTED, 0.13 * k, dash=True, layer="cabling/labels"))
        items.append(Circle(gx, attach, DOT_MM * k / 2, fill=MUTED, stroke=None,
                            layer="cabling/labels"))  # fmt: skip
        items += _badge(bx, slot, w, item_h, lines, text, e.conn)
    for i, cx, r, lines, w in placed_bus:
        by, yb = bus_y(bus_track[i]), band_y(r)
        edge = yb + item_h / 2 if bus == "top" else yb - item_h / 2
        items.append(Line(cx, by, cx, edge, MUTED, 0.13 * k, dash=True, layer="cabling/labels"))
        items.append(Circle(cx, by, DOT_MM * k / 2, fill=MUTED, stroke=None,
                            layer="cabling/labels"))  # fmt: skip
        items += _badge(cx - w / 2, yb, w, item_h, lines, text, i)
    paths = list(routes.items())
    paths += [(i, pts) for i, pts, *_ in flag_routes]
    items += _lines(paths, rows, styles, style_of, k, crossings)
    for i, pts, e, _slot, lines, w in flag_routes:
        items += _flag(pts[-1], e.side, w, item_h, lines, text, styles[style_of[i]],
                       i, k)  # fmt: skip
    for i, pts in paths:
        x0, y0 = pts[0]
        x1, y1 = pts[-1]
        dot = DOT_MM * k / 2
        stroke = styles[style_of[i]].stroke
        items.append(Circle(x0, y0, dot, fill=stroke, stroke=None, layer="cabling"))
        if i in routes:
            items.append(Circle(x1, y1, dot, fill=stroke, stroke=None, layer="cabling"))

    # Title, graphic scale and notes (S-1, S-5).
    bottom = tallest + over if bus == "bottom" else tallest
    names = ", ".join(e.id for e in entries)
    head = title or f"Rack sheet: {names}"
    top_y = -over - text * 4.2 if bus == "top" else -text * 4.2
    items.append(Text(0, top_y, head, text * 1.6, INK, anchor="start", layer="notes"))
    for col in cols:
        items.append(Text(col.x + frame_w / 2, bottom + text * 1.4, col.rack, text * 1.2, INK,
                          layer="notes"))  # fmt: skip
    notes = _notes(doc, s, pitch_mm, bus, details, entries, types, roles)
    y = bottom + text * 3.6
    items.append(Group(tuple(scale_bar(s, 0, 0, size=text_mm)),
                       Transform(k, 0, 0, k, 0, y)))  # fmt: skip
    y += text * 3.4
    for line in notes:
        items.append(Text(0, y, line, text, MUTED, anchor="start", layer="notes"))
        y += text * 1.4
    view = (-text, top_y - text * 2, width + 2 * text, y - top_y + text * 2)
    desc = (f"{_count(len(routes), 'routed connection')} and "
            f"{_count(len(flag_routes), 'net flag')} on {_count(len(entries), 'rack')}, "
            f"{' and '.join(faces)}, at {s.label}.")  # fmt: skip
    d = Drawing(view=view, units="mm", stroke=WEIGHTS_MM["duplex"] * k, font=text, title=head,
                desc=desc, styles=styles, layers=standard_layers())  # fmt: skip
    d.add(*items)
    sheet_rows = [rows[i] for i in sorted(ends)]
    return RackSheet(d, s, {i: tuple(p) for i, p in routes.items()}, flags, sheet_rows,
                     problems, details)  # fmt: skip


# --- helpers --------------------------------------------------------------------------------


def _count(n: int, what: str) -> str:
    return f"{n} {what}" + ("" if n == 1 else "s")


def _racks(doc: Trace, racks) -> list:
    if racks is None:
        return list(doc.racks)
    wanted = [racks] if isinstance(racks, str) else list(racks)
    out = []
    for w in wanted:
        found = [r for r in doc.racks if r.id == w or r.id.rpartition(".")[2] == w]
        if not found:
            raise KeyError(f"No rack “{w}” in the record.")
        if len(found) > 1:
            raise KeyError(f"“{w}” matches {', '.join(r.id for r in found)}; give the full "
                           "identifier.")  # fmt: skip
        out.append(found[0])
    return out


def _unit_top(rt, position: float, height_u: float) -> float:
    if rt.desc_units:
        return (position - rt.starting_unit) * RACK_UNIT_MM
    return (rt.top_unit + 1 - (position + height_u)) * RACK_UNIT_MM


def _flip(side: str) -> str:
    return "right" if side == "left" else "left"


def _plane_side(plane: str, planes: list[str]) -> str:
    return "right" if plane in planes and planes.index(plane) % 2 else "left"


def _panel_roles(doc: Trace) -> dict[str, str]:
    """E-5: each panel's role, from its front cabling: IC when a cord goes to equipment,
    XC when cords join it only to other panels."""
    panels = {p.name for r in doc.racks for p in r.devices
              if _is_panel(doc.device_type(p.device_type))}  # fmt: skip
    found: dict[str, set[str]] = {}
    for c in doc.connections:
        a = {port(t).device for t in c.a if port(t).side == "front"}
        b = {port(t).device for t in c.b if port(t).side == "front"}
        far_a = {port(t).device for t in c.b}
        far_b = {port(t).device for t in c.a}
        for here, far in ((a, far_a), (b, far_b)):
            for dev in here & panels:
                found.setdefault(dev, set()).update("XC" if f in panels else "IC" for f in far)
    return {d: "IC" if "IC" in kinds else "XC" for d, kinds in found.items()}


def _lay_out(dev: _Dev, num_w: float, text: float, pitch: float) -> None:
    """Ports as cells in banks right of the device's name, each bank labeled (E-2)."""
    left = num_w + RAIL_MM + text * 0.4
    right = num_w + RACK_WIDTH_MM - RAIL_MM - text * 0.3
    start = left + text_width(dev.label, text) + text * 0.8
    if not dev.templates:
        return
    labels = [_bank_label(t) for t in dev.templates]
    widths = [text_width(lab, text) + text * 0.6 for lab in labels]
    total = sum(t.count for t in dev.templates)
    room = right - start - sum(widths)
    if room / total < pitch:  # no room for bank labels too: drop them
        widths = [0.0] * len(widths)
        room = right - start
    cell = min(max(room / total, 0.0), 2 * text)
    dev.dense = cell < pitch
    x = start
    for t, lab, lw in zip(dev.templates, labels, widths, strict=True):
        if lw:
            dev.banks.append((x, lab))
        x += lw
        for name in t.names():
            dev.ports[name] = x + cell / 2
            dev.cells.append((x, cell))
            x += cell


def _lanes(cols, ends, dropped, frame_w: float, pitch: float) -> list[tuple[int, str]]:
    """Give each stub a lane in its device (left-edge packing of the stubs' spans), centered
    in the device; the ends with none left, as (connection, device)."""
    by_dev: dict[tuple[int, str], list[_End]] = {}
    for i, es in ends.items():
        if i in dropped:
            continue
        for e in es:
            by_dev.setdefault((e.col, e.dev), []).append(e)
    over = []
    for (n, name), es in by_dev.items():
        dev = cols[n].devices[name]
        spans = sorted(((0.0, e.x, e) if e.side == "left" else (e.x, frame_w, e) for e in es),
                       key=lambda s: (s[0], -s[1] if s[0] == 0 else s[1]))  # fmt: skip
        lanes = _pack(spans, pitch)
        room = max(1, int((dev.h - pitch) // pitch) + 1)
        used = max(lanes.values()) + 1
        for e, lane in lanes.items():
            if lane >= room:
                over.append((e.conn, name))
                continue
            n_used = min(used, room)
            e.lane_y = dev.y + dev.h / 2 + (lane - (n_used - 1) / 2) * pitch
    return over


def _media_key(media: str) -> str:
    return {"single-mode": "smf", "multimode": "mmf", "copper": "cu", "twinax": "cu",
            "active optical": "mmf"}.get(media, "smf")  # fmt: skip


def _strand(doc: Trace, plant, i: int) -> str:
    c = doc.connections[i]
    for t in (*c.a, *c.b):
        if plant.positions(port(t)) > 2:
            return "array"
    return "duplex"


def _plane_key(plane: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in plane.lower()) or "none"


def _styles(doc: Trace, rows, plant, colors, k: float) -> tuple[dict[str, Style], dict]:
    """Each connection's style name, and the styles: K-1 color by plane, K-3 dash by media,
    K-4 weight by strand class."""
    out: dict[str, Style] = {}
    names: dict[int, str] = {}
    for i, row in enumerate(rows):
        strand, media = _strand(doc, plant, i), _media_key(row["media"])
        name = f"trace-{_plane_key(row['plane'])}-{media}-{strand}"
        names[i] = name
        out[name] = Style(stroke=colors.get(row["plane"], INK), width=WEIGHTS_MM[strand] * k,
                          linetype="DASHED" if media == "mmf" else None,
                          dash=media == "cu", layer="cabling")  # fmt: skip
    return out, names


def _spec(doc: Trace, i: int, row: dict) -> str:
    """K-5: a connection's specification as text: connector and polish, media, polarity,
    length, and its jacket color in words (K-2)."""
    c = doc.connections[i]
    asm = assemblies().get(c.assembly) if c.assembly else None
    kind = c.type or (asm.type if asm else "")
    bits = []
    if asm:
        n = asm.profile.a_connectors
        plug = asm.a.label(asm.profile.a_positions)
        bits.append(f"{n}× {plug}" if n > 2 else plug)
    grade = kind.split("-")[-1].upper() if "-" in kind else kind.upper()
    if grade:
        bits.append(grade)
    if row["polarity"] and row["media"] not in ("copper", "twinax"):
        bits.append(row["polarity"])
    if row["length_m"]:
        bits.append(f"{row['length_m']:g} m")
    color = jacket(kind)
    if color:
        bits.append(f"{color[0].lower()} jacket")
    return " · ".join(bits)


def _rack_items(col: _Col, rt, num_w: float, text: float, k: float) -> list:
    """A rack's face: rails, unit numbers on both rails (E-3), plain devices (E-1) with their
    port banks (E-2)."""
    h = rt.u_height * RACK_UNIT_MM
    x = col.x
    out: list = [
        Rect(x + num_w, 0, RACK_WIDTH_MM, h, fill="#f4f4f2", stroke=MUTED, width=0.25 * k,
             layer="equipment"),
        Rect(x + num_w, 0, RAIL_MM, h, fill="#d6d5cf", stroke=MUTED, width=0.13 * k,
             layer="equipment"),
        Rect(x + num_w + RACK_WIDTH_MM - RAIL_MM, 0, RAIL_MM, h, fill="#d6d5cf", stroke=MUTED,
             width=0.13 * k, layer="equipment"),
    ]  # fmt: skip
    step = max(1, math.ceil(text * 1.1 / RACK_UNIT_MM))
    for j in range(rt.u_height):
        u = rt.starting_unit + j
        if (u - rt.starting_unit) % step and u != rt.top_unit:
            continue
        y = _unit_top(rt, u, 1) + RACK_UNIT_MM / 2
        size = min(text, RACK_UNIT_MM * step * 0.8)
        out.append(Text(x + num_w - text * 0.2, y, str(u), size, MUTED, anchor="end",
                        layer="equipment/labels"))  # fmt: skip
        out.append(Text(x + num_w + RACK_WIDTH_MM + text * 0.2, y, str(u), size, MUTED,
                        anchor="start", layer="equipment/labels"))  # fmt: skip
    for d in col.devices.values():
        meta = Meta.of(id=f"{col.face}-{col.rack}-{d.name}", kind="device", name=d.name)
        out.append(Rect(x + num_w + 0.6, d.y + 0.4, RACK_WIDTH_MM - 1.2, d.h - 0.8,
                        fill=EQUIPMENT["fill"], stroke=EQUIPMENT["stroke"], width=0.25 * k,
                        layer="equipment", title=d.label, meta=meta))  # fmt: skip
        size = min(text, d.h * 0.8)
        out.append(Text(x + num_w + RAIL_MM + text * 0.4, d.y + d.h / 2, d.label, size, INK,
                        anchor="start", layer="equipment/labels"))  # fmt: skip
        margin = min(d.h * 0.15, text * 0.3)
        for cx, cw in d.cells:
            out.append(Rect(x + cx + cw * 0.1, d.y + margin, cw * 0.8, d.h - 2 * margin,
                            fill="#ffffff", stroke=EQUIPMENT["stroke"], width=0.1 * k,
                            layer="equipment/ports"))  # fmt: skip
        for bx, label in d.banks:
            out.append(Text(x + bx, d.y + d.h / 2, label, size, MUTED, anchor="start",
                            layer="equipment/labels"))  # fmt: skip
    return out


def _badge(x: float, y: float, w: float, h: float, lines: list[str], text: float,
           i: int) -> list:  # fmt: skip
    """K-5: a connection's identifier and specification, on white, beside its gutter."""
    out: list = [Rect(x, y - h / 2, w, h, fill="#ffffff", stroke=MUTED, width=text * 0.04,
                      layer="cabling/labels")]  # fmt: skip
    out.append(
        Text(
            x + text * 0.4,
            y - text * 0.6,
            lines[0],
            text,
            INK,
            anchor="start",
            layer="cabling/labels",
            meta=Meta.of(id=f"badge-{i}", kind="badge"),
        )
    )
    out.append(Text(x + text * 0.4, y + text * 0.6, lines[1], text, MUTED, anchor="start",
                    layer="cabling/labels"))  # fmt: skip
    return out


def _flag(tip: Point, side: str, w: float, h: float, lines: list[str], text: float, style: Style,
          i: int, k: float) -> list:  # fmt: skip
    """F-1, F-2: a flag pointing off the sheet, naming the far port and the connection."""
    x, y = tip
    sign = 1 if side == "right" else -1
    point = h / 2
    pts = ((x, y - h / 2), (x + sign * (w - point), y - h / 2), (x + sign * w, y),
           (x + sign * (w - point), y + h / 2), (x, y + h / 2))  # fmt: skip
    tx = x + text * 0.4 if side == "right" else x - w + point + text * 0.4
    return [
        Polygon(pts, fill="#ffffff", stroke=style.stroke, width=0.25 * k, layer="cabling/labels",
                meta=Meta.of(id=f"flag-{i}-{side}-{round(y)}", kind="flag")),
        Text(tx, y - text * 0.6, lines[0], text, INK, anchor="start", layer="cabling/labels"),
        Text(tx, y + text * 0.6, lines[1], text, MUTED, anchor="start", layer="cabling/labels"),
    ]  # fmt: skip


def _segments(pts) -> list[tuple[Point, Point]]:
    return list(pairwise(pts))


def _cross(p: tuple[Point, Point], q: tuple[Point, Point]) -> Point | None:
    """Where a horizontal and a vertical run cross inside both, if they do."""
    (a, b), (c, d) = p, q
    if math.isclose(a[1], b[1]) and math.isclose(c[0], d[0]):
        h, v = (a, b), (c, d)
    elif math.isclose(a[0], b[0]) and math.isclose(c[1], d[1]):
        h, v = (c, d), (a, b)
    else:
        return None
    x, y = v[0][0], h[0][1]
    lo, hi = sorted((h[0][0], h[1][0]))
    vlo, vhi = sorted((v[0][1], v[1][1]))
    if lo + _EPS < x < hi - _EPS and vlo + _EPS < y < vhi - _EPS:
        return (x, y)
    return None


def _lines(paths, rows, styles, style_of, k: float, crossings: str) -> list:
    """The connections' lines in order, each over those before it: a white casing under the
    upper line where two cross, or a gap in the lower (G-4)."""
    cuts: dict[int, list[tuple[int, Point, float]]] = {n: [] for n in range(len(paths))}
    casings: dict[int, list] = {n: [] for n in range(len(paths))}
    for n, (i, pts) in enumerate(paths):
        style = styles[style_of[i]]
        for m in range(n):
            j, other = paths[m]
            low = styles[style_of[j]]
            for seg in _segments(pts):
                for t, oseg in enumerate(_segments(other)):
                    at = _cross(seg, oseg)
                    if at is None:
                        continue
                    gap = CASING_MM * k + style.width / 2
                    if crossings == "break":
                        cuts[m].append((t, at, gap))
                        continue
                    half = gap + low.width / 2
                    (_, y1), (_, y2) = seg
                    if math.isclose(y1, y2):
                        line = (at[0] - half, at[1], at[0] + half, at[1])
                    else:
                        line = (at[0], at[1] - half, at[0], at[1] + half)
                    casings[n].append(Line(*line, "#ffffff", style.width + 2 * CASING_MM * k,
                                           layer="cabling"))  # fmt: skip
    out: list = []
    for n, (i, pts) in enumerate(paths):
        row = rows[i]
        meta = Meta.of(id=f"connection-{i}-{n}", kind="cable", connection=i, label=row["id"])
        title = f"{row['id']} · {row['a']} to {row['b']}"
        out += casings[n]
        for piece in _cut(pts, cuts[n]):
            out.append(Polyline(tuple(piece), style=style_of[i], title=title, meta=meta,
                                layer="cabling"))  # fmt: skip
            meta = Meta()
    return out


def _cut(pts, cuts) -> list[list[Point]]:
    """A polyline with a gap at each cut: (segment index, point, half gap)."""
    if not cuts:
        return [list(pts)]
    pieces: list[list[Point]] = [[pts[0]]]
    for s, (a, b) in enumerate(_segments(pts)):
        length = math.dist(a, b)
        here = sorted((math.dist(a, p), g) for t, p, g in cuts if t == s)
        for d, g in here:
            if length == 0:
                continue
            f0, f1 = max(d - g, 0) / length, min(d + g, length) / length
            pieces[-1].append((a[0] + (b[0] - a[0]) * f0, a[1] + (b[1] - a[1]) * f0))
            pieces.append([(a[0] + (b[0] - a[0]) * f1, a[1] + (b[1] - a[1]) * f1)])
        pieces[-1].append(b)
    return [p for p in pieces if len(p) > 1 and any(not math.isclose(math.dist(p[0], q), 0)
                                                    for q in p[1:])]  # fmt: skip


def _notes(doc: Trace, s: Scale, pitch_mm: float, bus: str, details, entries, types,
           roles) -> list[str]:  # fmt: skip
    """S-5: what departs from the defaults, and the key to the sheet."""
    out = [
        f"Scale {s.label}. Tracks {pitch_mm:g} mm apart on the printed sheet."
        + ("" if pitch_mm == PITCH_MM else f" (TRACE default {PITCH_MM:g} mm.)")
    ]
    out.append("Gutters by plane (C-5)." if doc.gutters == "plane"
               else "Gutters on the side of each connection's far end (C-5).")  # fmt: skip
    out.append("Bus over the racks (overhead pathway)." if bus == "top"
               else "Bus under the racks (underfloor pathway).")  # fmt: skip
    if any(types[e.rack_type].desc_units for e in entries):
        out.append("Units numbered from the top (ID-4).")
    if roles:
        out.append("IC: interconnect panel. XC: cross-connect panel (E-5).")
    out.append("Solid: single-mode. Long dash: multimode. Short dash: copper or twinax (K-3).")
    if details:
        out.append(f"Port-patch detail sheet needed (V-2): {', '.join(details)}.")
    return out


__all__ = ["Flag", "RackSheet", "over_equipment", "rack_sheet", "turns"]
