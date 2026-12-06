"""Fiber splices: which strand meets which, in which tray, and the splice diagram.

A ``FiberCable`` has its fibers in buffer tubes, numbered and coloured by the TIA-598 code
(``strand`` gives a fiber's tube, colours and stripe). A ``SplicePlan`` joins fibers of cables
on the A side to fibers of cables on the B side, in splice trays; ``check`` finds fibers used
twice, fibers a cable doesn't have and trays over capacity; ``schedule`` lists every splice as
a row for a table or CSV; and ``splice_diagram`` draws a sheet to the Splice.me proposal for a
splice diagram standard: a title block, A cables in a column on the left and B cables on the
right, and nothing between them but the splices, computed from the plan instead of placed by
hand. Each splice is a group
with a ``Meta`` (kind ``splice``) for ``to_svg(interactive=True)``, so hovering one lights up
the whole path from fiber to fiber.

>>> a, b = FiberCable("F1", 24), FiberCable("D1", 12)
>>> plan = SplicePlan([a], [b], tray_capacity=12)
>>> plan.join(a, 1, b, 1, count=12)
>>> [row[0] for row in schedule(plan)][:2], check(plan)
([1, 1], [])
>>> strand(a, 14)
Strand(fiber=14, tube=2, tube_color='Orange', color='Orange', stripe='')
"""

import csv
import io
from dataclasses import dataclass, field
from functools import cache

from ..data import rows
from ..draw import INK, MUTED, Drawing, Group, Meta, Polyline, Rect, Style, Text, truncate


@cache
def colors() -> tuple[tuple[str, str, str], ...]:
    """The twelve colours as (name, abbreviation, hex), in TIA-598 order."""
    found = sorted(rows("fiber_colors", "color"), key=lambda r: r["position"])
    return tuple((r["name"], r["abbr"], r["hex"]) for r in found)


@cache
def _stripes() -> dict[int, tuple[str, str]]:
    found = rows("fiber_colors", "stripe")
    return {r["group"]: (r["color"], r.get("except_black", "")) for r in found}


def color_of(position: int) -> tuple[str, str]:
    """(colour, stripe) for a position in the sequence, from 1: 14 is ("Orange", "Black")."""
    if position < 1:
        raise ValueError("Positions count from 1.")
    names = [c[0] for c in colors()]
    base = names[(position - 1) % 12]
    group = (position - 1) // 12 + 1
    if group == 1:
        return base, ""
    if group not in _stripes():
        raise ValueError(f"Position {position} is past the colour code (48).")
    stripe, except_black = _stripes()[group]
    if base == stripe:
        stripe = except_black or stripe
    return base, stripe


def hex_of(name: str) -> str:
    return next(c[2] for c in colors() if c[0] == name)


@dataclass(frozen=True, slots=True)
class FiberCable:
    name: str
    fibers: int
    fibers_per_tube: int = 12

    def __post_init__(self):
        if self.fibers < 1 or self.fibers_per_tube < 1:
            raise ValueError(f"{self.name}: a cable needs at least one fiber in a tube.")
        if self.tubes > 48 or self.fibers_per_tube > 48:
            raise ValueError(f"{self.name}: more tubes or fibers per tube than the colour code.")

    @property
    def tubes(self) -> int:
        return -(-self.fibers // self.fibers_per_tube)


@dataclass(frozen=True, slots=True)
class Strand:
    fiber: int  # 1.. across the cable
    tube: int
    tube_color: str
    color: str
    stripe: str  # "" when plain

    @property
    def label(self) -> str:
        stripe = f"/{self.stripe}" if self.stripe else ""
        return f"{self.fiber} {self.color}{stripe}"


def strand(cable: FiberCable, fiber: int) -> Strand:
    """Fiber ``fiber`` of ``cable``: its tube and colours."""
    if not 1 <= fiber <= cable.fibers:
        raise ValueError(f"{cable.name} has fibers 1–{cable.fibers}, not {fiber}.")
    tube = (fiber - 1) // cable.fibers_per_tube + 1
    color, stripe = color_of((fiber - 1) % cable.fibers_per_tube + 1)
    tube_color, _ = color_of(tube)
    return Strand(fiber, tube, tube_color, color, stripe)


@dataclass(frozen=True, slots=True)
class Splice:
    a_cable: str
    a_fiber: int
    b_cable: str
    b_fiber: int
    tray: int
    slot: int
    kind: str = "fusion"  # or "mechanical"


@dataclass
class SplicePlan:
    """Cables entering a closure or panel on the A and B sides, and the splices between them."""

    a: list[FiberCable]
    b: list[FiberCable]
    splices: list[Splice] = field(default_factory=list)
    tray_capacity: int = 12
    name: str = ""

    def cable(self, name: str) -> FiberCable:
        for c in (*self.a, *self.b):
            if c.name == name:
                return c
        raise ValueError(f"No cable “{name}” in the plan.")

    def _next_slot(self, tray: int | None) -> tuple[int, int]:
        used: dict[int, int] = {}
        for s in self.splices:
            used[s.tray] = max(used.get(s.tray, 0), s.slot)
        if tray is None:
            tray = max(used, default=1)
            if used.get(tray, 0) >= self.tray_capacity:
                tray += 1
        return tray, used.get(tray, 0) + 1

    def join(self, a: FiberCable | str, a_fiber: int, b: FiberCable | str, b_fiber: int,
             count: int = 1, tray: int | None = None, kind: str = "fusion") -> None:  # fmt: skip
        """Splice ``count`` fibers in order, from ``a_fiber`` of ``a`` to ``b_fiber`` of ``b``,
        into the next free slots (filling each tray before the next unless ``tray`` is given)."""
        a_name = a if isinstance(a, str) else a.name
        b_name = b if isinstance(b, str) else b.name
        for k in range(count):
            t, slot = self._next_slot(tray)
            self.splices.append(Splice(a_name, a_fiber + k, b_name, b_fiber + k, t, slot, kind))


def check(plan: SplicePlan) -> list[str]:
    """Problems with a plan: unknown cables, fibers out of range or used twice, trays and
    slots over capacity or used twice."""
    problems = []
    seen: dict[tuple[str, int], Splice] = {}
    slots: dict[tuple[int, int], Splice] = {}
    for s in plan.splices:
        for name, fiber in ((s.a_cable, s.a_fiber), (s.b_cable, s.b_fiber)):
            try:
                cable = plan.cable(name)
            except ValueError as exc:
                problems.append(str(exc))
                continue
            if not 1 <= fiber <= cable.fibers:
                problems.append(f"{name} has no fiber {fiber}.")
            elif (name, fiber) in seen:
                trays = f"trays {seen[name, fiber].tray} and {s.tray}"
                problems.append(f"{name} fiber {fiber} is spliced twice ({trays}).")
            seen[name, fiber] = s
        if s.slot > plan.tray_capacity:
            problems.append(f"Tray {s.tray} slot {s.slot} is past its {plan.tray_capacity} slots.")
        if (s.tray, s.slot) in slots:
            problems.append(f"Tray {s.tray} slot {s.slot} holds two splices.")
        slots[s.tray, s.slot] = s
    return list(dict.fromkeys(problems))


SCHEDULE_HEADER = ("Tray", "Slot", "A cable", "A tube", "A fiber", "A colour",
                   "B cable", "B tube", "B fiber", "B colour", "Type")  # fmt: skip


def schedule(plan: SplicePlan) -> list[tuple]:
    """One row per splice, by tray and slot (see ``SCHEDULE_HEADER``)."""
    out = []
    for s in sorted(plan.splices, key=lambda s: (s.tray, s.slot)):
        a = strand(plan.cable(s.a_cable), s.a_fiber)
        b = strand(plan.cable(s.b_cable), s.b_fiber)
        out.append((s.tray, s.slot, s.a_cable, f"{a.tube} {a.tube_color}", a.fiber,
                    _colour(a), s.b_cable, f"{b.tube} {b.tube_color}", b.fiber, _colour(b),
                    s.kind))  # fmt: skip
    return out


def _colour(s: Strand) -> str:
    return f"{s.color}/{s.stripe}" if s.stripe else s.color


def schedule_csv(plan: SplicePlan) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(SCHEDULE_HEADER)
    writer.writerows(schedule(plan))
    return buffer.getvalue()


# --- diagram -----------------------------------------------------------------------------------
#
# Drawn to the Splice.me proposal for a splice diagram standard ("TIA-599", splice.me/blog):
# a centred title block on top (4.1); cable faces upright in two columns, A on the left and B
# on the right (4.2, 4.3); nothing but splices between the columns (4.4), so trays and slots are
# written on the A face instead of drawn in the middle; each splice leaves and meets a face
# level and bends at most twice (4.5); one pitch for the title block, the fibers and the gaps
# between cables (4.6); and colour names in black and white, with splices coloured by where
# they go, never by the fiber colour code (4.7).

PITCH = 4.0  # mm: title block, header, fiber rows and the gaps between cables, all the same
TUBE_W, FIBER_W, TRAY_COL_W = 16.0, 24.0, 12.0
LEAD = 6.0  # level run where a splice leaves or meets a face
SPAN = 80.0  # room between the columns
SPLICE_COLORS = ("#1f4e79", "#9c2f2f", "#2f6b3a", "#6b3f8f", "#8a5a00", "#2f6f73", "#5a5a5a")


def _face(cables: list[FiberCable], used: set[tuple[str, int]], all_fibers: bool, top: float):
    """Rows of one column: (cable, strand, y) for each fiber shown, each cable's header y, and
    the y below the column."""
    y = top
    rows_, heads = [], []
    for cable in cables:
        heads.append((cable, y))
        y += PITCH
        for f in range(1, cable.fibers + 1):
            if all_fibers or (cable.name, f) in used:
                rows_.append((cable, strand(cable, f), y))
                y += PITCH
        y += PITCH  # the gap between cables, one pitch like everything else
    return rows_, heads, y - PITCH


def splice_diagram(plan: SplicePlan, all_fibers: bool = False) -> Drawing:
    """The plan as a splice diagram sheet, in mm. Only spliced fibers are listed unless
    ``all_fibers``; spare fibers are then listed on their face with no splice."""
    used = {(s.a_cable, s.a_fiber) for s in plan.splices} | {
        (s.b_cable, s.b_fiber) for s in plan.splices}  # fmt: skip
    top = PITCH * 2  # under the title block and one gap
    a_rows, a_heads, a_end = _face(plan.a, used, all_fibers, top)
    b_rows, b_heads, b_end = _face(plan.b, used, all_fibers, top)
    a_y = {(c.name, st.fiber): y for c, st, y in a_rows}
    b_y = {(c.name, st.fiber): y for c, st, y in b_rows}

    face_a = TUBE_W + FIBER_W + TRAY_COL_W
    face_b = TUBE_W + FIBER_W
    xa = face_a  # inner edge of the A column
    xb = xa + SPAN  # inner edge of the B column
    width = xb + face_b
    height = max(a_end, b_end)
    trays = sorted({s.tray for s in plan.splices})
    styles = {
        "title": Style(color=INK),
        "face": Style(fill="#ffffff", stroke=INK, width=0.3),
        "header": Style(fill="#f1f0ec", stroke=INK, width=0.3),
        "label": Style(color=INK),
        "spare": Style(color=MUTED),
        "tube": Style(fill="#ffffff", stroke=INK, width=0.3),
    }
    targets = list(dict.fromkeys(s.b_cable for s in sorted(plan.splices, key=_order)))
    for i in range(len(targets)):
        styles[f"splice-{i}"] = Style(stroke=SPLICE_COLORS[i % len(SPLICE_COLORS)], width=0.45)
    title = plan.name or "Splice diagram"
    count = f"{len(plan.splices)} splices in {len(trays)} tray{'' if len(trays) == 1 else 's'}"
    d = Drawing(view=(-4, -4, width + 8, height + 8), units="mm", stroke=0.3, font=2.4,
                title=title, desc=f"{count}.", styles=styles)  # fmt: skip

    # 4.1: the title block, centred on top, one pitch high.
    d.add(Rect(0, 0, width, PITCH, style="header"))
    d.add(Text(width / 2, PITCH / 2, truncate(f"{title} · {count}", 2.6, width - 4), 2.6,
               style="title"))  # fmt: skip

    tray_of = {(s.a_cable, s.a_fiber): s for s in plan.splices}

    def face(rows_, heads, x0, w, mirror):
        """One column: a header per cable, then a row per fiber with its tube and colour in
        black and white (4.7)."""
        for cable, hy in heads:
            d.add(Rect(x0, hy, w, PITCH, style="header"))
            d.add(Text(x0 + (w - 1.5 if mirror else 1.5), hy + PITCH / 2,
                       truncate(f"{cable.name} · {cable.fibers}F", 2.6, w - 3), 2.6,
                       anchor="end" if mirror else "start", style="label"))  # fmt: skip
            if not mirror:
                d.add(Text(x0 + w - 1.5, hy + PITCH / 2, "tray·slot", 2.0, anchor="end",
                           style="spare"))  # fmt: skip
        tubes: dict[tuple[str, int], list[float]] = {}
        for cable, st, y in rows_:
            tubes.setdefault((cable.name, st.tube), []).append(y)
        tube_x = x0 + w - TUBE_W if mirror else x0
        for (name, tube), ys in tubes.items():
            colour, stripe = color_of(tube)
            d.add(Rect(tube_x, ys[0], TUBE_W, ys[-1] + PITCH - ys[0], style="tube",
                       title=f"{name} tube {tube}"))  # fmt: skip
            text = f"T{tube} {colour}{'/' + stripe if stripe else ''}"
            d.add(Text(tube_x + TUBE_W / 2, (ys[0] + ys[-1] + PITCH) / 2,
                       truncate(text, 2.2, TUBE_W - 2), 2.2, style="label"))  # fmt: skip
        fiber_x = x0 + TUBE_W if not mirror else x0
        for cable, st, y in rows_:
            spliced = (cable.name, st.fiber) in used
            d.add(Rect(fiber_x, y, FIBER_W + (0 if mirror else TRAY_COL_W), PITCH, style="face"))
            label = st.label if spliced else f"{st.label} · spare"
            d.add(Text(fiber_x + (FIBER_W - 1.5 if mirror else 1.5), y + PITCH / 2,
                       truncate(label, 2.2, FIBER_W - 3), 2.2,
                       anchor="end" if mirror else "start",
                       style="label" if spliced else "spare"))  # fmt: skip
            s = tray_of.get((cable.name, st.fiber)) if not mirror else None
            if s is not None:
                d.add(Text(x0 + face_a - 1.5, y + PITCH / 2, f"{s.tray}·{s.slot:02d}", 2.2,
                           anchor="end", style="label"))  # fmt: skip

    face(a_rows, a_heads, 0.0, face_a, False)
    face(b_rows, b_heads, xb, face_b, True)

    # 4.4 and 4.5: only splices between the columns, level at both faces, two bends at most.
    for s in sorted(plan.splices, key=_order):
        a = strand(plan.cable(s.a_cable), s.a_fiber)
        b = strand(plan.cable(s.b_cable), s.b_fiber)
        ya = a_y[s.a_cable, s.a_fiber] + PITCH / 2
        yb = b_y[s.b_cable, s.b_fiber] + PITCH / 2
        pts = ((xa, ya), (xa + LEAD, ya), (xb - LEAD, yb), (xb, yb))
        if ya == yb:
            pts = ((xa, ya), (xb, yb))
        tip = f"Tray {s.tray} slot {s.slot}: {s.a_cable} {a.label} ↔ {s.b_cable} {b.label}"
        meta = Meta.of(id=f"splice-{s.tray}-{s.slot}", kind="splice", tray=s.tray, slot=s.slot,
                       a=f"{s.a_cable}:{s.a_fiber}", b=f"{s.b_cable}:{s.b_fiber}")  # fmt: skip
        line = Polyline(pts, style=f"splice-{targets.index(s.b_cable)}")
        d.add(Group((line,), title=tip, meta=meta))
    return d


def _order(s: Splice) -> tuple[int, int]:
    return s.tray, s.slot


__all__ = [
    "SCHEDULE_HEADER", "FiberCable", "Splice", "SplicePlan", "Strand", "check", "color_of",
    "colors", "schedule", "schedule_csv", "splice_diagram", "strand",
]  # fmt: skip
