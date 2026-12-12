"""Compare two versions of a drawing and mark what changed: the old in blue, the new in red.

Revision review in tools such as Bluebeam Revu's *Overlay Pages* and *Compare Documents*
works on pixels or PDF vectors: it can't know that a red smudge is a moved cabinet. Every
drawing this library makes is a ``Drawing`` first, so ``compare`` works on its shapes
instead. It walks both drawings to every shape, as drawn (components placed, groups applied),
and pairs the shapes that look the same: same kind, place, size, text and resolved look,
within ``tolerance``. What is left over is a change. Changes are grouped by what they belong
to (the nearest ``Meta`` id or title of the shape or a group around it, so a schematic
element, a rack or a chart's bar goes together), and the shapes that belong to nothing join
the nearest change within ``gap`` (a label beside the part it labels), or form one of their
own with their neighbors. A part that went and another that came in its place are one change,
*replaced*.

Where a drawing's layout is worked out from its content, as a schematic's or a network
diagram's is, one new switch can move everything after it. ``compare(moves=True)`` tells
those apart: a part the model names alike (the same ``Meta`` kind and data) whose shapes look
alike wherever they are only *moved*, and a part that moved and changed is drawn with its old
shapes moved to where it is now, so only what differs shows. Plans and elevations, where a
part's place is the design, are compared as drawn, without it.

``DrawingDiff.drawing()`` draws the result as a new ``Drawing`` that every output writes:
what is unchanged in light gray, the old version's shapes in blue and the new version's in
red, each change in a revision cloud with a numbered delta, and a list of the changes beside
it. Each change is a layer of its own, with its old and new shapes as sublayers, so a PDF
viewer's layer panel or Inkscape's layers dialog can switch every change, or just its old or
new side, on and off; the unchanged content keeps its own layers under ``unchanged``.

Because the comparison knows shapes and not pixels, it is exact (a 0.1 mm move or a changed
color is found, antialiasing noise never is) and it can say what changed (*Rack R-12, added*).
It does not see changes outside the model, such as in a PDF made elsewhere: for those,
``raster_overlay`` compares two images the way an overlay tool does, pixel by pixel.

>>> from ictdesigntools.draw import Drawing, Rect, Text
>>> old = Drawing().add(Rect(0, 0, 10, 10, stroke="#000", title="A"), Text(5, 30, "Note", 2))
>>> new = Drawing().add(Rect(0, 0, 10, 10, stroke="#000", title="A"),
...                     Rect(20, 0, 10, 10, stroke="#000", title="B"))
>>> diff = compare(old, new)
>>> print(diff.summary())
2 changes: 1 added, 1 removed, 0 changed, 0 moved; 1 shape unchanged.
1. Added: B (layer 0)
2. Removed: Text "Note" (layer 0)
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, fields, replace
from pathlib import PurePath

from ..errors import ICTDesignError
from .drawing import (
    SEP,
    Drawing,
    Layer,
    dim_geometry,
    earth_strokes,
    outline,
    shape_bounds,
)
from .shapes import (
    Arc,
    Circle,
    Component,
    Dim,
    Earth,
    Group,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
)
from .transform import IDENTITY, Transform

OLD, NEW, SAME = "#1f5fd1", "#d7263d", "#b9b7b0"  # blue, red and a light gray
CHANGED = "#7d3cb5"  # purple: the cloud around a change with both an old and a new side
MOVED = "#8a877f"  # dark gray: the cloud around a part the layout only moved
RELOCATED = "#c25e00"  # amber: the cloud and arrow of a part moved in the design
STATUSES = ("added", "removed", "changed", "moved")
_COLORS = {"added": NEW, "removed": OLD, "changed": CHANGED, "moved": MOVED}

Box = tuple[float, float, float, float]


class DiffError(ICTDesignError):
    """Two drawings that can't be compared."""


@dataclass(frozen=True, slots=True)
class Part:
    """One shape as drawn: the ``shape``, its ``transform`` to the drawing, its ``layer``, the
    ``owner`` it belongs to (the id or title of the shape or the nearest group around it, empty
    when none has one, with ``owner_label`` the name to show for it and ``owner_data`` its
    ``Meta`` kind and data) and its ``bounds``."""

    shape: object
    transform: Transform
    layer: str
    owner: str = ""
    owner_label: str = ""
    bounds: Box | None = None
    owner_data: tuple = ()


@dataclass(frozen=True, slots=True)
class Motion:
    """How a part that kept its shapes moved: its center from (``x_mm``, ``y_mm``) by
    ``dx_mm`` and ``dy_mm`` (drawing units, y down), turned ``rotate_deg`` counter-clockwise on
    the page and scaled by ``scale``."""

    dx_mm: float = 0.0
    dy_mm: float = 0.0
    rotate_deg: float = 0.0
    scale: float = 1.0
    x_mm: float = 0.0  # the center it moved from
    y_mm: float = 0.0

    def __bool__(self) -> bool:
        return bool(self.dx_mm or self.dy_mm or self.rotate_deg or self.scale != 1.0)

    @property
    def distance_mm(self) -> float:
        """How far its center moved."""
        return math.hypot(self.dx_mm, self.dy_mm)

    @property
    def verb(self) -> str:
        """``"Moved"``, ``"Rotated"``, ``"Scaled"`` or a combination: ``"Moved and rotated"``."""
        words = [w for w, on in (("moved", self.distance_mm > 0), ("rotated", self.rotate_deg),
                                 ("scaled", self.scale != 1.0)) if on]  # fmt: skip
        text = ", ".join(words[:-1]) + (" and " if len(words) > 1 else "") + words[-1]
        return text.capitalize()

    def describe(self, units: str = "mm") -> str:
        """``"2.4 m right, 300 mm down; rotated 90°"`` (page directions, y down).

        >>> Motion(2400, -300, 90).describe()
        '2.4 m right, 300 mm up; rotated 90° counter-clockwise'
        >>> Motion(scale=1.5).describe()
        'scaled ×1.5'
        """
        parts = []
        for v, pos, neg in ((self.dx_mm, "right", "left"), (self.dy_mm, "down", "up")):
            if v:
                parts.append(f"{_length(abs(v), units)} {pos if v > 0 else neg}")
        text = ", ".join(parts)
        turns = []
        if abs(self.rotate_deg) == 180:
            turns.append("rotated 180°")
        elif self.rotate_deg:
            way = "counter-clockwise" if self.rotate_deg > 0 else "clockwise"
            turns.append(f"rotated {abs(self.rotate_deg):g}° {way}")
        if self.scale != 1.0:
            turns.append(f"scaled ×{self.scale:g}")
        return "; ".join([t for t in (text, ", ".join(turns)) if t])


def _tidy(v: float) -> float:
    return round(v, 6) + 0.0  # no -0.0


def _length(v: float, units: str) -> str:
    if units == "mm" and v >= 1000:
        return f"{v / 1000:.2f}".rstrip("0").rstrip(".") + " m"
    return f"{v:.1f}".rstrip("0").rstrip(".") + f" {units}"


@dataclass(frozen=True, slots=True)
class Change:
    """A group of related changes: its ``number`` (in reading order, top to bottom and left
    to right), ``status``, a ``label``, the ``layer`` most of it is on, the ``old`` and ``new``
    parts that differ, and the ``areas`` it covers (a cloud is drawn around each).

    The status is ``"added"`` (only new parts), ``"removed"`` (only old ones), ``"changed"``
    (both, or some parts moved and others differ) or ``"moved"`` (nothing differs but where it
    is). ``moved_from`` and ``moved_to`` are the parts that only moved, as they were and are;
    ``offset``, when the part moved and changed, is how far it moved, so the old parts can be
    drawn where the part is now and only what differs shows. ``motion`` says how a part that
    kept its shapes moved, turned or scaled, when one move does it. ``layout`` marks a move
    the drawing's layout made (``compare(moves=True)``), not the design."""

    number: int
    status: str
    label: str
    layer: str
    old: tuple[Part, ...] = ()
    new: tuple[Part, ...] = ()
    areas: tuple[Box, ...] = ()
    moved_from: tuple[Part, ...] = ()
    moved_to: tuple[Part, ...] = ()
    offset: tuple[float, float] | None = None
    motion: Motion | None = None
    layout: bool = False

    @property
    def bounds(self) -> Box:
        """The extent of every area."""
        return _union(self.areas)

    @property
    def layer_name(self) -> str:
        """The change's layer in the drawing of the comparison: ``changes/03``, or for a part
        the layout only moved, ``moved/12``."""
        top = "moved" if self.status == "moved" and self.layout else "changes"
        return f"{top}{SEP}{self.number:02d}"

    @property
    def title(self) -> str:
        """The status as a word, or how it moved: ``"Changed"``, ``"Moved and rotated"``,
        ``"Moved, with changes"``."""
        if self.status == "moved":
            return self.motion.verb if self.motion else "Reshaped"
        if self.status == "changed" and self.motion and not self.layout and not self.offset:
            return f"{self.motion.verb}, with changes"
        return self.status.capitalize()

    def describe(self, units: str = "mm") -> str:
        """``"3. Changed: MDA-05 (equipment)"``, or for a part that moved, how:
        ``"5. Moved: BC17 (equipment), 300 mm right"``."""
        text = f"{self.number}. {self.title}: {self.label} ({_layer_text(self.layer)})"
        return text + (f", {self.motion.describe(units)}" if self.motion else "")


@dataclass(frozen=True, slots=True)
class DrawingDiff:
    """The comparison of two drawings (see ``compare``): the shapes they share, ``same``, as
    drawn in the new one, and the ``changes``."""

    old: Drawing
    new: Drawing
    same: tuple[Part, ...]
    changes: tuple[Change, ...]
    layout: bool = False  # compared with moves=True: the layout moves parts

    def __bool__(self) -> bool:
        """True when the drawings differ."""
        return bool(self.changes)

    def count(self, status: str) -> int:
        """How many changes have ``status``."""
        return sum(c.status == status for c in self.changes)

    def log(self) -> dict:
        """The comparison as plain data, for a transmittal or a document system: each
        revision's content hash and the changes, each with its number, status, title, label,
        layer, motion, the ids and titles of the parts it touches, and its areas.

        >>> from ictdesigntools.draw import Drawing, Rect
        >>> log = compare(Drawing(), Drawing().add(Rect(0, 0, 5, 5, title="R1"))).log()
        >>> log["changes"][0]["status"], log["changes"][0]["parts"]
        ('added', ['title:R1'])
        """
        from .store import content_hash

        def entry(c: Change) -> dict:
            out = {"number": c.number, "status": c.status, "title": c.title, "label": c.label,
                   "layer": c.layer, "areas": [[_tidy(v) for v in a] for a in c.areas],
                   "parts": sorted({p.owner for p in (*c.old, *c.new, *c.moved_from,
                                                      *c.moved_to) if p.owner})}  # fmt: skip
            if c.motion:
                m = c.motion
                out["motion"] = {"dx": _tidy(m.dx_mm), "dy": _tidy(m.dy_mm),
                                 "rotate_deg": m.rotate_deg, "scale": m.scale,
                                 "description": m.describe(self.new.units)}  # fmt: skip
            if c.layout:
                out["layout"] = True
            return out

        return {
            "old": content_hash(self.old),
            "new": content_hash(self.new),
            "units": self.new.units,
            "unchanged": len(self.same),
            "totals": {s: self.count(s) for s in STATUSES},
            "changes": [entry(c) for c in self.changes],
        }

    def summary(self) -> str:
        """A line of totals, then a line for each change."""
        n, same = len(self.changes), len(self.same)
        totals = ", ".join(f"{self.count(s)} {s}" for s in STATUSES)
        head = (f"{n} change{'' if n == 1 else 's'}: {totals}; "
                f"{same} shape{'' if same == 1 else 's'} unchanged.")  # fmt: skip
        units = self.new.units
        return "\n".join([head, *(c.describe(units) for c in self.changes)])

    def drawing(self, *, clouds: bool = True, key: bool = True, unchanged: bool = True,
                show_moves: bool | None = None, title: str = "") -> Drawing:  # fmt: skip
        """The comparison as a drawing, for any output.

        What is unchanged is light gray, on ``unchanged`` and a sublayer for each of its
        original layers; each change is a layer of its own (``changes/01``, labeled with its
        number, status and name) holding its old shapes in blue (``changes/01/old``) and new
        ones in red (``changes/01/new``), with a revision cloud and a numbered delta around it
        (``changes/01/labels``). ``key`` adds a list of the changes to the right, on ``notes``.

        Parameters
        ----------
        clouds
            Draw a revision cloud and numbered delta around each change.
        key
            List the changes, with the colors' meaning, beside the drawing.
        unchanged
            Draw the unchanged shapes (in gray); False shows only the changes.
        show_moves
            Show the parts the layout only moved (``moved/12``, from ``compare(moves=True)``)
            when the drawing is opened. By default their layers are hidden, ready to switch
            on, and the parts are drawn in gray where they are now, so a diagram whose layout
            shifted shows only what changed. A part moved in the design, as drawn, is a
            change like any other, with an arrow from where it was to where it is.
        title
            The drawing's title; by default the new drawing's, marked as a comparison.
        """
        return _render(self, clouds=clouds, key=key, unchanged=unchanged,
                       moves=bool(show_moves), title=title)  # fmt: skip


def compare(old, new, *, tolerance: float = 0.01, gap: float | None = None,
            ignore_layers: Iterable[str] = (), moves: bool = False) -> DrawingDiff:  # fmt: skip
    """The differences between two versions of a drawing, shape by shape.

    Parameters
    ----------
    old, new
        The versions: ``Drawing``\\s; stored drawings (paths to the ``.json`` or ``.svg``
        files ``draw.store.save`` writes, or what ``draw.store.load`` reads); or anything with a
        ``drawing()`` method that gives one, such as a ``Schematic`` or a chart.
    tolerance
        How far, in drawing units, a coordinate, size or line width may move and still be the
        same.
    gap
        How close, in drawing units, a shape that belongs to nothing must be to a change to
        join it; by default 2% of the larger drawing's diagonal.
    ignore_layers
        Layers (with their sublayers) not to compare, such as a title block's ``frame`` whose
        date changes with every issue. Their shapes are drawn as unchanged, from the new
        drawing.
    moves
        Tell a part that only moved from one that changed, and mark it ``"moved"``: a part
        whose ``Meta`` (kind and data) or title is the same and whose shapes look the same
        (kind, text and style) wherever they are, such as a switch a diagram's layout moved
        and the links it reshaped; or shapes that belong to nothing, moved together by the
        same distance. Without it every moved shape is a change, as in a pixel overlay.

    Returns
    -------
    DrawingDiff
        The unchanged shapes and the numbered changes.

    Raises
    ------
    DiffError
        The drawings are in different units, or ``tolerance`` is not positive.

    Examples
    --------
    >>> from ictdesigntools.draw import Drawing, Line
    >>> a = Drawing().add(Line(0, 0, 10, 0, stroke="#000"))
    >>> b = Drawing().add(Line(0, 0, 12, 0, stroke="#000"))
    >>> [c.status for c in compare(a, b).changes]
    ['changed']
    >>> bool(compare(a, a))
    False
    """
    old, new = _as_drawing(old), _as_drawing(new)
    if old.units != new.units:
        raise DiffError(f"The old drawing is in {old.units} and the new one in {new.units}; "
                        "draw both in the same units.")  # fmt: skip
    if not tolerance > 0:
        raise DiffError(f"tolerance must be more than 0, not {tolerance}.")
    ignored = tuple(ignore_layers)
    old_parts, new_parts = list(parts(old)), list(parts(new))
    if gap is None:
        boxes = [p.bounds for p in (*old_parts, *new_parts) if p.bounds]
        x0, y0, x1, y1 = _union(boxes) if boxes else (0.0, 0.0, 0.0, 0.0)
        gap = 0.02 * math.hypot(x1 - x0, y1 - y0)
    old_parts, new_parts = _labels_owned(old_parts, gap), _labels_owned(new_parts, gap)

    def skip(p: Part) -> bool:
        return any(p.layer == n or p.layer.startswith(n + SEP) for n in ignored)

    keyed_old = defaultdict(list)
    for p in old_parts:
        if not skip(p):
            keyed_old[(p.owner, signature(p, old, tolerance))].append(p)
    same: list[Part] = []
    added: list[Part] = []
    for p in new_parts:
        if skip(p):
            same.append(p)
            continue
        bucket = keyed_old.get((p.owner, signature(p, new, tolerance)))
        if bucket:
            bucket.pop(0)
            same.append(p)
        else:
            added.append(p)
    removed = [p for bucket in keyed_old.values() for p in bucket]
    order = {id(p): i for i, p in enumerate(old_parts)}
    removed.sort(key=lambda p: order[id(p)])
    found = _group(removed, added, gap, (old, new, tolerance), moves)
    return DrawingDiff(old, new, tuple(same), found, layout=moves)


def overlay(old, new, **kw) -> Drawing:
    """The comparison of ``old`` and ``new`` drawn at once: ``compare(old, new).drawing()``.
    Keywords go to ``compare``.

    >>> from ictdesigntools.draw import Drawing, Rect
    >>> d = overlay(Drawing().add(Rect(0, 0, 5, 5)), Drawing().add(Rect(1, 0, 5, 5)))
    >>> [n.name for n in d.layer_tree()]
    ['changes', 'notes']
    """
    return compare(old, new, **kw).drawing()


# --- walking and matching ---------------------------------------------------------------------


def _as_drawing(x) -> Drawing:
    if isinstance(x, Drawing):
        return x
    if isinstance(x, str | PurePath):
        from .store import load

        return load(x).drawing
    if isinstance(getattr(x, "drawing", None), Drawing):  # a stored drawing, read back
        return x.drawing
    make = getattr(x, "drawing", None)
    if callable(make):
        d = make()
        if isinstance(d, Drawing):
            return d
    raise DiffError(f"Can't compare a {type(x).__name__}: give a Drawing, a stored drawing "
                    "(a path, or what draw.store.load reads), or something with a drawing() "
                    "method that returns one.")  # fmt: skip


def _owner(node, inherited: tuple[str, str, tuple]) -> tuple[str, str, tuple]:
    """The (key, label, data) of what a shape or group is: its Meta id, else its title. The
    data is what the model says of it (its Meta's kind and data), to tell a part that only
    moved from one that changed."""
    meta = getattr(node, "meta", Meta())
    title = getattr(node, "title", "")
    if isinstance(node, Use):
        title = title or node.component.title
    if meta.id:
        name = dict(meta.data).get("name", "")
        label = title or name or (f"{meta.kind} {meta.id}" if meta.kind else meta.id)
        return f"id:{meta.id}", label, (meta.kind, meta.data)
    if title:
        return f"title:{title}", title, ()
    return inherited


def parts(drawing: Drawing) -> Iterator[Part]:
    """Every shape of ``drawing`` as drawn, with its transform, layer, owner and bounds."""

    def visit(items, t: Transform, layer: str, owner: tuple[str, str, tuple]):
        for it in items:
            if isinstance(it, Group):
                yield from visit(it.items, t @ it.transform, drawing.layer_of(it, layer),
                                 _owner(it, owner))  # fmt: skip
            elif isinstance(it, Use):
                yield from visit(it.component.items, t @ it.transform,
                                 drawing.layer_of(it, layer), _owner(it, owner))  # fmt: skip
            elif isinstance(it, Component):
                continue
            else:
                key, label, data = _owner(it, owner)
                yield Part(it, t, drawing.layer_of(it, layer), key, label,
                           shape_bounds(it, t, drawing.font), data)  # fmt: skip

    yield from visit(drawing.items, IDENTITY, "0", ("", "", ()))


_SKIP = {"meta", "title", "style", "layer"}
_XY = {Rect: (("x", "y"),), Circle: (("cx", "cy"),), Ring: (("cx", "cy"),),
       Arc: (("cx", "cy"),), Text: (("x", "y"),), Line: (("x1", "y1"), ("x2", "y2")),
       Dim: (("x1", "y1"), ("x2", "y2")), Earth: (("x", "y"),)}  # fmt: skip


def _placed(shape, t: Transform) -> tuple[object, Transform]:
    """The shape with a transform that only moves it folded into its coordinates, so the same
    shape drawn at (10, 0), or at (0, 0) in a group moved by 10, is the same."""
    if (t.a, t.b, t.c, t.d) != (1.0, 0.0, 0.0, 1.0) or (t.e, t.f) == (0.0, 0.0):
        return shape, t
    if isinstance(shape, (Polygon, Polyline)):
        return replace(shape, points=tuple((x + t.e, y + t.f) for x, y in shape.points)), IDENTITY
    pairs = _XY.get(type(shape))
    if not pairs:
        return shape, t
    moved = {}
    for fx, fy in pairs:
        moved[fx] = getattr(shape, fx) + t.e
        moved[fy] = getattr(shape, fy) + t.f
    if isinstance(shape, Earth):
        moved["holes"] = tuple((x + t.e, y + t.f, w, h) for x, y, w, h in shape.holes)
    return replace(shape, **moved), IDENTITY


def _round(value, tol: float):
    """``value`` in steps of ``tol``, a half step rounding up whatever float noise it carries
    (1896.575 and 1896.5749999999998 are one value)."""
    if isinstance(value, float | int) and not isinstance(value, bool):
        q = math.floor(value / tol + 0.5 + 1e-7)
        return q if q else 0  # no -0
    if isinstance(value, tuple):
        return tuple(_round(v, tol) for v in value)
    return value


def signature(p: Part, drawing: Drawing, tolerance: float = 0.01) -> tuple:
    """What a part looks like, to ``tolerance``: its kind, geometry, text and resolved style.
    Two parts with the same signature draw the same; ids, titles and layers don't count."""
    shape, t = _placed(p.shape, p.transform)
    geometry = tuple((f.name, _round(getattr(shape, f.name), tolerance)) for f in fields(shape)
                     if f.name not in _SKIP)  # fmt: skip
    matrix = tuple(round(v, 6) for v in (t.a, t.b, t.c, t.d)) + _round((t.e, t.f), tolerance)
    look = ()
    if isinstance(shape, (Rect, Circle, Polygon, Polyline, Arc, Line, Text)):
        s = drawing.style(shape)
        width = s.width if s.width is not None else drawing.stroke
        look = (s.fill, s.stroke, _round(width, tolerance), bool(s.dash), s.color, s.opacity,
                (s.linetype or "").upper())  # fmt: skip
    elif isinstance(shape, Dim):
        look = (_round(drawing.font, tolerance),)
    return (type(shape).__name__, geometry, matrix, look)


# --- grouping ---------------------------------------------------------------------------------


def _labels_owned(ps: list[Part], gap: float) -> list[Part]:
    """Shapes that belong to nothing given to the part they label or detail: text to the
    owned part nearest it, within ``gap`` or two text heights (a switch's ratio under it, a
    cabinet's name on it), another shape to an owned part on its layer that holds it
    (a cabinet's front edge). Others, such as a check's problem markers, stay loose."""
    cell = gap or 1.0
    grid: dict[tuple[int, int], list[tuple[int, Part]]] = defaultdict(list)
    for n, p in enumerate(ps):
        if p.owner and p.bounds:
            x0, y0, x1, y1 = p.bounds
            for i in range(math.floor(x0 / cell), math.floor(x1 / cell) + 1):
                for j in range(math.floor(y0 / cell), math.floor(y1 / cell) + 1):
                    grid[(i, j)].append((n, p))
    out = []
    for p in ps:
        if p.owner or not p.bounds:
            out.append(p)
            continue
        text = isinstance(p.shape, Text)
        x0, y0, x1, y1 = p.bounds
        reach = max(gap, 2 * p.shape.size * p.transform.scale_factor) if text else 0.0
        r = math.ceil(reach / cell)
        near: dict[int, Part] = {}
        for i in range(math.floor(x0 / cell) - r, math.floor(x1 / cell) + r + 1):
            for j in range(math.floor(y0 / cell) - r, math.floor(y1 / cell) + r + 1):
                near.update(grid.get((i, j), ()))
        # Nearest first; of those it touches, the one it lies most within, then the smallest
        # (a cabinet's name lies within the cabinet and the room around it too), then the
        # closest, then the first drawn. Measures are rounded, so the same drawing stored and
        # read back (to a millionth) ties the same way.
        b = p.bounds
        ranked = sorted(((round(_distance(b, q.bounds), 3), -round(_overlap(b, q.bounds), 2),
                          round(_area(q.bounds), 1), round(_center_gap(b, q.bounds), 3)), k)
                        for k, q in near.items() if _distance(b, q.bounds) <= reach
                        and (text or (q.layer == p.layer and _inside(b, q.bounds))))  # fmt: skip
        if ranked:
            q = near[ranked[0][1]]
            p = replace(p, owner=q.owner, owner_label=q.owner_label, owner_data=q.owner_data)
        out.append(p)
    return out


def _union(boxes) -> Box:
    boxes = list(boxes)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def _distance(a: Box, b: Box) -> float:
    dx = max(0.0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0.0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy)


def _center_gap(a: Box, b: Box) -> float:
    return math.hypot((a[0] + a[2] - b[0] - b[2]) / 2, (a[1] + a[3] - b[1] - b[3]) / 2)


def _clusters(items: list, box, gap: float) -> list[list]:
    """``items`` gathered into groups whose boxes come within ``gap`` of each other."""
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    boxes = [box(it) for it in items]
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if _distance(boxes[i], boxes[j]) <= gap:
                parent[find(i)] = find(j)
    out: dict[int, list] = {}
    for i, it in enumerate(items):
        out.setdefault(find(i), []).append(it)
    return list(out.values())


def _size(p: Part, tolerance: float) -> tuple:
    b = p.bounds
    return _round((b[2] - b[0], b[3] - b[1]), tolerance)


def _look(p: Part, drawing: Drawing, tolerance: float) -> tuple:
    """What a part looks like wherever it is: its kind, text and style."""
    it = p.shape
    if isinstance(it, Ring):
        return ("Ring", it.stroke, it.bore, it.edge)
    return (type(it).__name__, getattr(it, "text", ""), signature(p, drawing, tolerance)[3])


def _offset(a: Part, b: Part) -> tuple[float, float]:
    return b.bounds[0] - a.bounds[0], b.bounds[1] - a.bounds[1]


def _align(old: list[Part], new: list[Part], d_old: Drawing, d_new: Drawing, tolerance: float,
           min_votes: int) -> list[tuple[Part, Part, tuple[float, float]]]:  # fmt: skip
    """Pairs of an old and a new part that are the same shape moved, by the distances that
    most of them moved: each candidate pair (same look and size) votes for its distance, and
    the distances with at least ``min_votes`` are tried, most votes first."""
    by_look: dict[tuple, list[Part]] = defaultdict(list)
    for q in new:
        by_look[(_look(q, d_new, tolerance), _size(q, tolerance))].append(q)
    votes: Counter = Counter()
    first: dict[tuple, tuple[float, float]] = {}
    for p in old:
        for q in by_look.get((_look(p, d_old, tolerance), _size(p, tolerance)), ()):
            offset = _offset(p, q)
            key = _round(offset, tolerance)
            votes[key] += 1
            first.setdefault(key, offset)
    pairs = []
    left_old, left_new = list(old), list(new)
    for move, n in votes.most_common():
        if n < min_votes or not left_old or not left_new:
            break
        # The distance as measured, not as rounded: a move of 41.165 rounded to 41.17 would
        # put every shape half a tolerance from where it landed, and some across a step.
        dx, dy = first[move]
        there = Transform.translate(dx, dy)
        waiting: dict[tuple, list[Part]] = defaultdict(list)
        for q in left_new:
            waiting[signature(q, d_new, tolerance)].append(q)
        kept = []
        for p in left_old:
            bucket = waiting.get(signature(replace(p, transform=there @ p.transform), d_old,
                                           tolerance))  # fmt: skip
            if bucket:
                q = bucket.pop(0)
                pairs.append((p, q, (dx, dy)))
                left_new.remove(q)
            else:
                kept.append(p)
        left_old = kept
    return pairs


def _group(removed: list[Part], added: list[Part], gap: float,
           ctx: tuple[Drawing, Drawing, float], layout: bool) -> tuple[Change, ...]:  # fmt: skip
    removed = [p for p in removed if p.bounds]
    added = [p for p in added if p.bounds]
    # Entries are (side, part): "old" and "new" are changes; "from" and "to" are the two ends of
    # a part that only moved (the same shape, at another place).
    groups: dict[object, list] = defaultdict(list)
    offsets: dict[object, tuple[float, float]] = {}
    sides = {"old": ("old", "from"), "new": ("new", "to")}

    frozen: dict[object, dict[str, list[Box]]] = {}

    def freeze() -> None:
        """Take the groups' shapes as they are, so what joins a group doesn't draw more in."""
        frozen.clear()
        for key, g in groups.items():
            frozen[key] = {side: [p.bounds for s, p in g if s in sides[side]] for side in sides}

    def nearest(box: Box, side: str):
        """The group with a shape on ``side`` nearest ``box``, within the gap."""
        best = None
        for key, by_side in frozen.items():
            for b in by_side[side]:
                rank = (_distance(box, b), _center_gap(box, b))
                if rank[0] <= gap and (best is None or rank < best[0]):
                    best = (rank, key)
        return best[1] if best else None

    pairs_loose = []
    d_old, d_new, tolerance = ctx
    if layout:
        owners = {p.owner for p in removed if p.owner} & {p.owner for p in added if p.owner}
        for owner in owners:
            pairs = _align([p for p in removed if p.owner == owner],
                           [p for p in added if p.owner == owner], d_old, d_new, tolerance,
                           1)  # fmt: skip
            for p, q, move in pairs:
                groups[owner] += [("from", p), ("to", q)]
                offsets.setdefault(owner, move)
        pairs_loose = _align(
            [p for p in removed if not p.owner],
            [p for p in added if not p.owner],
            d_old,
            d_new,
            tolerance,
            2,
        )
        paired = {id(p) for g in groups.values() for _, p in g}
        paired |= {id(p) for pq in pairs_loose for p in pq[:2]}
        removed = [p for p in removed if id(p) not in paired]
        added = [p for p in added if id(p) not in paired]
    loose_parts = []
    for side, ps in (("old", removed), ("new", added)):
        for p in ps:
            if p.owner:
                groups[p.owner].append((side, p))
            else:
                loose_parts.append((side, p))
    # Shapes that belong to nothing but moved (a part's label, a legend) join the group they
    # moved beside, or gather with what moved the same distance near them.
    by_move: dict[tuple, list] = defaultdict(list)
    freeze()
    for p, q, move in pairs_loose:
        key = nearest(q.bounds, "new")
        if key is None:
            by_move[_round(move, tolerance)].append((p, q, move))
        else:
            groups[key] += [("from", p), ("to", q)]
    for i, trio in enumerate(by_move.values()):
        for j, cluster in enumerate(_clusters(trio, lambda t: t[1].bounds, gap)):
            key = ("moved", i, j)
            groups[key] = [e for p, q, _ in cluster for e in (("from", p), ("to", q))]
            offsets[key] = cluster[0][2]
    # A shape that belongs to nothing (a label, a leader) joins the group whose shapes on its
    # side (old or new) are nearest, within the gap. Of the rest, text gathers with its
    # neighbors on the same layer, and other shapes with those of the same kind and style on
    # the same layer, wherever they are (every new problem marker of a check is one change,
    # clouded where each one is).
    left: dict[tuple, list] = defaultdict(list)
    freeze()
    for side, p in loose_parts:
        key = nearest(p.bounds, side)
        if key is not None:
            groups[key].append((side, p))
        elif isinstance(p.shape, Text):
            left[(p.layer, "text")].append((side, p))
        else:
            left[(p.layer, type(p.shape).__name__, getattr(p.shape, "style", ""))].append((side, p))
    found = list(groups.items())
    for kind, tagged in left.items():
        if kind[1] == "text":
            found += [
                ((kind, i), c) for i, c in enumerate(_clusters(tagged, lambda t: t[1].bounds, gap))
            ]
        else:
            found.append((kind, tagged))
    found = _replacements(found)
    if not layout:
        found = _relocations(found, ctx)
    changes = [_change(g, offsets.get(key), gap, ctx, layout) for key, g in found]
    tol = gap / 2 or 1.0
    changes.sort(key=lambda c: (c.layout, round(c.bounds[1] / tol), c.bounds[0]))
    return tuple(replace(c, number=i + 1) for i, c in enumerate(changes))


def _inside(a: Box, b: Box) -> bool:
    """Whether ``a`` lies within ``b`` (edges included)."""
    eps = 1e-6
    return a[0] >= b[0] - eps and a[1] >= b[1] - eps and a[2] <= b[2] + eps and a[3] <= b[3] + eps


def _area(b: Box) -> float:
    return (b[2] - b[0]) * (b[3] - b[1])


def _overlap(a: Box, b: Box) -> float:
    """The area two boxes share, over the smaller one's."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / smaller if w > 0 and h > 0 and smaller > 0 else 0.0


def _replacements(found: list) -> list:
    """A part that only went and one that only came in its place are one change: a part
    replaced by another (a cabinet swapped for a battery cabinet)."""

    def only(side: str) -> list[int]:
        return [i for i, (_, g) in enumerate(found)
                if all(s == side for s, _ in g) and any(p.owner for _, p in g)]  # fmt: skip

    gone, came = only("old"), only("new")
    owned = lambda g: [p for _, p in g if p.owner]  # noqa: E731 (a local shorthand)
    merged: dict[int, int] = {}
    for i in gone:
        a = _union(p.bounds for p in owned(found[i][1]))
        best = max(((_overlap(a, _union(p.bounds for p in owned(found[j][1]))), j)
                    for j in came if j not in merged.values()), default=(0.0, -1))  # fmt: skip
        if best[0] > 0.5:
            merged[i] = best[1]
    out = []
    for i, (key, g) in enumerate(found):
        if i in merged.values():
            continue
        out.append((key, g + found[merged[i]][1]) if i in merged else (key, g))
    return out


def _relocations(found: list, ctx: tuple[Drawing, Drawing, float]) -> list:
    """A part that went and one that came elsewhere, whose shapes one move, turn or scale
    lands on each other (all but text, which may name its new place), are one part moved:
    a cabinet moved from one row to another, renamed for its new grid position. Only parts
    named by their title count (a ``Meta`` id says who a part is, so a new id is a new part),
    and only their own shapes; what joined them (a check's marker beside them) comes along."""

    def owned(g: list, side: str) -> tuple[Part, ...]:  # by title: an id is who it is
        return tuple(p for s, p in g if s == side and p.owner.startswith("title:"))

    def solid(ps) -> list[Part]:
        return [p for p in ps if not isinstance(p.shape, Text)]

    gone = [i for i, (_, g) in enumerate(found) if owned(g, "old") and not owned(g, "new")]
    came = [i for i, (_, g) in enumerate(found) if owned(g, "new") and not owned(g, "old")]
    merged: dict[int, int] = {}
    for i in gone:
        old = owned(found[i][1], "old")
        if not solid(old):
            continue
        best = None
        for j in came:
            new = owned(found[j][1], "new")
            if j in merged.values() or len(solid(old)) != len(solid(new)):
                continue
            motion, hit_old, hit_new = _best_motion(old, new, *ctx)
            if motion and len(solid(hit_old)) == len(solid(old)) == len(solid(hit_new)):
                rank = (len(hit_old), -motion.distance_mm)
                if best is None or rank > best[0]:
                    best = (rank, j)
        if best:
            merged[i] = best[1]
    out = []
    for i, (key, g) in enumerate(found):
        if i in merged.values():
            continue
        out.append((key, g + found[merged[i]][1]) if i in merged else (key, g))
    return out


def _change(g: list, offset, gap: float, ctx: tuple[Drawing, Drawing, float],
            layout: bool) -> Change:  # fmt: skip
    """A group's entries as a change: its status, label, layer, motion and areas."""
    pick = lambda side: tuple(p for s, p in g if s == side)  # noqa: E731 (a local shorthand)
    old, new, moved_from, moved_to = pick("old"), pick("new"), pick("from"), pick("to")
    if not old and not new:
        status = "moved"
    elif (old and new) or moved_to:
        status = "changed"
    else:
        status = "added" if new else "removed"
    tolerance = ctx[2]
    motion = None
    if status == "changed" and layout and _same_model(old + moved_from, new + moved_to):
        # The same part, by what the model says of it: its shapes that look alike wherever
        # they are only moved or reshaped (a link a layout rerouted); the rest changed.
        old, new, gone, came = _pair_looks(old, new, *ctx)
        moved_from, moved_to = moved_from + gone, moved_to + came
        if not old and not new:
            status = "moved"
    elif status == "changed" and not layout and _owned_both(old, new):
        # As drawn, a part whose shapes all look alike and sit where one move, turn or scale
        # puts them only moved; one with some of them alike moved and changed.
        mine = (tuple(p for p in old if p.owner), tuple(p for p in new if p.owner))
        along = (tuple(p for p in old if not p.owner), tuple(p for p in new if not p.owner))
        motion, gone, came = _best_motion(*mine, *ctx, along)
        landed = {id(x) for x in (*gone, *came)}
        renamed = {p.owner for p in old} != {p.owner for p in new}  # relocated: names follow
        if motion and all(id(x) in landed or (renamed and isinstance(x.shape, Text))
                          for x in (*old, *new)):  # fmt: skip
            status, old, new, moved_from, moved_to = "moved", (), (), old, new
    if motion is None and moved_to and (status == "moved" or not layout):
        motion = _fit(moved_from, moved_to, tolerance)
    shift = Transform.translate(*offset) if offset else IDENTITY
    drawn = [p.bounds for p in new] + [_moved_box(p.bounds, shift) for p in old]
    if not drawn:
        drawn = [p.bounds for p in moved_to]
        if not layout:  # where it was, too: a cloud at each end of the arrow
            drawn += [p.bounds for p in moved_from]
    areas = tuple(_union(c) for c in _clusters(drawn, lambda b: b, gap))
    main = [p for _, p in g if p.owner] or [p for _, p in g]
    layer = Counter(p.layer for p in main).most_common(1)[0][0]
    label = _label(g)
    if motion:
        label = label.replace(" replaced by ", " to ")
    return Change(0, status, label, layer, old, new, areas, moved_from, moved_to,
                  offset if old and offset else None, motion,
                  layout and status == "moved")  # fmt: skip


def _owned_both(old: tuple[Part, ...], new: tuple[Part, ...]) -> bool:
    """Whether both sides belong to some part (the same, or one relocated and renamed)."""
    return any(p.owner for p in old) and any(p.owner for p in new)


def _corners(p: Part) -> list[tuple[float, float]]:
    """Points on a part that follow it through a move, turn or scale, in a fixed order."""
    it = p.shape
    if isinstance(it, Rect):
        pts = [(it.x, it.y), (it.x + it.w, it.y), (it.x + it.w, it.y + it.h), (it.x, it.y + it.h)]
    elif isinstance(it, (Circle, Ring)):
        r = it.r if isinstance(it, Circle) else it.r_outer
        pts = [(it.cx, it.cy), (it.cx + r, it.cy)]
    elif isinstance(it, Text):
        pts = [(it.x, it.y), Transform.rotate(it.rotate, it.x, it.y).apply(it.x + it.size, it.y)]
    else:
        pts = outline(it, 2.5)
    return [p.transform.apply(x, y) for x, y in pts]


_LINES = (Line, Polyline, Arc)  # reshaped, not turned or scaled, when they don't fit a move


def _hypotheses(p: Part, q: Part) -> Iterator[Transform]:
    """The moves, turns and scales that could take ``p`` onto ``q``: a rectangle from each
    corner, text by its baseline, a line by its translation only."""
    a, b = _corners(p), _corners(q)
    if len(a) != len(b) or not a:
        return
    if isinstance(p.shape, _LINES) or len(a) < 2:
        yield Transform.translate(b[0][0] - a[0][0], b[0][1] - a[0][1])
        return
    shifts = range(4) if isinstance(q.shape, Rect) and len(b) == 4 else range(1)
    for k in shifts:
        found = _similarity(a, b[k:] + b[:k])
        if found:
            yield found[0]


def _lands(t: Transform, p: Part, q: Part, tolerance: float) -> bool:
    """Whether ``t`` puts ``p`` on ``q`` (a rectangle from any corner)."""
    a, b = [t.apply(x, y) for x, y in _corners(p)], _corners(q)
    if len(a) != len(b):
        return False
    orders = [b]
    if isinstance(q.shape, Rect) and len(b) == 4:
        orders = [b[k:] + b[:k] for k in range(4)]
    elif isinstance(q.shape, Line):
        orders = [b, b[::-1]]  # a line turned half round runs the other way
    return any(max(math.dist(u, v) for u, v in zip(a, o, strict=True)) <= 10 * tolerance
               for o in orders)  # fmt: skip


def _best_motion(old: tuple[Part, ...], new: tuple[Part, ...], d_old: Drawing, d_new: Drawing,
                 tolerance: float, extra: tuple[tuple, tuple] | None = None,
                 ) -> tuple[Motion | None, tuple, tuple]:  # fmt: skip
    """The one move, turn and scale that puts the most of ``old`` on look-alike parts of
    ``new``, and the parts it pairs, in order. Each look-alike pair proposes the motions that
    would take one onto the other, and the motion that lands most pairs wins, counting shapes
    before text (which is set upright whichever way its part faces): then the fewest turns
    and the least scaling, so a cabinet's square outline doesn't read as turned. ``extra``
    (old, new) are parts that came along with them (a cabinet's clearances): paired too where
    the same motion lands them, without changing the motion."""
    by_look: dict[tuple, list[Part]] = defaultdict(list)
    for q in new:
        by_look[_look(q, d_new, tolerance)].append(q)
    candidates = [(p, q) for p in old for q in by_look.get(_look(p, d_old, tolerance), ())]
    best: tuple | None = None
    tried: set = set()
    for p, q in candidates:
        for t in _hypotheses(p, q):
            key = _round((t.a, t.b, t.c, t.d, t.e, t.f), tolerance)
            if key in tried:
                continue
            tried.add(key)
            gone, came, used = [], [], set()
            for p2, q2 in candidates:
                if id(p2) in used or id(q2) in used or not _lands(t, p2, q2, tolerance):
                    continue
                used |= {id(p2), id(q2)}
                gone.append(p2)
                came.append(q2)
            turn = abs(math.atan2(t.b, t.a))
            solid = sum(not isinstance(p2.shape, Text) for p2 in gone)  # text reads upright
            rank = (solid, len(gone), -round(turn, 3), -abs(math.hypot(t.a, t.b) - 1))
            if best is None or rank > best[0]:
                best = (rank, gone, came, t)
    if best is None or not best[1]:
        return None, (), ()
    gone, came = tuple(best[1]), tuple(best[2])
    motion = _fit(gone, came, tolerance)
    for p2 in extra[0] if extra else ():  # what came along, landed by the same motion
        for q2 in extra[1]:
            if (all(q2 is not c for c in came)
                    and _look(p2, d_old, tolerance) == _look(q2, d_new, tolerance)
                    and _lands(best[3], p2, q2, tolerance)):  # fmt: skip
                gone, came = (*gone, p2), (*came, q2)
                break
    return motion, gone, came


def _fit(old: tuple[Part, ...], new: tuple[Part, ...], tolerance: float) -> Motion | None:
    """The one move, turn and scale that takes ``old`` onto ``new`` (paired in order), within
    ``tolerance`` (ten times, for estimated text extents), or None. A rectangle's corners are
    tried from each corner in turn, so a cabinet turned half round still fits."""
    if not old or len(old) != len(new):
        return None
    best = None
    for shift in range(4):
        src, dst = [], []
        for p, q in zip(old, new, strict=True):
            a, b = _corners(p), _corners(q)
            if len(a) != len(b):
                return None
            if isinstance(q.shape, Rect) and len(b) == 4:
                b = b[shift:] + b[:shift]
            src += a
            dst += b
        found = _similarity(src, dst)
        if found and (best is None or found[1] < best[1]):
            best = found
        if not any(isinstance(q.shape, Rect) for q in new):
            break
    if best is None or best[1] > 10 * tolerance:
        return None
    t = best[0]
    if all(isinstance(q.shape, _LINES) for q in new) and (abs(t.b) > 1e-6 or abs(t.a - 1) > 1e-6):
        return None  # lines that only fit a turn or scale were reshaped, not moved
    a, b = _union(p.bounds for p in old), _union(p.bounds for p in new)
    dx = (b[0] + b[2] - a[0] - a[2]) / 2
    dy = (b[1] + b[3] - a[1] - a[3]) / 2
    turn = -math.degrees(math.atan2(t.b, t.a))  # counter-clockwise on the page, y down
    turn = -((180 - turn) % 360 - 180)  # in (-180, 180]
    k = math.hypot(t.a, t.b)
    m = Motion(round(dx / tolerance) * tolerance, round(dy / tolerance) * tolerance,
               0.0 if abs(turn) < 0.05 else round(turn, 1),
               1.0 if abs(k - 1) < 1e-3 else round(k, 3),
               (a[0] + a[2]) / 2, (a[1] + a[3]) / 2)  # fmt: skip
    return m if m else None


def _similarity(src, dst) -> tuple[Transform, float] | None:
    """The similarity (turn, uniform scale, move) that best takes ``src`` onto ``dst``, by
    least squares, and the largest distance left between a point and its pair."""
    n = len(src)
    if n == 0:
        return None
    sx = sum(x for x, _ in src) / n
    sy = sum(y for _, y in src) / n
    tx = sum(x for x, _ in dst) / n
    ty = sum(y for _, y in dst) / n
    a = b = norm = 0.0
    for (x, y), (u, v) in zip(src, dst, strict=True):
        x, y, u, v = x - sx, y - sy, u - tx, v - ty
        a += x * u + y * v
        b += x * v - y * u
        norm += x * x + y * y
    if norm == 0:
        t = Transform.translate(tx - sx, ty - sy)
    else:
        ca, cb = a / norm, b / norm
        t = Transform(ca, cb, -cb, ca, tx - (ca * sx - cb * sy), ty - (cb * sx + ca * sy))
    err = max(math.dist(t.apply(*p), q) for p, q in zip(src, dst, strict=True))
    return t, err


def _moved_box(b: Box, t: Transform) -> Box:
    return (b[0] + t.e, b[1] + t.f, b[2] + t.e, b[3] + t.f)


def _same_model(old: tuple[Part, ...], new: tuple[Part, ...]) -> bool:
    """Whether the model says the same of both sides: the same owners, each with ``Meta``
    data, and the same data."""
    owners = {(p.owner, p.owner_data) for p in old if p.owner}
    return (bool(owners) and all(data for _, data in owners)
            and owners == {(p.owner, p.owner_data) for p in new if p.owner})  # fmt: skip


def _pair_looks(old: tuple[Part, ...], new: tuple[Part, ...], d_old: Drawing, d_new: Drawing,
                tolerance: float) -> tuple[tuple, tuple, tuple, tuple]:  # fmt: skip
    """``old`` and ``new`` split into what has no counterpart that looks alike (kind, text and
    style) on the other side, and the pairs that do, in order."""
    waiting: dict[tuple, list[Part]] = defaultdict(list)
    for q in new:
        waiting[_look(q, d_new, tolerance)].append(q)
    gone, came, left = [], [], []
    for p in old:
        bucket = waiting.get(_look(p, d_old, tolerance))
        if bucket:
            gone.append(p)
            came.append(bucket.pop(0))
        else:
            left.append(p)
    paired = {id(q) for q in came}
    return tuple(left), tuple(q for q in new if id(q) not in paired), tuple(gone), tuple(came)


def _label(group: list) -> str:
    gone = {p.owner: p.owner_label for s, p in group if s == "old" and p.owner}
    came = {p.owner: p.owner_label for s, p in group if s == "new" and p.owner}
    if len(gone) == len(came) == 1 and gone.keys() != came.keys():
        short = [next(iter(d.values())).split(" · ", 1)[0] for d in (gone, came)]
        return f"{short[0]} replaced by {short[1]}"
    owners = [p.owner_label for _, p in group if p.owner_label]
    if owners:
        return Counter(owners).most_common(1)[0][0]
    texts = [p.shape.text for _, p in group if isinstance(p.shape, Text)]
    was = [p.shape.text for side, p in group if side == "old" and isinstance(p.shape, Text)]
    now = [p.shape.text for side, p in group if side == "new" and isinstance(p.shape, Text)]
    if len(was) == len(now) == 1:
        return f'Text "{was[0]}" to "{now[0]}"'
    if texts:
        return f'Text "{texts[0]}"' if len(texts) == 1 else f'Text "{texts[0]}" and more'
    kinds = Counter(type(p.shape).__name__.lower() for _, p in group)
    what = ", ".join(f"{n} {k}{'' if n == 1 else 's'}" for k, n in kinds.most_common())
    return f"{what} on {group[0][1].layer.split(SEP, 1)[0]}"


def _layer_text(layer: str) -> str:
    return f"layer {layer}" if layer == "0" else layer


# --- drawing the comparison -------------------------------------------------------------------

_STYLES = {
    f"diff-{role}-{kind}": Style(stroke=color, fill=color if kind == "fill" else None,
                                 opacity=alpha if kind == "fill" else None, color=color,
                                 dash=None)
    for role, color, alpha in (("same", SAME, 0.12), ("old", OLD, 0.18), ("new", NEW, 0.18))
    for kind in ("fill", "line")
}  # fmt: skip


def recolor(p: Part, drawing: Drawing, role: str, fill: bool = True) -> list:
    """The part's shape drawn in one color, for ``role`` (``same``, ``old`` or ``new``): its
    outline in the color and its fill a tint of it (or none, without ``fill``), its line width
    and dashes kept. Dimensions
    and earth become plain lines and text."""
    color = {"same": SAME, "old": OLD, "new": NEW}[role]
    it = p.shape
    if isinstance(it, Dim):
        line, ext, ticks, (tx, ty, rot) = dim_geometry(it, drawing.font)
        style = f"diff-{role}-line"
        return [*(Line(*s, style=style) for s in [line, *ext, *ticks]),
                Text(tx, ty, it.text, drawing.font, rotate=rot, style=style)]  # fmt: skip
    if isinstance(it, Earth):
        return [Line(*s, width=drawing.stroke * 0.5, style=f"diff-{role}-line")
                for s in earth_strokes(it)]  # fmt: skip
    if isinstance(it, Ring):
        return [replace(it, stroke=color, bore="#ffffff" if role == "same" else _tint(color),
                        edge=color if it.edge else None, cad_color=True, layer="0",
                        meta=Meta(), title="", style="")]  # fmt: skip
    s = drawing.style(it)
    if isinstance(it, Text):
        return [replace(it, color=None, style=f"diff-{role}-line", layer="0", meta=Meta())]
    if isinstance(it, Line):
        width = s.width if s.width is not None else drawing.stroke
        return [replace(it, stroke=None, width=width, dash=s.dash, style=f"diff-{role}-line",
                        layer="0", meta=Meta())]  # fmt: skip
    filled = fill and getattr(s, "fill", None) and isinstance(it, (Rect, Circle, Polygon))
    kind = "fill" if filled else "line"
    width = s.width if s.width is not None else drawing.stroke
    extra = {"fill": None} if hasattr(it, "fill") else {}
    return [replace(it, stroke=None, width=width, dash=s.dash, style=f"diff-{role}-{kind}",
                    layer="0", meta=Meta(), **extra)]  # fmt: skip


def _tint(color: str, k: float = 0.82) -> str:
    """``color`` mixed toward white by ``k``."""
    c = color.lstrip("#")
    rgb = [int(c[i : i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(v + (255 - v) * k):02x}" for v in rgb)


def _placed_items(ps, drawing: Drawing, role: str, fill: bool = True) -> list:
    """Each part recolored, in a group that places it (consecutive parts placed alike share a
    group)."""
    runs: list[tuple[Transform, list]] = []
    for p in ps:
        if not runs or runs[-1][0] != p.transform:
            runs.append((p.transform, []))
        runs[-1][1].extend(recolor(p, drawing, role, fill))
    out: list = []
    for t, shapes in runs:
        out.extend(shapes if t.is_identity else [Group(tuple(shapes), t)])
    return out


def cloud(box: Box, arc: float) -> Polyline:
    """A revision cloud around ``box``: scallops of about ``arc`` across, bulging outward."""
    x0, y0, x1, y1 = box
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts: list[tuple[float, float]] = []
    for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1], strict=True):
        length = math.hypot(bx - ax, by - ay)
        n = max(1, round(length / arc))
        ux, uy = (bx - ax) / length, (by - ay) / length
        nx, ny = uy, -ux  # outward for a clockwise loop with y down
        for i in range(n):
            sx, sy = ax + ux * length * i / n, ay + uy * length * i / n
            step = length / n
            for k in range(8):
                t = k / 8
                bulge = math.sin(math.pi * t) * step * 0.35
                pts.append((sx + ux * step * t + nx * bulge, sy + uy * step * t + ny * bulge))
    pts.append(pts[0])
    return Polyline(tuple(pts))


def delta(x: float, y: float, size: float, number: int, color: str) -> list:
    """A revision delta: a triangle with ``number`` in it, its base centered under (x, y)."""
    h = size * math.sqrt(3) / 2
    tri = ((x - size / 2, y), (x + size / 2, y), (x, y - h))
    return [Polygon(tri, fill="#ffffff", stroke=color, width=size * 0.06),
            Text(x, y - h * 0.36, str(number), size * 0.42, color=color)]  # fmt: skip


def _render(diff: DrawingDiff, *, clouds: bool, key: bool, unchanged: bool, moves: bool,
            title: str) -> Drawing:  # fmt: skip
    old, new = diff.old, diff.new
    boxes = [b for d in (old, new) for b in (d.bounds(),) if b]
    x0, y0, x1, y1 = _union(boxes) if boxes else (0.0, 0.0, 100.0, 100.0)
    size = max(x1 - x0, y1 - y0) or 100.0
    unit = size / 60  # the delta's size; clouds, gaps and the key scale with it
    font = max(new.font, unit * 0.45)
    title = title or f"Compare: {new.title or old.title or 'drawing'}"
    d = Drawing(title=title, units=new.units, stroke=new.stroke, font=new.font,
                styles=dict(_STYLES))  # fmt: skip
    still = [*diff.same]
    for c in diff.changes:
        # In gray where it is now: what only moved inside a change, and the layout's moves
        # while their layers are hidden. A move in the design is drawn in blue and red.
        if c.status != "moved" or (c.layout and not moves):
            still += c.moved_to
    if unchanged and still:
        by_layer: dict[str, list[Part]] = {}
        for p in still:
            by_layer.setdefault(p.layer, []).append(p)
        d.layers["unchanged"] = Layer(8, label="Unchanged")
        for name, ps in by_layer.items():
            lay = f"unchanged{SEP}{name}" if name != "0" else "unchanged"
            if name != "0":
                label = new.layer(name).label or name.rsplit(SEP, 1)[-1].capitalize()
                d.layers[lay] = Layer(8, label=label)
            d.add(Group(tuple(_placed_items(ps, new, "same")), layer=lay))
    if any(not c.layout for c in diff.changes):
        d.layers["changes"] = Layer(1, label="Changes")
    if any(c.layout for c in diff.changes):
        d.layers["moved"] = Layer(8, label="Moved by the layout", visible=moves)
    pad = unit * 0.6
    for c in diff.changes:
        name = c.layer_name
        d.layers[name] = Layer(_ACI[c.status], label=f"{c.number} · {c.title.lower()} · {c.label}")
        was, now = (c.moved_from, c.moved_to) if c.status == "moved" else (c.old, c.new)
        shift = Transform.translate(*c.offset) if c.offset else IDENTITY
        if was:
            label = "Old (blue)" + (", moved to where it is now" if c.offset else "")
            d.layers[f"{name}{SEP}old"] = Layer(5, label=label)
            tinted = _placed_items(was, old, "old", fill=not now)
            d.add(Group(tuple(tinted), shift, layer=f"{name}{SEP}old",
                        meta=Meta.of(f"change-{c.number}-old", "change",
                                     status=c.status)))  # fmt: skip
        if now:
            d.layers[f"{name}{SEP}new"] = Layer(1, label="New (red)")
            tinted = _placed_items(now, new, "new", fill=not was)
            d.add(Group(tuple(tinted), layer=f"{name}{SEP}new",
                        meta=Meta.of(f"change-{c.number}-new", "change",
                                     status=c.status)))  # fmt: skip
        if clouds:
            color = RELOCATED if c.status == "moved" and not c.layout else _COLORS[c.status]
            marks: list = []
            for a in c.areas:
                box = (a[0] - pad, a[1] - pad, a[2] + pad, a[3] + pad)
                marks.append(replace(cloud(box, unit * 1.2), stroke=color, width=unit * 0.07))
            bx0, by0 = c.areas[0][0] - pad, c.areas[0][1] - pad
            marks += delta(bx0, by0 - unit * 0.15, unit, c.number, color)
            if c.motion and c.motion.distance_mm and not c.offset:
                marks += _arrow(c, unit, font, color, new.units)
            d.layers[f"{name}{SEP}labels"] = Layer(7, label="Markup")
            d.add(Group(tuple(marks), layer=f"{name}{SEP}labels", title=c.describe(new.units),
                        meta=Meta.of(f"change-{c.number}", "change", status=c.status,
                                     label=c.label)))  # fmt: skip
    if key:
        d.layers["notes"] = Layer(7, label="Key")
        d.add(Group(tuple(_key(diff, x1 + unit * 3, y0, font, moves)), layer="notes"))
    return d.fit(unit * 2)


def _arrow(c: Change, unit: float, font: float, color: str, units: str) -> list:
    """An arrow from where a part was to where it is, with how far it went (and turned)."""
    m = c.motion
    x1, y1 = m.x_mm, m.y_mm
    x2, y2 = x1 + m.dx_mm, y1 + m.dy_mm
    line = Line(x1, y1, x2, y2, stroke=color, width=unit * 0.08, dash=True, arrow="end")
    text = m.describe(units).replace("; ", ", ")
    angle = math.degrees(math.atan2(-(y2 - y1), x2 - x1))
    if angle > 90 or angle < -90:
        angle += 180
    nx, ny = -(y2 - y1) / m.distance_mm, (x2 - x1) / m.distance_mm  # beside the arrow
    if ny > 0:
        nx, ny = -nx, -ny
    mx, my = (x1 + x2) / 2 + nx * font, (y1 + y2) / 2 + ny * font
    return [line, Circle(x1, y1, unit * 0.12, fill=color),
            Text(mx, my, text, font, color=color, rotate=angle)]  # fmt: skip


_ACI = {"added": 1, "removed": 5, "changed": 6, "moved": 8}  # red, blue, magenta in CAD


def _key(diff: DrawingDiff, x: float, y: float, font: float, moves: bool) -> list:
    """The colors' meaning and a line for each change."""
    line = font * 1.6
    items: list = [Text(x, y, "Comparison", font * 1.3, color="#0b0b0b", anchor="start")]
    y += line * 1.4
    for color, text in ((OLD, "Old: only in the earlier version"),
                        (NEW, "New: only in the later version"),
                        (SAME, "Unchanged")):  # fmt: skip
        items += [Rect(x, y - font * 0.45, font * 1.8, font * 0.9, fill=color),
                  Text(x + font * 2.4, y, text, font, color="#0b0b0b", anchor="start")]  # fmt: skip
        y += line
    y += line * 0.5
    totals = ", ".join(f"{diff.count(s)} {s}" for s in STATUSES)
    n = len(diff.changes)
    items.append(Text(x, y, f"{n} change{'' if n == 1 else 's'}: {totals}", font, color="#52514e",
                      anchor="start"))  # fmt: skip
    if any(c.layout for c in diff.changes) and not moves:
        y += line
        items.append(Text(x, y, "Moved by the layout: hidden, on their own layer", font,
                          color="#52514e", anchor="start"))  # fmt: skip
    y += line * 1.2
    for c in diff.changes:
        if c.layout and not moves:
            continue
        color = RELOCATED if c.status == "moved" and not c.layout else _COLORS[c.status]
        items += delta(x + font * 0.9, y + font * 0.55, font * 1.7, c.number, color)
        text = f"{c.title}: {c.label}"
        if c.motion and not c.layout:
            text += f", {c.motion.describe(diff.new.units)}"
        items.append(Text(x + font * 2.4, y, text, font, color="#0b0b0b", anchor="start"))
        y += line
    return items


# --- comparing pictures -----------------------------------------------------------------------


def raster_overlay(old, new, *, threshold: int = 200, same: str = SAME, old_color: str = OLD,
                   new_color: str = NEW):  # fmt: skip
    """Two images of a drawing laid over each other as an overlay tool does, pixel by pixel:
    ink in both in ``same`` (light gray), ink only in ``old`` in blue and only in ``new`` in
    red, on white. For drawings this library didn't make, such as a scanned or exported PDF
    page; for its own, ``compare`` says more. Needs ``ictdesigntools[png]`` (Pillow).

    Parameters
    ----------
    old, new
        Pillow images, or paths to image files, of the same size and registration.
    threshold
        Gray level (0 to 255) below which a pixel counts as ink.

    Returns
    -------
    PIL.Image.Image
        The overlay, RGB.

    Raises
    ------
    DiffError
        The images are different sizes.
    """
    from .png import _pillow, _rgba

    _pillow()
    from PIL import Image

    a = old if isinstance(old, Image.Image) else Image.open(old)
    b = new if isinstance(new, Image.Image) else Image.open(new)
    if a.size != b.size:
        raise DiffError(f"The images are {a.size[0]} × {a.size[1]} and {b.size[0]} × "
                        f"{b.size[1]} pixels; render both at the same size.")  # fmt: skip
    ink_a = _ink(a).point(lambda v: 255 if v < threshold else 0)
    ink_b = _ink(b).point(lambda v: 255 if v < threshold else 0)
    out = Image.new("RGB", a.size, (255, 255, 255))
    from PIL import ImageChops

    both = ImageChops.multiply(ink_a, ink_b)
    only_a = ImageChops.subtract(ink_a, ink_b)
    only_b = ImageChops.subtract(ink_b, ink_a)
    for mask, color in ((both, same), (only_a, old_color), (only_b, new_color)):
        out.paste(_rgba(color)[:3], mask=mask)
    return out


def _ink(img):
    """The image as gray levels on white (transparent counts as white)."""
    from PIL import Image

    rgba = img.convert("RGBA")
    page = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    page.alpha_composite(rgba)
    return page.convert("L")
