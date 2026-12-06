"""Fiber splices: which strand meets which, in which tray, and the splice diagram.

A ``FiberCable`` has its fibers in buffer tubes, numbered and coloured by the TIA-598 code
(``strand`` gives a fiber's tube, colours and stripe). A ``SplicePlan`` joins fibers of cables
on the A side to fibers of cables on the B side, in splice trays; ``check`` finds fibers used
twice, fibers a cable doesn't have and trays over capacity; ``schedule`` lists every splice as
a row for a table or CSV; and ``splice_diagram`` draws it the way splice diagrams are drawn by
hand: A cables on the left, B cables on the right, each fiber in its colour, the splices in
their trays between, computed from the plan instead of placed by hand. Each splice is a group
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

PITCH = 4.0  # mm between fiber rows
CABLE_GAP = 10.0
TUBE_W, FIBER_W = 26.0, 30.0  # tube bar and fiber label widths
FAN = 70.0  # horizontal room for the lines between the fibers and the trays
TRAY_W = 22.0
TRAY_GAP = 6.0


def _rows(cables: list[FiberCable], used: set[tuple[str, int]], all_fibers: bool):
    """Fiber rows of a side: (cable, strand, y), with the y of each cable's header."""
    y = 0.0
    out, headers = [], []
    for cable in cables:
        headers.append((cable, y))
        y += PITCH * 2
        for f in range(1, cable.fibers + 1):
            if all_fibers or (cable.name, f) in used:
                out.append((cable, strand(cable, f), y))
                y += PITCH
        y += CABLE_GAP
    return out, headers, y


def splice_diagram(plan: SplicePlan, all_fibers: bool = False) -> Drawing:
    """The plan as a splice diagram, in mm. Only spliced fibers are drawn unless
    ``all_fibers``; unspliced fibers are then shown as dark (spare) stubs."""
    used = {(s.a_cable, s.a_fiber) for s in plan.splices} | {
        (s.b_cable, s.b_fiber) for s in plan.splices}  # fmt: skip
    a_rows, a_heads, a_h = _rows(plan.a, used, all_fibers)
    b_rows, b_heads, b_h = _rows(plan.b, used, all_fibers)
    a_y = {(c.name, st.fiber): y for c, st, y in a_rows}
    b_y = {(c.name, st.fiber): y for c, st, y in b_rows}

    # Trays down the middle, slots at the same pitch, trays stacked with a gap.
    ordered = sorted(plan.splices, key=lambda s: (s.tray, s.slot))
    trays = sorted({s.tray for s in ordered})
    slot_y, tray_box = {}, {}
    y = PITCH * 2
    for t in trays:
        top = y - PITCH
        for s in (s for s in ordered if s.tray == t):
            slot_y[t, s.slot] = y
            y += PITCH
        tray_box[t] = (top, y - PITCH * 0.5)
        y += TRAY_GAP
    height = max(a_h, b_h, y) + 4

    xa = TUBE_W + FIBER_W  # right end of the A fiber labels
    xt = xa + FAN  # left edge of the trays
    xb = xt + TRAY_W + FAN  # left end of the B fiber labels
    width = xb + FIBER_W + TUBE_W
    styles = {
        "cable": Style(fill="#f4f3ef", stroke=MUTED, width=0.3),
        "cable-label": Style(color=INK),
        "tube-label": Style(color=INK),
        "fiber-label": Style(color=INK),
        "tray": Style(fill="#fbfbf9", stroke=MUTED, width=0.35),
        "tray-label": Style(color=MUTED),
        "splice": Style(fill=INK, stroke=INK, width=0.3),
        "stripe": Style(stroke=INK, width=0.35, dash=True),
        "spare": Style(stroke="#c3c2b7", width=0.6, dash=True),
        "edge": Style(stroke="#8f8e84", width=0.9),  # under white and pale fibers
    }
    for name, _abbr, hx in colors():
        styles[f"fiber-{name.lower()}"] = Style(stroke=hx, width=0.6, fill=hx)
    title = plan.name or "Splice diagram"
    d = Drawing(view=(-4, -8, width + 8, height + 10), units="mm", stroke=0.3, font=2.4,
                title=title, desc=f"{len(plan.splices)} splices in {len(trays)} tray"
                f"{'' if len(trays) == 1 else 's'}.", styles=styles)  # fmt: skip

    def side(rows_, heads, x0, mirror):
        """Cable headers, tube bars and fiber labels for one side."""
        for cable, hy in heads:
            d.add(Rect(x0, hy - PITCH * 0.8, TUBE_W + FIBER_W, PITCH * 1.6, rx=0.8, style="cable"))
            d.add(Text(x0 + 2, hy, f"{cable.name} · {cable.fibers}F", 2.8, anchor="start",
                       style="cable-label"))  # fmt: skip
        tubes: dict[tuple[str, int], list[float]] = {}
        for cable, st, y in rows_:
            tubes.setdefault((cable.name, st.tube), []).append(y)
        for (name, tube), ys in tubes.items():
            colour, stripe = color_of(tube)
            bx = x0 + (FIBER_W if mirror else 0)
            h = ys[-1] - ys[0] + PITCH * 0.8
            d.add(Rect(bx, ys[0] - PITCH * 0.4, TUBE_W - 2, h, rx=1.0,
                       style=f"fiber-{colour.lower()}", stroke="#52514e",
                       title=f"{name} tube {tube} {colour}"))  # fmt: skip
            text = INK if colour in ("White", "Yellow", "Rose", "Aqua", "Orange") else "#ffffff"
            d.add(Text(bx + (TUBE_W - 2) / 2, (ys[0] + ys[-1]) / 2,
                       truncate(f"T{tube} {colour}{'/' + stripe if stripe else ''}", 2.2,
                                TUBE_W - 4), 2.2, color=text))  # fmt: skip
        for cable, st, y in rows_:
            lx = x0 + (0 if mirror else TUBE_W)
            d.add(Text(lx + (FIBER_W - 2 if mirror else 2), y, st.label, 2.2,
                       anchor="end" if mirror else "start", style="fiber-label"))  # fmt: skip
            if (cable.name, st.fiber) not in used:
                end = x0 + TUBE_W + FIBER_W
                stub = (x0 - 12, x0) if mirror else (end, end + 12)
                d.add(Polyline(((stub[0], y), (stub[1], y)), style="spare",
                               title=f"{cable.name} fiber {st.fiber} spare"))  # fmt: skip

    side(a_rows, a_heads, 0.0, False)
    side(b_rows, b_heads, xb, True)

    for t in trays:
        top, bottom = tray_box[t]
        d.add(Rect(xt, top, TRAY_W, bottom - top, rx=1.2, style="tray", title=f"Tray {t}"))
        d.add(Text(xt + TRAY_W / 2, top - 1.6, f"Tray {t}", 2.4, style="tray-label"))

    def fiber_line(x1, y1, x2, y2, st: Strand) -> list:
        """A fiber's run in its colour: out level, across, and in level; striped when it has a
        stripe; pale colours get a darker edge underneath."""
        pts = ((x1, y1), (x1 + 8, y1), (x2 - 8, y2), (x2, y2))
        shapes = []
        if st.color in ("White", "Yellow", "Rose"):
            shapes.append(Polyline(pts, style="edge"))
        shapes.append(Polyline(pts, style=f"fiber-{st.color.lower()}"))
        if st.stripe:
            shapes.append(Polyline(pts, style="stripe", stroke=hex_of(st.stripe)))
        return shapes

    for s in ordered:
        a = strand(plan.cable(s.a_cable), s.a_fiber)
        b = strand(plan.cable(s.b_cable), s.b_fiber)
        ys = slot_y[s.tray, s.slot]
        parts = fiber_line(xa, a_y[s.a_cable, s.a_fiber], xt + TRAY_W / 2, ys, a)
        parts += fiber_line(xt + TRAY_W / 2, ys, xb, b_y[s.b_cable, s.b_fiber], b)
        parts.append(Rect(xt + TRAY_W / 2 - 1.2, ys - 0.9, 2.4, 1.8, rx=0.4, style="splice"))
        tip = f"Tray {s.tray} slot {s.slot}: {s.a_cable} {a.label} ↔ {s.b_cable} {b.label}"
        meta = Meta.of(id=f"splice-{s.tray}-{s.slot}", kind="splice", tray=s.tray, slot=s.slot,
                       a=f"{s.a_cable}:{s.a_fiber}", b=f"{s.b_cable}:{s.b_fiber}")  # fmt: skip
        d.add(Group(tuple(parts), title=tip, meta=meta))
    return d


__all__ = [
    "SCHEDULE_HEADER", "FiberCable", "Splice", "SplicePlan", "Strand", "check", "color_of",
    "colors", "schedule", "schedule_csv", "splice_diagram", "strand",
]  # fmt: skip
