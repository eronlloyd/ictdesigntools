"""Floor plans: the floor, its grids and spaces, and racks placed on it in rows.

A ``Floor`` comes first, before any rack: its outline, what nothing may stand on (``Keepout``:
columns, shafts, door swings, electrical gear), how much load it carries (``Structure``), its
heights, and its ``Grid``\\s: a raised-floor tile grid lettered and numbered as TIA-606 locates
racks (``AJ05``), and the building's column grid. ``Floor.area_m2`` and ``net_area_m2`` give the
areas, and ``capacity`` finds the rows a rack type fits in, with its clearances, before any
rack is placed.

``Space`` marks a functional area as TIA-942 and TIA-569 name them (an MDA, HDA, ZDA or EDA,
an entrance room, a telecommunications room or enclosure, a work area): an outline on the
floor, with heights for a volume. ``RackGroup`` and ``RackRole`` organize racks as NetBox does,
with its status, tenant, tags and facility ID on each ``PlacedRack``.

A ``Layout`` holds the floor, its spaces, its pathways and the placed racks. ``Layout.row``
places a row of racks side by side, facing one way, as one rack group; ``Layout.check`` finds
racks off the floor, on a keepout, overlapping, in another's clearance, off the tile grid, out
of line with their row, outside their space, over the floor's load rating or with no pathway
over them; ``floor_plan`` draws it all.

Plan coordinates are mm, x to the east and y to the south (down the page, as in SVG), with
north up. Racks face north, south, east or west.

>>> floor = Floor("Computer room", rect(0, 0, 9600, 7200), grids=(Grid(),))
>>> floor.area_m2
69.12
>>> floor.grids[0].location(650, 1250)
'AB03'
"""

from dataclasses import dataclass, field, replace
from math import floor as _floor
from math import isclose

from ..draw import (
    INK,
    MUTED,
    Circle,
    Dim,
    Drawing,
    Line,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    fit_size,
    standard_layers,
    text_width,
)
from .clearances import Clearance, zones
from .rack_views import frame
from .racks import Rack, check

Point = tuple[float, float]
Box = tuple[float, float, float, float]  # x0, y0, x1, y1

FACINGS = {"north": (0.0, -1.0), "south": (0.0, 1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}
STATUSES = ("planned", "reserved", "available", "active", "deprecated")  # NetBox rack status
G = 9.80665


def rect(x: float, y: float, w: float, h: float) -> tuple[Point, ...]:
    """A rectangle as an outline (clockwise on the page)."""
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def polygon_area(points) -> float:
    """Area of a simple polygon in the units squared (shoelace)."""
    s = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def _inside(p: Point, poly) -> bool:
    """Point in polygon (even-odd), points on an edge counted inside."""
    x, y = p
    n = len(poly)
    hit = False
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (
            min(x1, x2) - 1e-6 <= x <= max(x1, x2) + 1e-6
            and min(y1, y2) - 1e-6 <= y <= max(y1, y2) + 1e-6
            and isclose((x2 - x1) * (y - y1), (y2 - y1) * (x - x1), abs_tol=1e-3)
        ):
            return True  # on the edge  # fmt: skip
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def _bbox(points) -> Box:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _overlap(a: Box, b: Box, tol: float = 1e-6) -> bool:
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


def _box_in(b: Box, poly) -> bool:
    """A box wholly inside a polygon: its corners and middle inside, and no polygon corner
    strictly inside it (enough for the orthogonal outlines of rooms)."""
    x0, y0, x1, y1 = b
    pts = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2))
    if not all(_inside(p, poly) for p in pts):
        return False
    return not any(x0 + 1e-6 < px < x1 - 1e-6 and y0 + 1e-6 < py < y1 - 1e-6 for px, py in poly)


def _cut(poly, v: float, vertical: bool) -> list[tuple[float, float]]:
    """The spans of the line x = ``v`` (``vertical``) or y = ``v`` inside a polygon."""
    hits = []
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        a1, b1, a2, b2 = (x1, y1, x2, y2) if vertical else (y1, x1, y2, x2)
        if (a1 <= v < a2) or (a2 <= v < a1):
            hits.append(b1 + (v - a1) * (b2 - b1) / (a2 - a1))
    hits.sort()
    return list(zip(hits[::2], hits[1::2], strict=False))


# --- the floor -----------------------------------------------------------------------------


def _letters(n: int) -> str:
    """0 -> AA, 1 -> AB, 25 -> AZ, 26 -> BA: two letters, as TIA-606 grids are lettered."""
    if not 0 <= n < 26 * 26:
        raise ValueError("A grid has at most 676 lettered lines.")
    return chr(65 + n // 26) + chr(65 + n % 26)


@dataclass(frozen=True, slots=True)
class Grid:
    """A rectangular grid on the floor from ``origin``, ``pitch`` apart (``pitch_y`` across,
    if different). ``kind`` ``"tiles"`` is a raised-floor or planning grid, lettered along x
    from ``first`` (``AA``) and numbered along y from 1, as TIA-606 locates a rack by the tile
    under its front right corner; ``"columns"`` is a building column grid, numbered along x and
    lettered A, B, C … along y."""

    name: str = "Floor tiles"
    origin: Point = (0.0, 0.0)
    pitch: float = 600.0
    pitch_y: float | None = None
    kind: str = "tiles"
    first: int = 0  # index of the first lettered line: 0 is AA

    def __post_init__(self):
        if self.pitch <= 0 or (self.pitch_y is not None and self.pitch_y <= 0):
            raise ValueError("A grid's pitch must be positive.")
        if self.kind not in ("tiles", "columns"):
            raise ValueError("A grid's kind is tiles or columns.")

    @property
    def py(self) -> float:
        return self.pitch_y or self.pitch

    def cell(self, x: float, y: float) -> tuple[int, int]:
        """The cell (column, row) holding a point, from 0."""
        return (_floor((x - self.origin[0]) / self.pitch + 1e-9),
                _floor((y - self.origin[1]) / self.py + 1e-9))  # fmt: skip

    def x_label(self, i: int) -> str:
        return _letters(self.first + i) if self.kind == "tiles" else str(i + 1)

    def y_label(self, j: int) -> str:
        if self.kind == "tiles":
            return f"{j + 1:02d}"
        return chr(65 + j) if j < 26 else _letters(j - 26)  # A … Z, then AA, AB …

    def location(self, x: float, y: float) -> str:
        """The grid location of a point: ``AB03`` for tiles (column AB, row 3), ``B-3`` for a
        column grid (the bay south-east of column line 3 and grid line B)."""
        i, j = self.cell(x, y)
        if self.kind == "tiles":
            return f"{self.x_label(i)}{self.y_label(j)}"
        return f"{self.y_label(j)}-{self.x_label(i)}"

    def point(self, location: str) -> Point:
        """The north-west corner of a tile, from its location (``AB03``)."""
        if self.kind != "tiles" or len(location) < 3 or not location[:2].isalpha():
            raise ValueError(f"“{location}” is not a tile location such as AB03.")
        a, b = (ord(c) - 65 for c in location[:2].upper())
        i = a * 26 + b - self.first
        j = int(location[2:]) - 1
        return self.origin[0] + i * self.pitch, self.origin[1] + j * self.py

    def snap(self, v: float, axis: int = 0) -> float:
        """The nearest grid line to ``v`` along x (``axis`` 0) or y (1)."""
        o, p = (self.origin[0], self.pitch) if axis == 0 else (self.origin[1], self.py)
        return o + round((v - o) / p) * p

    def on_line(self, v: float, axis: int = 0, tol: float = 1.0) -> bool:
        return abs(self.snap(v, axis) - v) <= tol

    def lines(self, box: Box) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
        """The grid lines crossing ``box``: (index, x) and (index, y)."""
        x0, y0, x1, y1 = box
        i0, j0 = self.cell(x0, y0)
        i1, j1 = self.cell(x1, y1)
        xs = [(i, self.origin[0] + i * self.pitch) for i in range(i0, i1 + 2)]
        ys = [(j, self.origin[1] + j * self.py) for j in range(j0, j1 + 2)]
        return ([(i, x) for i, x in xs if x0 - 1e-6 <= x <= x1 + 1e-6],
                [(j, y) for j, y in ys if y0 - 1e-6 <= y <= y1 + 1e-6])  # fmt: skip


@dataclass(frozen=True, slots=True)
class Keepout:
    """Where nothing may stand: a ``column``, ``shaft``, ``door`` swing, ``electrical`` gear,
    the ``working-space`` in front of it (``clearances.working_space``), cooling ``equipment``,
    or anything ``other``. With a height range above the finished floor it is overhead (or
    under the floor): a ``lighting`` fixture, a ``sprinkler`` head (``z_min_mm`` at its
    deflector), a ``duct``, a ``beam``, ``plumbing``. Only keepouts that start at the floor
    keep racks off it; the others are checked against pathways and coordination zones."""

    name: str
    outline: tuple[Point, ...]
    kind: str = "other"
    z_min_mm: float = 0.0
    z_max_mm: float | None = None  # None: up to the ceiling

    @property
    def on_floor(self) -> bool:
        return self.z_min_mm <= 0 and (self.z_max_mm is None or self.z_max_mm > 0)


@dataclass(frozen=True, slots=True)
class Structure:
    """What the floor carries: a uniformly distributed load (kN/m²), and for a raised floor the
    concentrated load one point of a tile carries (kN), the rolling load a wheel may bring
    across it (kN), its height and tile size. A rack stands on (and rolls in on) ``casters``
    points, which share its weight."""

    distributed_kn_m2: float = 7.2  # 150 lb/ft², a common rating for equipment rooms
    concentrated_kn: float | None = None
    rolling_kn: float | None = None
    raised_floor_mm: float | None = None
    tile_mm: float | None = None
    casters: int = 4
    source: str = ""


@dataclass
class Floor:
    """A floor (a NetBox location): its ``outline``, ``keepouts``, ``structure``, the clear
    ``ceiling_mm`` above the finished floor, and its ``grids`` (the first is the tile grid)."""

    name: str
    outline: tuple[Point, ...]
    keepouts: list[Keepout] = field(default_factory=list)
    structure: Structure = field(default_factory=Structure)
    ceiling_mm: float = 3000.0
    grids: tuple[Grid, ...] = ()
    code: str = ""  # TIA-606 floor and space, such as 1DC: racks are named 1DC.AJ06

    @property
    def area_m2(self) -> float:
        return round(polygon_area(self.outline) / 1e6, 3)

    @property
    def net_area_m2(self) -> float:
        """The area less the keepouts on it."""
        kept = sum(polygon_area(k.outline) for k in self.keepouts if k.on_floor)
        return round((polygon_area(self.outline) - kept) / 1e6, 3)

    @property
    def bounds(self) -> Box:
        return _bbox(self.outline)

    @property
    def tiles(self) -> Grid | None:
        return next((g for g in self.grids if g.kind == "tiles"), None)

    def free(self, b: Box) -> bool:
        """``b`` is on the floor and clear of every keepout."""
        return _box_in(b, self.outline) and not any(
            _overlap(b, _bbox(k.outline)) for k in self.keepouts if k.on_floor
        )


# --- spaces and rack organization ----------------------------------------------------------

SPACE_KINDS = {
    "entrance-room": ("ER", "Entrance room", "#f6e7c8"),
    "mda": ("MDA", "Main distribution area", "#dbe9f8"),
    "ida": ("IDA", "Intermediate distribution area", "#dcefe9"),
    "hda": ("HDA", "Horizontal distribution area", "#e6e1f6"),
    "zda": ("ZDA", "Zone distribution area", "#f7e1e9"),
    "eda": ("EDA", "Equipment distribution area", "#edf3dc"),
    "equipment-room": ("ER", "Equipment room", "#f6e7c8"),
    "telecommunications-room": ("TR", "Telecommunications room", "#dbe9f8"),
    "telecommunications-enclosure": ("TE", "Telecommunications enclosure", "#e6e1f6"),
    "work-area": ("WA", "Work area", "#eeeeea"),
    "computer-room": ("CR", "Computer room", "#f4f4f0"),
    "electrical-room": ("ELEC", "Electrical room", "#f8e3d4"),
    "mechanical-room": ("MECH", "Mechanical room", "#d9eef0"),
    "other": ("SUP", "Support space", "#ececec"),
}  # TIA-942 data center areas, TIA-568/569 premises spaces, then the building's other rooms


@dataclass
class Space:
    """A functional area: ``kind`` one of ``SPACE_KINDS``, an ``outline`` on the floor, and
    the volume from ``floor_mm`` to ``ceiling_mm`` above the finished floor (``None``: the
    floor's ceiling). ``parent`` nests it (an MDA inside a computer room)."""

    kind: str
    name: str
    outline: tuple[Point, ...]
    floor_mm: float = 0.0
    ceiling_mm: float | None = None
    parent: Space | None = None
    served_by: Space | None = None  # the space its cabling comes from (an HDA's MDA)
    min_area_m2: float | None = None  # a size the design or a standard sets for it

    def __post_init__(self):
        if self.kind not in SPACE_KINDS:
            raise ValueError(f"Unknown space kind “{self.kind}”; one of {', '.join(SPACE_KINDS)}.")

    @property
    def abbreviation(self) -> str:
        return SPACE_KINDS[self.kind][0]

    @property
    def area_m2(self) -> float:
        return round(polygon_area(self.outline) / 1e6, 3)

    def holds(self, b: Box) -> bool:
        return _box_in(b, self.outline)

    def within(self, other: Space) -> bool:
        """This space is ``other`` or nested in it."""
        s: Space | None = self
        while s is not None:
            if s is other:
                return True
            s = s.parent
        return False


# Which spaces each kind may be cabled from, as TIA-942 and TIA-568 arrange them: an EDA from an
# HDA, a ZDA (on its way from an HDA) or straight from an MDA; a ZDA from an HDA or MDA; an HDA
# from an MDA or IDA; an IDA from an MDA; an MDA from the entrance room. A TR from the ER, a TE
# from a TR or the ER, a work area from a TR or TE.
SERVED_BY = {
    "eda": ("hda", "zda", "mda", "ida"),
    "zda": ("hda", "mda", "ida"),
    "hda": ("mda", "ida"),
    "ida": ("mda",),
    "mda": ("entrance-room",),
    "entrance-room": (),
    "equipment-room": ("entrance-room",),
    "telecommunications-room": ("equipment-room", "entrance-room"),
    "telecommunications-enclosure": ("telecommunications-room", "equipment-room"),
    "work-area": ("telecommunications-room", "telecommunications-enclosure"),
    "computer-room": (),
    "electrical-room": (),
    "mechanical-room": (),
    "other": (),
}


@dataclass(frozen=True, slots=True)
class RackGroup:
    """A NetBox rack group: racks placed together, such as a row or lineup."""

    slug: str
    name: str
    color: str = "#898781"


@dataclass(frozen=True, slots=True)
class RackRole:
    """A NetBox rack role: what the rack is for."""

    slug: str
    name: str
    color: str = "#898781"


@dataclass
class PlacedRack:
    """A rack on the floor: the north-west corner of its footprint at (``x``, ``y``), its
    front to ``facing``, and the NetBox fields that organize it."""

    rack: Rack
    x: float
    y: float
    facing: str = "south"
    group: RackGroup | None = None
    role: RackRole | None = None
    status: str = "planned"
    tenant: str = ""
    tags: tuple[str, ...] = ()
    facility_id: str = ""
    space: Space | None = None
    clearance: Clearance | None = None

    def __post_init__(self):
        if self.facing not in FACINGS:
            raise ValueError(f"Facing must be one of {', '.join(FACINGS)}, not “{self.facing}”.")
        if self.status not in STATUSES:
            raise ValueError(f"Status must be one of {', '.join(STATUSES)}.")

    @property
    def size(self) -> tuple[float, float]:
        """The footprint's extent along x and y."""
        f = frame(self.rack.rack_type)
        return (f.width, f.depth) if self.facing in ("north", "south") else (f.depth, f.width)

    @property
    def box(self) -> Box:
        w, h = self.size
        return self.x, self.y, self.x + w, self.y + h

    def _axes(self) -> tuple[Point, Point, Point]:
        """Front-left corner, the direction to the rack's right and to its rear, as seen
        from in front of it."""
        fx, fy = FACINGS[self.facing]
        right = {
            "south": (1.0, 0.0),
            "north": (-1.0, 0.0),
            "east": (0.0, -1.0),
            "west": (0.0, 1.0),
        }[self.facing]  # viewer's right, looking at the front
        x0, y0, x1, y1 = self.box
        corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        fl = max(
            corners,
            key=lambda c: (c[0] * fx + c[1] * fy) * 1e6 - (c[0] * right[0] + c[1] * right[1]),
        )
        return fl, right, (-fx, -fy)

    def local(self, u: float, t: float) -> Point:
        """Plan point ``u`` mm to the rack's right of its front-left corner and ``t`` mm back."""
        (x, y), r, b = self._axes()
        return x + u * r[0] + t * b[0], y + u * r[1] + t * b[1]

    @property
    def front_right(self) -> Point:
        f = frame(self.rack.rack_type)
        return self.local(f.width, 0.0)

    @property
    def front_edge(self) -> tuple[Point, Point]:
        f = frame(self.rack.rack_type)
        return self.local(0.0, 0.0), self.local(f.width, 0.0)

    def zones(self) -> list[tuple[str, Box]]:
        """The clearance zones in plan, by side."""
        if not self.clearance:
            return []
        f = frame(self.rack.rack_type)
        out = []
        for z in zones(f.width, f.depth, self.clearance):
            a, b = self.local(z.x, z.y), self.local(z.x + z.w, z.y + z.h)
            out.append((z.side, (min(a[0], b[0]), min(a[1], b[1]),
                                 max(a[0], b[0]), max(a[1], b[1]))))  # fmt: skip
        return out

    @property
    def weight_kg(self) -> float:
        return check(self.rack).weight_kg + (self.rack.rack_type.weight_kg or 0.0)

    @property
    def load_kn_m2(self) -> float:
        """The rack's weight spread over its footprint."""
        w, h = self.size
        return self.weight_kg * G / 1000 / (w * h / 1e6)


@dataclass(frozen=True, slots=True)
class Pathway:
    """A cable pathway over or under the floor: a run of ``points`` (its centerline, square
    turns), ``width_mm`` wide, its underside ``elevation_mm`` above the finished floor (negative
    under a raised floor). ``kind`` is ``overhead`` or ``underfloor``; ``service`` is
    ``telecom`` or ``power`` (a busway, a power tray), kept apart by the layout's
    ``power_separation_mm``. ``depth_mm`` is its height, for sections."""

    name: str
    points: tuple[Point, ...]
    width_mm: float = 300.0
    elevation_mm: float = 2700.0
    kind: str = "overhead"
    service: str = "telecom"
    depth_mm: float = 100.0

    def boxes(self) -> list[Box]:
        h = self.width_mm / 2
        out = []
        for (x1, y1), (x2, y2) in zip(self.points, self.points[1:], strict=False):
            out.append((min(x1, x2) - h, min(y1, y2) - h, max(x1, x2) + h, max(y1, y2) + h))
        return out


@dataclass(frozen=True, slots=True)
class Problem:
    """Something in a layout that does not fit or line up: its ``kind``, a ``message`` and the
    indexes of the ``racks`` concerned. ``warning`` marks advice rather than a mistake."""

    kind: str  # floor, keepout, overlap, clearance, grid, alignment, space, hierarchy, load,
    # pathway, separation, airflow
    message: str
    racks: tuple[int, ...] = ()

    @property
    def warning(self) -> bool:
        return self.kind in ("grid", "pathway", "airflow")


@dataclass
class Layout:
    """A floor with its spaces, placed racks, pathways and perforated tiles, and (from
    ``spaces.hall``) its aisle containment, coordination zones and the heights its checks
    keep. ``check`` finds what does not fit; ``floor_plan`` draws it."""

    floor: Floor
    spaces: list[Space] = field(default_factory=list)
    racks: list[PlacedRack] = field(default_factory=list)
    pathways: list[Pathway] = field(default_factory=list)
    name: str = ""
    perforated: list[Point] = field(default_factory=list)  # perforated tiles, by a point on each
    power_separation_mm: float | None = None  # least gap between power and telecom pathways
    containment: list = field(default_factory=list)  # spaces.hall.Containment
    zones: list = field(default_factory=list)  # spaces.hall.CoordinationZone
    heights: object = None  # spaces.hall.Heights; None: its defaults

    def place(self, rack: Rack, x: float, y: float, **kw) -> PlacedRack:
        p = PlacedRack(rack, x, y, **kw)
        self.racks.append(p)
        return p

    def row(
        self,
        racks: list[Rack],
        start: Point,
        facing: str = "south",
        group: RackGroup | None = None,
        gap: float = 0.0,
        **kw,
    ) -> list[PlacedRack]:
        """Racks side by side from ``start`` (the north-west corner of the row's footprint),
        eastward for a row facing north or south and southward for one facing east or west,
        ``gap`` mm apart; each takes ``group`` and the other ``PlacedRack`` fields in ``kw``."""
        x, y = start
        out = []
        for rack in racks:
            p = self.place(rack, x, y, facing=facing, group=group, **kw)
            w, h = p.size
            if facing in ("north", "south"):
                x += w + gap
            else:
                y += h + gap
            out.append(p)
        return out

    def select(
        self,
        group: str | None = None,
        role: str | None = None,
        status: str | None = None,
        tag: str | None = None,
        space: str | None = None,
    ) -> list[PlacedRack]:
        """Racks by group, role, status, tag or space (slugs and names)."""

        def ok(p: PlacedRack) -> bool:
            return ((group is None or (p.group and group in (p.group.slug, p.group.name)))
                    and (role is None or (p.role and role in (p.role.slug, p.role.name)))
                    and (status is None or p.status == status)
                    and (tag is None or tag in p.tags)
                    and (space is None or (p.space and space == p.space.name)))  # fmt: skip

        return [p for p in self.racks if ok(p)]

    def location(self, p: PlacedRack) -> str:
        """The rack's TIA-606 grid location: the tile under its front right corner."""
        g = self.floor.tiles
        if not g:
            return ""
        # the tile the corner rests on: a hair inside the footprint from the corner
        x, y = p.local(frame(p.rack.rack_type).width - 1, 1)
        return g.location(x, y)

    def identifier(self, p: PlacedRack) -> str:
        """The rack's TIA-606 identifier: the floor's code and its grid location (``1DC.AJ06``),
        or the location alone when the floor has no code."""
        from ..identifiers import Rack as RackId
        from ..identifiers import Space as SpaceId

        loc = self.location(p)
        if not loc:
            return ""
        x = "".join(c for c in loc if c.isalpha())
        return str(RackId(x, loc[len(x) :], SpaceId(self.floor.code) if self.floor.code else None))

    def label(self, p: PlacedRack) -> str:
        return p.rack.name or self.location(p) or p.rack.label

    def perforate(self, per_rack: int = 1) -> list[Point]:
        """Perforated tiles in every cold aisle: the tiles in front of each rack, ``per_rack``
        rows deep, added to ``perforated`` and returned. Rows facing east or west get theirs
        too."""
        if not self.floor.tiles:
            raise ValueError("Perforated tiles need a tile grid.")
        found = _perforations(self, per_rack)
        if any(p.facing in ("east", "west") for p in self.racks):
            found += [pt for pt in _swap(_perforations(_transposed(self), per_rack))
                      if pt not in found]  # fmt: skip
        self.perforated += [pt for pt in found if pt not in self.perforated]
        return found

    def check(self) -> list[Problem]:
        """Everything that does not fit or line up; ``Problem.warning`` marks advice."""
        fl = self.floor
        out: list[Problem] = []
        names = [self.label(p) for p in self.racks]
        for i, p in enumerate(self.racks):
            b = p.box
            if not _box_in(b, fl.outline):
                out.append(Problem("floor", f"{names[i]} is not wholly on the floor.", (i,)))
            for k in fl.keepouts:
                if k.on_floor and _overlap(b, _bbox(k.outline)):
                    out.append(Problem("keepout", f"{names[i]} stands on {k.name}.", (i,)))
            for j in range(i + 1, len(self.racks)):
                if _overlap(b, self.racks[j].box):
                    out.append(Problem("overlap", f"{names[i]} overlaps {names[j]}.", (i, j)))
            for side, z in p.zones():
                hits = [names[j] for j, q in enumerate(self.racks) if j != i
                        and _overlap(z, q.box)]  # fmt: skip
                hits += [k.name for k in fl.keepouts
                         if k.on_floor and _overlap(z, _bbox(k.outline))]  # fmt: skip
                if hits:
                    out.append(Problem("clearance", f"{names[i]}: {side} clearance is blocked "
                                       f"by {', '.join(hits)}.", (i,)))  # fmt: skip
                elif not _box_in(z, fl.outline):
                    out.append(Problem("clearance", f"{names[i]}: {side} clearance runs past "
                                       "the floor's edge.", (i,)))  # fmt: skip
            g = fl.tiles
            if g:
                (ax, ay), _ = p.front_edge
                if (p.facing in ("north", "south") and not g.on_line(ay, 1)) or (
                    p.facing in ("east", "west") and not g.on_line(ax, 0)
                ):
                    out.append(Problem("grid", f"{names[i]}: front is not on a tile edge.", (i,)))
            if p.space and not p.space.holds(b):
                out.append(Problem("space", f"{names[i]} is not wholly in {p.space.name}.", (i,)))
            if p.load_kn_m2 > fl.structure.distributed_kn_m2:
                out.append(Problem("load", f"{names[i]}: {p.load_kn_m2:.1f} kN/m² over its "
                                   f"footprint is more than the floor's "
                                   f"{fl.structure.distributed_kn_m2:g} kN/m².", (i,)))  # fmt: skip
            telecom = [w for w in self.pathways if w.service != "power"]
            if self.pathways and not any(
                _overlap(_grow(b, 50), pb) for w in telecom for pb in w.boxes()
            ):
                out.append(Problem("pathway", f"{names[i]} has no pathway over or under it.",
                                   (i,)))  # fmt: skip
        out += self._check_more(names)
        from .hall import check_heights

        out += check_heights(self, names)
        groups: dict[str, list[int]] = {}
        for i, p in enumerate(self.racks):
            if p.group:
                groups.setdefault(p.group.slug, []).append(i)
        for slug, idx in groups.items():
            fronts = {round(self.racks[i].front_edge[0][1 if self.racks[i].facing in
                                                         ("north", "south") else 0])
                      for i in idx}  # fmt: skip
            facings = {self.racks[i].facing for i in idx}
            if len(fronts) > 1 or len(facings) > 1:
                out.append(Problem("alignment", f"Row {slug}: fronts are not in one line.",
                                   tuple(idx)))  # fmt: skip
        return out

    def _check_more(self, names: list[str]) -> list[Problem]:
        """Point and rolling loads, tile seams, spaces, perforated tiles and separation."""
        fl, st = self.floor, self.floor.structure
        out: list[Problem] = []
        g = fl.tiles
        for i, p in enumerate(self.racks):
            per_caster = p.weight_kg * G / 1000 / max(st.casters, 1)
            if st.concentrated_kn and per_caster > st.concentrated_kn:
                out.append(
                    Problem(
                        "load",
                        f"{names[i]}: {per_caster:.2f} kN on each of "
                        f"{st.casters} casters is more than a tile's "
                        f"{st.concentrated_kn:g} kN concentrated load.",
                        (i,),
                    )
                )
            if st.rolling_kn and per_caster > st.rolling_kn:
                out.append(Problem("load", f"{names[i]}: {per_caster:.2f} kN a caster is more "
                                   f"than the {st.rolling_kn:g} kN rolling load; roll it in "
                                   "empty or over plates.", (i,)))  # fmt: skip
            if g:
                w = p.size[0] if p.facing in ("north", "south") else p.size[1]
                pitch = g.pitch if p.facing in ("north", "south") else g.py
                edge = p.box[0] if p.facing in ("north", "south") else p.box[1]
                axis = 0 if p.facing in ("north", "south") else 1
                if abs(w / pitch - round(w / pitch)) < 1e-6 and not g.on_line(edge, axis):
                    out.append(Problem("grid", f"{names[i]} straddles a tile seam: its sides "
                                       "are off the tile lines.", (i,)))  # fmt: skip
        # spaces: overlaps, size and the cabling hierarchy
        for a, sa in enumerate(self.spaces):
            for sb in self.spaces[a + 1 :]:
                if sa.within(sb) or sb.within(sa):
                    continue
                if _overlap(_bbox(sa.outline), _bbox(sb.outline)):
                    out.append(Problem("space", f"{sa.name} and {sb.name} overlap."))
            if sa.min_area_m2 and sa.area_m2 < sa.min_area_m2:
                out.append(Problem("space", f"{sa.name} is {sa.area_m2:g} m², less than the "
                                   f"{sa.min_area_m2:g} m² it needs."))  # fmt: skip
            allowed = SERVED_BY[sa.kind]
            sources = " or ".join(SPACE_KINDS[k][0] for k in allowed) or "no other space"
            if sa.served_by is not None and sa.served_by.kind not in allowed:
                by = sa.served_by
                out.append(Problem("hierarchy", f"{sa.name} ({sa.abbreviation}) is cabled from "
                                   f"{by.name} ({by.abbreviation}), but {sa.abbreviation}s are "
                                   f"cabled from {sources}."))  # fmt: skip
            elif sa.served_by is None and allowed and any(s.kind in allowed for s in self.spaces):
                out.append(Problem("hierarchy", f"{sa.name} ({sa.abbreviation}) has no space "
                                   "it is cabled from."))  # fmt: skip
        # perforated tiles belong in cold aisles
        cold = [box for *_, kind, _, box in self.aisles() if kind == "cold"]
        for x, y in self.perforated:
            if not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in cold):
                where = g.location(x, y) if g else f"({x:g}, {y:g})"
                out.append(Problem("airflow", f"Perforated tile {where} is not in a cold aisle."))
        # telecom kept apart from power
        if self.power_separation_mm:
            power = [w for w in self.pathways if w.service == "power"]
            telecom = [w for w in self.pathways if w.service != "power"]
            for a in telecom:
                for b in power:
                    gap = _pathway_gap(a, b)
                    if gap < self.power_separation_mm:
                        out.append(Problem("separation", f"{a.name} is {gap:g} mm from "
                                           f"{b.name}; keep {self.power_separation_mm:g} mm "
                                           "between telecom and power."))  # fmt: skip
        # rows facing each other should start and end together
        for a, b, kind, _, _ in self.aisles():
            ra = [p for p in self.racks if p.group and p.group.slug == a]
            rb = [p for p in self.racks if p.group and p.group.slug == b]
            k = 0 if ra[0].facing in ("north", "south") else 1  # the axis the rows run along
            ends_a = (min(p.box[k] for p in ra), max(p.box[k + 2] for p in ra))
            ends_b = (min(p.box[k] for p in rb), max(p.box[k + 2] for p in rb))
            if any(abs(u - v) > 1 for u, v in zip(ends_a, ends_b, strict=True)):
                out.append(Problem("alignment", f"Rows {a} and {b} across the {kind} aisle do "
                                   "not start and end together.",
                                   tuple(self.racks.index(p) for p in ra + rb)))  # fmt: skip
        return out

    def aisles(self) -> list[tuple[str, str, str, float, Box]]:
        """Aisles between neighboring rows: the two groups (the north one first, or the west
        one for rows facing east and west), ``cold`` where their fronts face each other and
        ``hot`` where their rears do, the aisle's width and its extent."""
        out = _aisles(self)
        if any(p.facing in ("east", "west") for p in self.racks):
            out += [(a, b, kind, w, (box[1], box[0], box[3], box[2]))
                    for a, b, kind, w, box in _aisles(_transposed(self))]  # fmt: skip
        return out


def _aisles(layout: Layout) -> list[tuple[str, str, str, float, Box]]:
    """The aisles between rows facing north and south, as ``Layout.aisles`` gives them."""
    out = []
    rows: dict[str, list[PlacedRack]] = {}
    for p in layout.racks:
        if p.group and p.facing in ("north", "south"):
            rows.setdefault(p.group.slug, []).append(p)
    kinds = {("south", "north"): "cold", ("north", "south"): "hot"}
    for a, ra in rows.items():
        for b, rb in rows.items():
            kind = kinds.get((ra[0].facing, rb[0].facing))
            if not kind:
                continue
            ya = max(p.box[3] for p in ra)
            yb = min(p.box[1] for p in rb)
            x0 = max(min(p.box[0] for p in ra), min(p.box[0] for p in rb))
            x1 = min(max(p.box[2] for p in ra), max(p.box[2] for p in rb))
            if yb <= ya or x1 <= x0:
                continue
            if not any(_overlap(p.box, (x0, ya, x1, yb)) for p in layout.racks):
                out.append((a, b, kind, yb - ya, (x0, ya, x1, yb)))
    return out


def _perforations(layout: Layout, per_rack: int) -> list[Point]:
    """The tiles in front of each rack in the cold aisles between rows facing north and
    south, ``per_rack`` rows deep."""
    g = layout.floor.tiles
    found = []
    for _, _, kind, _, box in _aisles(layout):
        if kind != "cold":
            continue
        for p in layout.racks:
            if p.facing not in ("north", "south") or p.box[2] <= box[0] or p.box[0] >= box[2]:
                continue
            front_y = p.box[3] if p.facing == "south" else p.box[1]
            if not (box[1] - 1 <= front_y <= box[3] + 1):
                continue
            step = g.py if p.facing == "south" else -g.py
            x = p.box[0] + 1
            while x < p.box[2] - 1:
                for k in range(per_rack):
                    pt = (g.snap(x - g.pitch / 2, 0) + g.pitch / 2,
                          front_y + step * (k + 0.5))  # fmt: skip
                    if box[1] <= pt[1] <= box[3] and pt not in found:
                        found.append(pt)
                x += g.pitch
    return found


def _grow(b: Box, d: float) -> Box:
    return b[0] - d, b[1] - d, b[2] + d, b[3] + d


def _box_gap(a: Box, b: Box) -> float:
    """The clear distance between two boxes in plan (0 where they touch or overlap)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def _pathway_gap(a: Pathway, b: Pathway) -> float:
    """The clear distance between two pathways: in plan, or between their heights where one
    runs over the other."""
    plan = min(_box_gap(x, y) for x in a.boxes() for y in b.boxes())
    lo, hi = sorted((a, b), key=lambda w: w.elevation_mm)
    vertical = max(hi.elevation_mm - (lo.elevation_mm + lo.depth_mm), 0.0)
    return round(max(plan, vertical), 1)


# --- analysis before placing ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Candidate:
    """A row a rack type fits in: its front edge at ``y`` (facing ``facing``), from ``x0`` to
    ``x1``, holding ``count`` racks ``width`` × ``depth`` mm. A row facing east or west runs
    north to south (``axis`` ``"y"``): its front is at x = ``y`` and it spans y ``x0`` to
    ``x1``."""

    facing: str
    y: float
    x0: float
    x1: float
    count: int
    width: float = 600.0
    depth: float = 1070.0
    axis: str = "x"

    def boxes(self) -> list[Box]:
        """The rack footprints the row holds."""
        back = self.facing in ("south", "east")
        y0 = self.y - self.depth if back else self.y
        out = [(self.x0 + k * self.width, y0, self.x0 + (k + 1) * self.width, y0 + self.depth)
               for k in range(self.count)]  # fmt: skip
        return out if self.axis == "x" else [(b[1], b[0], b[3], b[2]) for b in out]

    @property
    def front(self) -> tuple[Point, Point]:
        a, b = (self.x0, self.y), (self.x1, self.y)
        return (a, b) if self.axis == "x" else ((a[1], a[0]), (b[1], b[0]))


def _runs(
    layout: Layout,
    rack: Rack,
    c: Clearance,
    facing: str,
    y: float,
    step: float,
    space: Space | None = None,
) -> list[Candidate]:
    """The runs of floor a row facing ``facing`` with its front at ``y`` fits in."""
    fl = layout.floor
    f = frame(rack.rack_type)
    x0b, y0b, x1b, y1b = fl.bounds
    if facing == "south":
        band, foot = (y - f.depth - c.rear_mm, y + c.front_mm), (y - f.depth, y)
    else:
        band, foot = (y - c.front_mm, y + f.depth + c.rear_mm), (y, y + f.depth)
    if band[0] < y0b - 1e-6 or band[1] > y1b + 1e-6:
        return []
    g = fl.tiles
    taken = [p.box for p in layout.racks]
    cells = []
    x = x0b
    while x + step <= x1b + 1e-6:
        cell = (x, band[0], x + step, band[1])
        rack_cell = (x, foot[0], x + step, foot[1])
        # the footprint and its clearances clear of the floor's edge, keepouts and racks
        ok = (fl.free(cell) and not any(_overlap(cell, t) for t in taken)
              and (space is None or space.holds(rack_cell)))  # fmt: skip
        cells.append((x, ok))
        x += step
    out, run = [], None
    end = x  # the end of the last cell checked
    for x, ok in cells + [(end, False)]:
        if ok and run is None:
            run = x
        elif not ok and run is not None:
            start = run
            if g:  # the first rack on a tile edge
                start = g.snap(run, 0)
                start = start if start >= run - 1e-6 else start + g.pitch
            n = int((x - start + 1e-6) // f.width)
            if n:
                out.append(Candidate(facing, y, start, start + n * f.width, n, f.width, f.depth))
            run = None
    return out


_SWAP = {"north": "west", "west": "north", "south": "east", "east": "south"}


def _swap(points):
    return tuple((y, x) for x, y in points)


def _transposed(layout: Layout, spaces: dict | None = None) -> Layout:
    """The layout mirrored across the line x = y, so rows facing east or west become rows
    facing south or north: the row searches only run along x."""
    fl = layout.floor
    grids = tuple(replace(g, origin=(g.origin[1], g.origin[0]), pitch=g.py, pitch_y=g.pitch)
                  for g in fl.grids)  # fmt: skip
    floor = replace(
        fl,
        outline=_swap(fl.outline),
        grids=grids,
        keepouts=[replace(k, outline=_swap(k.outline)) for k in fl.keepouts],
    )
    memo = spaces if spaces is not None else {}
    for sp in layout.spaces:
        memo[id(sp)] = replace(sp, outline=_swap(sp.outline))
    racks = [replace(p, x=p.y, y=p.x, facing=_SWAP[p.facing]) for p in layout.racks]
    return Layout(floor, list(memo.values()), racks)


def _swapped(space: Space | None, memo: dict) -> Space | None:
    if space is None:
        return None
    return memo.get(id(space)) or replace(space, outline=_swap(space.outline))


def _check_facing(facing: str):
    if facing not in FACINGS:
        raise ValueError(f"Facing must be one of {', '.join(FACINGS)}.")


def capacity(
    layout: Layout,
    rack: Rack,
    clearance: Clearance | None = None,
    facing: str = "south",
    step: float = 50.0,
    space: Space | None = None,
) -> list[Candidate]:
    """Every row a rack fits in with its front on a tile edge (or every ``step`` mm without a
    tile grid), its footprint and front and rear clearance on the floor and clear of keepouts
    and racks already placed: the runs at each, and how many racks each holds, the first on a
    tile edge. With ``space``, only racks inside it. Rows facing east or west run north to
    south."""
    _check_facing(facing)
    if facing in ("east", "west"):
        memo: dict = {}
        t = _transposed(layout, memo)
        found = capacity(t, rack, clearance, _SWAP[facing], step, _swapped(space, memo))
        return [replace(c, facing=facing, axis="y") for c in found]
    fl = layout.floor
    g = fl.tiles
    pitch = g.py if g else step
    y0b, y1b = fl.bounds[1], fl.bounds[3]
    y = g.snap(y0b, 1) if g else y0b
    out = []
    while y <= y1b + 1e-6:
        out += _runs(layout, rack, clearance or Clearance(), facing, y, step, space)
        y += pitch
    return out


def pack(
    layout: Layout,
    rack: Rack,
    clearance: Clearance | None = None,
    step: float = 50.0,
    space: Space | None = None,
    axis: str = "x",
) -> list[Candidate]:
    """Rows packed from north to south in hot and cold aisle pairs: a row facing south, a cold
    aisle as wide as the front clearance, a row facing north, a hot aisle as wide as the rear
    clearance, and again, each row's front on a tile edge. Where a row does not fit at its
    place it moves south a tile at a time. With ``space``, only racks inside it. A first study
    of how many racks the floor (or the space) holds. ``axis`` ``"y"`` runs the rows north to
    south instead, facing west and east, packed from west to east."""
    if axis == "y":
        memo: dict = {}
        t = _transposed(layout, memo)
        found = pack(t, rack, clearance, step, _swapped(space, memo))
        return [replace(c, facing=_SWAP[c.facing], axis="y") for c in found]
    if axis != "x":
        raise ValueError("axis is x or y.")
    fl = layout.floor
    c = clearance or Clearance()
    f = frame(rack.rack_type)
    g = fl.tiles
    pitch = g.py if g else step

    def up(v: float) -> float:
        if not g:
            return v
        s = g.snap(v, 1)
        return s if s >= v - 1e-6 else s + g.py

    y0b, y1b = fl.bounds[1], fl.bounds[3]
    y = up(y0b + c.rear_mm + f.depth)  # first row's front, facing south
    facing = "south"
    out: list[Candidate] = []
    while y <= y1b + 1e-6:
        runs = _runs(layout, rack, c, facing, y, step, space)
        if not runs:
            y += pitch
            continue
        out += runs
        if facing == "south":  # across the cold aisle, a row facing north
            y, facing = up(y + c.front_mm), "north"
        else:  # across the hot aisle, a row facing south
            y, facing = up(y + 2 * f.depth + c.rear_mm), "south"
    return out


# --- drawing -------------------------------------------------------------------------------

PLAN_STYLES = {
    "floor": Style(layer="spaces", fill="#ffffff", stroke=INK, width=60.0),
    "keepout": Style(layer="spaces/keepouts", fill="#c3c2b7", stroke="#52514e", width=8.0),
    "keepout-label": Style(layer="spaces/keepouts/labels", color="#52514e"),
    "keepout-working-space": Style(
        layer="spaces/keepouts",
        fill="#f08c00",
        opacity=0.18,
        stroke="#d9480f",
        width=10.0,
        dash=True,
    ),
    "keepout-equipment": Style(
        layer="spaces/keepouts", fill="#d6e4ea", stroke="#52514e", width=8.0
    ),
    "tile": Style(layer="grid", stroke="#e3e3df", width=4.0),
    "tile-label": Style(layer="grid/labels", color=MUTED),
    "column-grid": Style(layer="grid", stroke="#9b9a93", width=6.0, dash=True),
    "column-bubble": Style(layer="grid", fill="#ffffff", stroke="#52514e", width=6.0),
    "space-label": Style(layer="spaces/labels", color="#3d3c39"),
    "clearance": Style(
        layer="spaces/clearances",
        fill="#e34948",
        opacity=0.12,
        stroke="#b42318",
        width=6.0,
        dash=True,
    ),
    "cold-aisle-label": Style(layer="spaces/labels", color="#1c5aa3"),
    "hot-aisle-label": Style(layer="spaces/labels", color="#b42318"),
    "row-label": Style(layer="equipment/labels", color=INK),
    "rack": Style(layer="equipment", fill="#898781", stroke=INK, width=10.0),
    "rack-front": Style(layer="equipment", stroke=INK, width=30.0),
    "rack-label": Style(layer="equipment/labels", color="#ffffff"),
    "problem": Style(layer="checks", stroke="#b42318", width=40.0),
    "candidate": Style(
        layer="spaces/candidates", fill="#eef7ee", stroke="#1baf7a", width=8.0, dash=True
    ),
    "candidate-label": Style(layer="spaces/candidates/labels", color="#127a55"),
    "candidate-front": Style(layer="spaces/candidates", stroke="#127a55", width=30.0),
    "overhead": Style(layer="pathways", stroke="#c27c00", width=14.0, dash=True),
    "underfloor": Style(
        layer="underfloor", fill="#f1ecfb", stroke="#6250d6", width=10.0, dash=True
    ),
    "pathway-label": Style(layer="pathways/labels", color="#7a4e00"),
    "pathway-tag": Style(layer="pathways/labels", fill="#fffaf0", stroke="#c27c00", width=6.0),
    "title": Style(layer="notes", color=INK),
    "note": Style(layer="notes", color=MUTED),
    "perforated": Style(layer="grid/perforated", fill="#d4e8fb", stroke="#2a78d6", width=6.0),
    "perforation": Style(layer="grid/perforated", fill="#2a78d6"),
    "power": Style(
        layer="power", fill="#e34948", opacity=0.10, stroke="#a61e4d", width=14.0, dash=True
    ),
    "keepout-overhead": Style(
        layer="spaces/keepouts",
        fill="#868e96",
        opacity=0.12,
        stroke="#495057",
        width=8.0,
        dash=True,
    ),  # fmt: skip
    "containment": Style(
        layer="equipment/containment", fill="#2a78d6", opacity=0.06, stroke="#1c5aa3", width=24.0
    ),
    "containment-hot": Style(
        layer="equipment/containment", fill="#e34948", opacity=0.06, stroke="#b42318", width=24.0
    ),
    "section-line": Style(layer="notes", stroke=INK, width=24.0, dash=True),
    "section-bubble": Style(layer="notes", fill="#ffffff", stroke=INK, width=14.0),
    "section-arrow": Style(layer="notes", fill=INK),
    "containment-door": Style(
        layer="equipment/containment", fill="#ffffff", stroke="#1c5aa3", width=12.0
    ),
    "zone-label": Style(layer="spaces/zones/labels", color="#3d3c39"),
    "drop": Style(layer="pathways", fill="#ffffff", stroke="#c27c00", width=12.0),
    "route-label": Style(layer="cabling/labels", color=INK),
    "hierarchy": Style(layer="cabling/hierarchy", stroke="#3d3c39", width=30.0),
    "hierarchy-label": Style(layer="cabling/hierarchy/labels", color="#3d3c39"),
    "north": Style(layer="notes", fill=INK),
    "scale-dark": Style(layer="notes", fill=INK),
    "scale-light": Style(layer="notes", fill="#ffffff", stroke=INK, width=6.0),
}


ROUTE_COLORS = ("#d6338a", "#0b7285", "#e8590c", "#5f3dc4", "#2b8a3e", "#1864ab")

_STATUS_COLORS = {
    "planned": "#a5c8f0",
    "reserved": "#eda100",
    "available": "#c3c2b7",
    "active": "#1baf7a",
    "deprecated": "#e34948",
}


def _zone_label(kind: str) -> str:
    from .hall import ZONE_KINDS

    return ZONE_KINDS[kind].label


def _coordination(d: Drawing, layout: Layout, sections, elevations=()) -> None:
    """Coordination zones tinted, aisle containment outlined and section lines marked."""
    if layout.zones:
        from .hall import ZONE_KINDS
    for z in layout.zones:
        color = ZONE_KINDS[z.kind].color
        d.styles[f"zone-{z.kind}"] = Style(fill=color, opacity=0.14, stroke=color, width=12.0,
                                           dash=True, layer="spaces/zones")  # fmt: skip
        band = f"{z.z_min_mm:g}–{z.z_max_mm:g} AFF"
        d.add(Polygon(z.shape, style=f"zone-{z.kind}", title=f"{z.name} · {band}"))
        bx = _bbox(z.shape)
        d.add(Text(bx[0] + 80, bx[1] + 110, f"{z.name} · {band}", 110, anchor="start",
                   style="zone-label"))  # fmt: skip
    for c in layout.containment:
        b = c.box(layout)
        if b:
            style = "containment-hot" if c.kind == "hot" else "containment"
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=style, title=c.label))
            if c.doors:  # sliding doors across each end of the aisle, in two leaves
                for x in (b[0], b[2]):
                    mid = (b[1] + b[3]) / 2
                    for y0, y1 in ((b[1], mid - 20), (mid + 20, b[3])):
                        d.add(Rect(x - 40, y0, 80, y1 - y0, style="containment-door",
                                   title=f"{c.label}: door"))  # fmt: skip
    for sl in sections:
        (ax, ay), (bx_, by_) = sl.start, sl.end
        ux, uy = sl.direction
        lx, ly = sl.look
        d.add(Line(ax, ay, bx_, by_, style="section-line"))
        for (px, py), k in ((sl.start, -1), (sl.end, 1)):
            _bubble(d, px + k * ux * 400, py + k * uy * 400, sl.name, sl.sheet, (lx, ly))
    for em in elevations:
        racks = [p for p in layout.racks if p.group and p.group.slug == em.group]
        if not racks:
            raise ValueError(f"No racks in group “{em.group}”.")
        b = (min(p.box[0] for p in racks), min(p.box[1] for p in racks),
             max(p.box[2] for p in racks), max(p.box[3] for p in racks))  # fmt: skip
        fx, fy = FACINGS[racks[0].facing]
        if em.face == "rear":
            fx, fy = -fx, -fy
        # a quarter of the way along the row, clear of the aisle's label at its middle
        cx = b[0] + (b[2] - b[0]) * (0.25 if fy else 0.5)
        cy = b[1] + (b[3] - b[1]) * (0.25 if fx else 0.5)
        half = ((b[2] - b[0]) * abs(fx) + (b[3] - b[1]) * abs(fy)) / 2
        mx, my = cx + fx * (half + 900), cy + fy * (half + 900)
        _bubble(d, mx, my, em.name, em.sheet, (-fx, -fy))


def _bubble(d: Drawing, cx: float, cy: float, name: str, sheet: str, look: Point) -> None:
    """A view marker: a bubble with the view's name (over its sheet, split by a line) and an
    arrow the way it looks."""
    lx, ly = look
    d.add(Circle(cx, cy, 260, style="section-bubble"))
    if sheet:
        d.add(Line(cx - 260, cy, cx + 260, cy, style="section-bubble"))
        d.add(Text(cx, cy - 115, name, 170, style="title"))
        d.add(Text(cx, cy + 120, sheet, 110, style="title"))
    else:
        d.add(Text(cx, cy, name, 220, style="title"))
    tx, ty = cx + lx * 430, cy + ly * 430
    d.add(Polygon(((tx + lx * 200, ty + ly * 200), (tx - ly * 170, ty + lx * 170),
                   (tx + ly * 170, ty - lx * 170)), style="section-arrow"))  # fmt: skip


def floor_plan(
    layout: Layout,
    color_by: str = "role",
    clearances: bool = True,
    candidates: list[Candidate] | None = None,
    show: list[PlacedRack] | None = None,
    problems: bool = True,
    routes: list | None = None,
    drops: bool = False,
    dimensions: bool = False,
    hierarchy: bool = False,
    labels: str = "location",
    title: str | None = None,
    sections: list | None = None,
    elevations: list | None = None,
) -> Drawing:
    """The floor plan at full size: the floor and keepouts, the tile and column grids with
    their labels, spaces tinted and labeled, overhead and underfloor pathways, clearance zones,
    racks colored by ``role``, ``group`` or ``status`` with their front marked and their grid
    location, aisle widths, ``candidates`` from ``capacity``, problems outlined, a north arrow
    and a scale bar. ``show`` limits the racks drawn (``layout.select(...)``).

    Perforated tiles and power pathways are drawn when the layout has them. ``routes`` (from
    ``spaces.routes``) are drawn with their lengths, ``drops`` marks where racks meet their
    pathways, ``dimensions`` places each row from the walls, ``hierarchy`` draws an arrow from
    each space to the space it is cabled from, and ``labels`` ``"identifier"`` names racks by
    their TIA-606 identifier (``1DC.AJ06``) instead of the grid location. ``title`` replaces
    the layout's name as the drawing's title. ``sections`` marks section lines, each a
    ``spaces.hall.SectionLine``, with bubbles and arrows the way it looks, and ``elevations``
    marks row elevations (``spaces.hall.ElevationMark``) in front of (or behind) their rows.
    Coordination zones and aisle containment (with its doors) are drawn when the layout has
    them."""
    fl = layout.floor
    x0, y0, x1, y1 = fl.bounds
    font = 180.0
    d = Drawing(units="mm", font=font, stroke=6.0, styles=dict(PLAN_STYLES),
                layers=standard_layers(), title=title or layout.name or fl.name,
                desc=f"Floor plan of {fl.name}: {len(layout.racks)} racks.")  # fmt: skip
    d.add(Polygon(fl.outline, style="floor"))
    for s in layout.spaces:
        key = f"space-{s.kind}"
        d.styles[key] = Style(fill=SPACE_KINDS[s.kind][2], stroke="#9b9a93", width=10.0,
                              dash=True, layer="spaces")  # fmt: skip
        d.add(Polygon(s.outline, style=key, title=f"{s.abbreviation} {s.name}"))
    for g in fl.grids:
        xs, ys = g.lines(fl.bounds)
        if g.kind == "tiles":
            for _, x in xs:
                for a, b in _cut(fl.outline, x, True):
                    d.add(Line(x, a, x, b, style="tile"))
            for _, y in ys:
                for a, b in _cut(fl.outline, y, False):
                    d.add(Line(a, y, b, y, style="tile"))
            for i, x in xs[:-1]:
                d.add(Text(x + g.pitch / 2, y0 - 250, g.x_label(i), 140, style="tile-label"))
            for j, y in ys[:-1]:
                d.add(Text(x0 - 250, y + g.py / 2, g.y_label(j), 140, style="tile-label"))
    for s in layout.spaces:
        bx = _bbox(s.outline)
        d.add(Text(bx[0] + 150, bx[1] + 220, f"{s.abbreviation} · {s.name}", 200, anchor="start",
                   style="space-label"))  # fmt: skip
        d.add(Text(bx[0] + 150, bx[1] + 470, f"{s.area_m2:g} m²", 160, anchor="start",
                   style="note"))  # fmt: skip
    racks = layout.racks if show is None else show
    if clearances:
        for p in racks:
            for _, z in p.zones():
                d.add(Rect(z[0], z[1], z[2] - z[0], z[3] - z[1], style="clearance"))
    g0 = fl.tiles
    if g0:
        for px, py in layout.perforated:
            tx, ty = g0.snap(px - g0.pitch / 2, 0), g0.snap(py - g0.py / 2, 1)
            d.add(Rect(tx + 15, ty + 15, g0.pitch - 30, g0.py - 30, style="perforated",
                       title=f"Perforated tile {g0.location(px, py)}"))  # fmt: skip
            for u in (0.25, 0.5, 0.75):
                for v in (0.25, 0.5, 0.75):
                    d.add(Circle(tx + u * g0.pitch, ty + v * g0.py, 28, style="perforation"))
    for w in layout.pathways:
        if w.kind == "underfloor":
            style = "power" if w.service == "power" else w.kind
            for b in w.boxes():
                d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=style, title=w.name))
    for k in fl.keepouts:
        style = f"keepout-{k.kind}" if f"keepout-{k.kind}" in d.styles else "keepout"
        if not k.on_floor:
            style = "keepout-overhead"
        d.add(Polygon(k.outline, style=style, title=k.name))
        if not k.on_floor:
            continue
        bx = _bbox(k.outline)
        w, h = bx[2] - bx[0], bx[3] - bx[1]
        size = fit_size(k.name, 150, max(w, h) * 0.9, smallest=70)
        if size and min(w, h) > size * 1.4:
            d.add(Text((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, k.name, size,
                       rotate=90.0 if h > w else 0.0, style="keepout-label"))  # fmt: skip
    for g in fl.grids:
        if g.kind != "columns":
            continue
        xs, ys = g.lines(fl.bounds)
        for i, x in xs:
            d.add(Line(x, y0 - 900, x, y1, style="column-grid"))
            d.add(Circle(x, y0 - 1150, 250, style="column-bubble"))
            d.add(Text(x, y0 - 1150, g.x_label(i), 220, style="title", layer="grid/labels"))
        for j, y in ys:
            d.add(Line(x0 - 900, y, x1, y, style="column-grid"))
            d.add(Circle(x0 - 1150, y, 250, style="column-bubble"))
            d.add(Text(x0 - 1150, y, g.y_label(j), 220, style="title", layer="grid/labels"))
    for c in candidates or ():
        for b in c.boxes():
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style="candidate"))
        (ax, ay), (bx_, by_) = c.front
        d.add(Line(ax, ay, bx_, by_, style="candidate-front"))
        mid = c.y - c.depth / 2 if c.facing in ("south", "east") else c.y + c.depth / 2
        if c.axis == "x":
            d.add(Text(c.x1 + 150, mid, f"{c.count} × {c.facing}", 150, anchor="start",
                       style="candidate-label"))  # fmt: skip
        else:
            d.add(Text(mid, c.x1 + 220, f"{c.count} × {c.facing}", 150,
                       style="candidate-label"))  # fmt: skip
    flagged = (
        {i for pr in layout.check() if not pr.warning for i in pr.racks} if problems else set()
    )
    for i, p in enumerate(layout.racks):
        if show is not None and p not in show:
            continue
        b = p.box
        color = None
        tag = {"role": p.role, "group": p.group}.get(color_by)
        if tag:
            color = tag.color
        elif color_by == "status":
            color = _STATUS_COLORS[p.status]
        key = f"rack-{color.lstrip('#')}" if color else "rack"
        if color:
            d.styles[key] = Style(fill=color, stroke=INK, width=10.0, layer="equipment")
        label = (p.rack.name or layout.identifier(p)) if labels == "identifier" else layout.label(p)
        d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=key,
                   title=f"{label} · {p.rack.rack_type.model} · {p.status}"))  # fmt: skip
        (ax, ay), (bx_, by_) = p.front_edge
        d.add(Line(ax, ay, bx_, by_, style="rack-front"))
        if i in flagged:
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style="problem"))
        w, h = b[2] - b[0], b[3] - b[1]
        size = fit_size(label, 150, min(w, h) * 0.9 if w < h else w * 0.9, smallest=60)
        rot = 90.0 if h > w else 0.0
        if size:
            d.add(Text((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, label, size, rotate=rot,
                       style="rack-label"))  # fmt: skip
    for w in layout.pathways:  # overhead ones over the racks, outlined; every one labeled
        if w.kind == "overhead":
            style = "power" if w.service == "power" else "overhead"
            for b in w.boxes():
                d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=style, title=w.name))
        (ax, ay), (bx_, by_) = w.points[-2], w.points[-1]
        text = f"{w.name} · {w.width_mm:g} wide · {w.elevation_mm:g} AFF"
        tw, th = text_width(text, 120) + 120, 220
        if ay == by_:  # along x: a tag over the band, at its end
            tx = bx_ - tw if bx_ >= ax else bx_
            d.add(Rect(tx, by_ - th / 2, tw, th, rx=40, style="pathway-tag"))
            d.add(Text(tx + 60, by_, text, 120, anchor="start", style="pathway-label"))
        else:  # along y: a tag over the band, at its end, read upward
            ty = by_ if by_ >= ay else by_ + tw
            d.add(Rect(bx_ - th / 2, ty - tw, th, tw, rx=40, style="pathway-tag"))
            d.add(Text(bx_, ty - 60, text, 120, anchor="start", rotate=90.0,
                       style="pathway-label"))  # fmt: skip
    if drops:
        from .routes import drops as find_drops

        for dr in find_drops(layout):
            if show is None or layout.racks[dr.rack] in show:
                d.add(Circle(*dr.point, 60, style="drop",
                             title=f"{layout.label(layout.racks[dr.rack])} drops from "
                                   f"{dr.pathway}, {dr.vertical_mm:g} mm"))  # fmt: skip
    for n, r in enumerate(routes or ()):
        key = f"route-{n % len(ROUTE_COLORS)}"
        d.styles[key] = Style(stroke=ROUTE_COLORS[n % len(ROUTE_COLORS)], width=45.0,
                              layer="cabling")  # fmt: skip
        d.add(Polyline(r.points, style=key,
                       title=f"{layout.label(layout.racks[r.a])} to "
                             f"{layout.label(layout.racks[r.b])}: {r.length_m:g} m"))  # fmt: skip
        b = layout.racks[r.a].box
        text = f"{r.length_m:.1f} m"
        tw = text_width(text, 130) + 80
        cx, ty = (b[0] + b[2]) / 2, b[1] - 170  # a tag just north of the rack
        d.add(Rect(cx - tw / 2, ty - 110, tw, 220, rx=40, style=f"{key}-tag"))
        d.styles[f"{key}-tag"] = Style(fill="#ffffff", stroke=ROUTE_COLORS[n % len(ROUTE_COLORS)],
                                       width=14.0, layer="cabling/labels")  # fmt: skip
        d.add(Text(cx, ty, text, 130, style="route-label"))
    _coordination(d, layout, sections or (), elevations or ())
    if hierarchy:
        for sp in layout.spaces:
            if sp.served_by is None:
                continue
            a, b = _bbox(sp.outline), _bbox(sp.served_by.outline)
            text = f"{sp.served_by.abbreviation} → {sp.abbreviation}"
            ox = min(a[2], b[2]) - max(a[0], b[0])  # overlap along x and along y
            oy = min(a[3], b[3]) - max(a[1], b[1])
            if abs(oy) < 1 and ox > 0:  # one above the other: an arrow across their edge
                mx, ey = (max(a[0], b[0]) + min(a[2], b[2])) / 2, max(a[1], b[1])
                sgn = 1 if a[1] >= b[3] - 1 else -1
                d.add(Line(mx, ey - sgn * 600, mx, ey + sgn * 600, arrow="end", style="hierarchy"))
                d.add(Text(mx + 150, ey, text, 160, anchor="start", style="hierarchy-label"))
            elif abs(ox) < 1 and oy > 0:  # side by side
                my, ex = (max(a[1], b[1]) + min(a[3], b[3])) / 2, max(a[0], b[0])
                sgn = 1 if a[0] >= b[2] - 1 else -1
                d.add(Line(ex - sgn * 600, my, ex + sgn * 600, my, arrow="end", style="hierarchy"))
                d.add(Text(ex, my - 200, text, 160, style="hierarchy-label"))
            else:  # apart, or one inside the other: center to center
                ca = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2)
                cb = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                d.add(Line(*cb, *ca, arrow="end", style="hierarchy"))
                d.add(Text((ca[0] + cb[0]) / 2, (ca[1] + cb[1]) / 2 - 160, text, 160,
                           style="hierarchy-label"))  # fmt: skip
    if dimensions:
        rows_: dict[str, list[PlacedRack]] = {}
        for p in racks:
            if p.group and p.facing in ("north", "south"):
                rows_.setdefault(p.group.name, []).append(p)
        for ps in rows_.values():
            bx = (min(p.box[0] for p in ps), min(p.box[1] for p in ps),
                  max(p.box[2] for p in ps), max(p.box[3] for p in ps))  # fmt: skip
            front = bx[3] if ps[0].facing == "south" else bx[1]
            yy = bx[1] + 250
            if bx[0] > x0:
                d.add(Dim(x0, yy, bx[0], yy, f"{bx[0] - x0:g}", 0, layer="equipment/dimensions"))
            if bx[2] < x1:
                d.add(Dim(bx[2], yy, x1, yy, f"{x1 - bx[2]:g}", 0, layer="equipment/dimensions"))
            d.add(
                Dim(
                    bx[2] + 150,
                    y0,
                    bx[2] + 150,
                    front,
                    f"{front - y0:g}",
                    0,
                    vertical=True,
                    layer="equipment/dimensions",
                )
            )
    for _, _, kind, width, box in layout.aisles():
        d.add(
            Dim(
                box[2] + 400,
                box[1],
                box[2] + 400,
                box[3],
                f"{width:g}",
                0,
                vertical=True,
                layer="spaces/dimensions",
            )
        )
        d.add(Text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2,
                   f"{kind.upper()} AISLE · {width / 1000:g} m", 170,
                   style=f"{kind}-aisle-label"))  # fmt: skip
    groups: dict[str, list[PlacedRack]] = {}
    for p in racks:
        if p.group:
            groups.setdefault(p.group.name, []).append(p)
    for name, ps in groups.items():
        bx = (min(p.box[0] for p in ps), min(p.box[1] for p in ps),
              max(p.box[2] for p in ps), max(p.box[3] for p in ps))  # fmt: skip
        if bx[2] - bx[0] >= bx[3] - bx[1]:
            d.add(Text(bx[0] - 120, (bx[1] + bx[3]) / 2, name, 170, anchor="end",
                       style="row-label"))  # fmt: skip
        else:
            d.add(Text((bx[0] + bx[2]) / 2, bx[1] - 160, name, 170, style="row-label"))
    # dimensions, north arrow, scale bar and title
    d.add(Dim(x0, y1, x1, y1, f"{x1 - x0:g}", -900, layer="spaces/dimensions"))
    d.add(Dim(x1, y0, x1, y1, f"{y1 - y0:g}", 900, vertical=True, layer="spaces/dimensions"))
    nx, ny = x1 + 1600, y0 + 300
    d.add(Polygon(((nx, ny - 450), (nx + 220, ny + 250), (nx, ny + 120), (nx - 220, ny + 250)),
                  style="north"))  # fmt: skip
    d.add(Text(nx, ny + 500, "N", 260, style="title"))
    # legend, under the north arrow
    keys: list[tuple[str, str]] = []
    seen = set()
    for p in racks:
        tag = {"role": p.role, "group": p.group}.get(color_by)
        if tag and tag.name not in seen:
            seen.add(tag.name)
            keys.append((f"rack-{tag.color.lstrip('#')}", tag.name))
        elif color_by == "status" and p.status not in seen:
            seen.add(p.status)
            keys.append((f"rack-{_STATUS_COLORS[p.status].lstrip('#')}", p.status.capitalize()))
    if clearances and any(p.clearance for p in racks):
        keys.append(("clearance", "Clearance"))
    kinds = {w.kind for w in layout.pathways}
    keys += [(k, f"{k.capitalize()} pathway") for k in ("overhead", "underfloor") if k in kinds]
    if any(k.kind == "working-space" for k in fl.keepouts):
        keys.append(("keepout-working-space", "Electrical working space"))
    if any(k.on_floor for k in fl.keepouts):
        keys.append(("keepout", "Keepout"))
    if any(not k.on_floor for k in fl.keepouts):
        keys.append(("keepout-overhead", "Overhead keepout"))
    for kind in dict.fromkeys(z.kind for z in layout.zones):
        keys.append((f"zone-{kind}", f"{_zone_label(kind)} zone"))
    if layout.containment:
        keys.append(("containment", "Aisle containment"))
    if candidates:
        keys.append(("candidate", "Possible rack position"))
    if layout.perforated:
        keys.append(("perforated", "Perforated tile"))
    if any(w.service == "power" for w in layout.pathways):
        keys.append(("power", "Power pathway"))
    if drops:
        keys.append(("drop", "Drop-out"))
    if flagged:
        keys.append(("problem", "Problem (see check)"))
    ly = y0 + 1400
    for style, name in keys:
        d.add(Rect(nx - 220, ly, 440, 260, style=style, layer="notes"))
        d.add(Text(nx + 380, ly + 130, name, 150, anchor="start", style="note"))
        ly += 420
    sx, sy = x0, y1 + 1700
    for k in range(5):
        d.add(Rect(sx + k * 1000, sy, 1000, 120, style="scale-dark" if k % 2 == 0 else
                   "scale-light"))  # fmt: skip
        d.add(Text(sx + k * 1000, sy + 300, f"{k}", 140, style="note"))
    d.add(Text(sx + 5000, sy + 300, "5 m", 140, style="note"))
    heading = title or layout.name or fl.name
    d.add(Text(x0, y0 - 1900 if any(g.kind == "columns" for g in fl.grids) else y0 - 700,
               heading, 320, anchor="start", style="title"))  # fmt: skip
    st = fl.structure
    info = (f"Floor {fl.area_m2:g} m² gross, {fl.net_area_m2:g} m² net · rated "
            f"{st.distributed_kn_m2:g} kN/m²"
            + (f" · raised floor {st.raised_floor_mm:g} mm" if st.raised_floor_mm else "")
            + f" · ceiling {fl.ceiling_mm:g} mm")  # fmt: skip
    d.add(Text(x0 + 6000, y1 + 1760, info, 150, anchor="start", style="note"))
    return d.fit(300)


__all__ = [
    "FACINGS", "SPACE_KINDS", "STATUSES", "Candidate", "Floor", "Grid", "Keepout", "Layout",
    "Pathway", "PlacedRack", "Problem", "RackGroup", "RackRole", "Space", "Structure",
    "capacity", "floor_plan", "pack", "polygon_area", "rect",
]  # fmt: skip
