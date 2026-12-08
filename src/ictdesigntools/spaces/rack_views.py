"""Plan, side, front and rear views of a rack or cabinet, with its clearances.

Each view is a ``Drawing`` in mm at full size, like ``racks.elevation``:

* ``rack_plan``: the top view, front at the bottom of the page: the outline (a cabinet's shell
  or a frame's posts), the mounting rails, the devices' depths as hidden lines, door swings,
  and the clearance zones around it, tinted and dimensioned.
* ``rack_side``: the left or right side: the outline, the rails, each device at its height and
  depth, and the front and rear clearances.
* ``rack_face``: the front or rear elevation inside the rack's outline.
* ``rack_views``: all of them on one sheet in third-angle projection: the plan above the front
  view, the left side to its left, the right side to its right and the rear beyond it.

Sizes come from the ``RackType`` (outer width, height and depth, mounting depth) and each
``DeviceType``'s ``depth_mm``; ``frame(rack_type)`` fills in typical sizes for what a rack type
leaves out, so a 2-post frame with no data sheet still draws.

>>> from ictdesigntools.spaces.racks import Rack, rack_type
>>> f = frame(rack_type("generic-cabinet-42u-600x1070"))
>>> f.width, f.depth, f.front_rail, f.rear_rail
(600.0, 1070.0, 160.0, 910.0)
"""

from dataclasses import dataclass

from ..draw import (
    INK,
    MUTED,
    RACK_UNIT_MM,
    RACK_WIDTH_MM,
    Arc,
    Dim,
    Drawing,
    Group,
    Line,
    Polygon,
    Rect,
    Style,
    Text,
    standard_layers,
    translate,
)
from .clearances import Clearance, zones
from .racks import Device, Rack, RackType, elevation

POST_MM = 45.0  # a frame's upright, in plan
SHELL_MM = 20.0  # a cabinet's side panel and door, in plan
LABEL = 40.0  # view titles and labels, at full size
GAP = 500.0  # between views on a sheet

STYLES = {
    "outline": Style(layer="equipment", fill="#ffffff", stroke=INK, width=2.0),
    "shell": Style(layer="equipment", fill="#d6d5cf", stroke=INK, width=1.2),
    "post": Style(layer="equipment", fill="#898781", stroke=INK, width=1.0),
    "rail": Style(layer="equipment", fill="#c3c2b7", stroke=INK, width=0.8),
    "hidden": Style(layer="equipment", stroke="#52514e", width=1.0, dash=True),
    "device-side": Style(layer="equipment", fill="#e9e8e3", stroke="#52514e", width=0.8),
    "door": Style(layer="equipment", stroke=MUTED, width=1.0, dash=True),
    "clearance": Style(
        layer="spaces/clearances",
        fill="#e34948",
        opacity=0.15,
        stroke="#b42318",
        width=1.2,
        dash=True,
    ),
    "clearance-label": Style(layer="spaces/clearances/labels", color="#b42318"),
    "working-space": Style(
        layer="spaces/clearances",
        fill="#f08c00",
        opacity=0.18,
        stroke="#d9480f",
        width=1.2,
        dash=True,
    ),
    "working-space-label": Style(layer="spaces/clearances/labels", color="#a63a0c"),
    "view-title": Style(layer="notes", color=INK),
    "front-marker": Style(layer="equipment/labels", fill=INK),
    "note": Style(layer="notes", color=MUTED),
}


@dataclass(frozen=True, slots=True)
class Frame:
    """A rack's size in mm, as drawn: outer ``width``, ``depth`` and ``height``; the front and
    rear mounting rails' distance from the front face (the same for a 2-post frame); ``base``,
    the height of the lowest unit's bottom above the floor; and ``doors`` for a cabinet."""

    width: float
    depth: float
    height: float
    front_rail: float
    rear_rail: float
    base: float
    doors: bool
    posts: int  # 2 or 4


def frame(rt: RackType) -> Frame:
    """The size of ``rt`` as drawn, with typical values for what it leaves out: a 2-post frame
    520 mm wide on a 380 mm base with the rails at its middle; a 4-post frame 600 mm wide and
    100 mm deeper than its mounting depth; a cabinet 600 mm wide and 300 mm deeper; the height
    the units plus 100 mm (plinth and top)."""
    units = rt.u_height * RACK_UNIT_MM
    two = rt.form_factor in ("2-post-frame", "wall-frame")
    width = rt.outer_width_mm or (520.0 if two else 600.0)
    mount = rt.mounting_depth_mm
    if two:
        depth = rt.outer_depth_mm or 380.0
        front = rear = depth / 2
    else:
        mount = mount or 0.7 * (rt.outer_depth_mm or 1000.0)
        extra = 300.0 if rt.form_factor.endswith("cabinet") else 100.0
        depth = rt.outer_depth_mm or mount + extra
        front = (depth - mount) / 2
        rear = front + mount
    height = rt.outer_height_mm or units + 100.0
    base = max((height - units) * 0.6, 0.0)
    return Frame(float(width), float(depth), float(height), float(front), float(rear),
                 float(base), rt.form_factor.endswith("cabinet"), 2 if two else 4)  # fmt: skip


def device_depth(dev: Device, f: Frame) -> float:
    """How far a device reaches back from its mounting rail: its ``depth_mm``, else the
    mounting depth for a full-depth device and 300 mm for any other."""
    dt = dev.device_type
    if dt.depth_mm:
        return dt.depth_mm
    span = f.rear_rail - f.front_rail
    return span if dt.is_full_depth and span else min(300.0, f.depth * 0.4)


def _extent(dev: Device, f: Frame) -> tuple[float, float]:
    """The device's front and back, as distances from the rack's front face."""
    d = device_depth(dev, f)
    if dev.face == "rear":
        return max(f.rear_rail - d, 0.0), f.rear_rail
    return f.front_rail, min(f.front_rail + d, f.depth)


def _drawing(title: str, desc: str, items: list, font: float = 30.0) -> Drawing:
    d = Drawing(units="mm", title=title, desc=desc, font=font, stroke=1.0, styles=dict(STYLES),
                layers=standard_layers())  # fmt: skip
    d.add(*items)
    return d.fit(40)


def _zone_style(c: Clearance) -> str:
    return "working-space" if c.width_mm else "clearance"


def _clearance_items(f: Frame, c: Clearance) -> list:
    """Clearance zones in plan around the footprint (front at the bottom), dimensioned."""
    out = []
    style = _zone_style(c)
    for z in zones(f.width, f.depth, c):
        # zone y counts back from the front face; in plan the front is at y = depth
        y = f.depth - z.y - z.h
        out.append(Rect(z.x, y, z.w, z.h, style=style, title=f"{z.side} clearance"))
        if z.side in ("front", "rear"):
            near = f.depth if z.side == "front" else 0.0
            far = y + z.h if z.side == "front" else y
            out.append(Dim(z.x + z.w + 60, near, z.x + z.w + 60, far, f"{z.h:g}", 0,
                           vertical=True, layer="spaces/clearances/dimensions"))  # fmt: skip
            out.append(Text(z.x + z.w / 2, y + z.h / 2, f"{z.side.upper()} CLEARANCE", LABEL * 0.6,
                            style=f"{style}-label"))  # fmt: skip
        else:
            out.append(
                Dim(
                    z.x,
                    f.depth + 60,
                    z.x + z.w,
                    f.depth + 60,
                    f"{z.w:g}",
                    0,
                    layer="spaces/clearances/dimensions",
                )
            )
    return out


def _doors(f: Frame) -> list:
    """Door swings in plan, front and rear: one leaf hinged on the right up to 600 mm wide,
    else two leaves hinged on the outside edges."""
    if f.width <= 600:
        leaves = [(f.width, f.width, (180.0, 270.0), (90.0, 180.0))]
    else:
        r = f.width / 2
        leaves = [(0.0, r, (270.0, 360.0), (0.0, 90.0)),
                  (f.width, r, (180.0, 270.0), (90.0, 180.0))]  # fmt: skip
    out = []
    for hinge, r, front, rear in leaves:
        out += [Arc(hinge, f.depth, r, *front, style="door"),
                Line(hinge, f.depth, hinge, f.depth + r, style="door"),
                Arc(hinge, 0.0, r, *rear, style="door"),
                Line(hinge, 0.0, hinge, -r, style="door")]  # fmt: skip
    return out


def _plan_items(rack: Rack, c: Clearance | None) -> list:
    f = frame(rack.rack_type)
    out = []
    if c:
        out += _clearance_items(f, c)
    if f.doors:
        out += _doors(f)
    out.append(Rect(0, 0, f.width, f.depth, style="outline"))
    inner = (f.width - RACK_WIDTH_MM) / 2
    if f.doors:
        out += [Rect(0, 0, SHELL_MM, f.depth, style="shell"),
                Rect(f.width - SHELL_MM, 0, SHELL_MM, f.depth, style="shell"),
                Rect(SHELL_MM, f.depth - SHELL_MM, f.width - 2 * SHELL_MM, SHELL_MM,
                     style="shell", title="front door"),
                Rect(SHELL_MM, 0, f.width - 2 * SHELL_MM, SHELL_MM, style="shell",
                     title="rear door")]  # fmt: skip
    rails = {f.front_rail, f.rear_rail}
    for r in sorted(rails):
        y = f.depth - r
        for x in (inner, f.width - inner - 20):
            out.append(Rect(x, y - 10, 20, 20, style="rail"))
        if not f.doors:
            for x in (inner - POST_MM, f.width - inner):
                out.append(Rect(max(x, 0), y - POST_MM / 2, POST_MM, POST_MM, style="post"))
    # devices: the deepest outline on each face, as hidden lines
    for dev in rack.devices:
        if dev.position is None:
            continue
        a, b = _extent(dev, f)
        out.append(Rect(inner + 20, f.depth - b, RACK_WIDTH_MM - 40, b - a, style="hidden",
                        title=dev.label))  # fmt: skip
    # front marker and dimensions
    out.append(Polygon(((f.width / 2 - 40, f.depth + 30), (f.width / 2 + 40, f.depth + 30),
                        (f.width / 2, f.depth + 80)), style="front-marker"))  # fmt: skip
    out.append(Text(f.width / 2, f.depth + 120, "FRONT", LABEL * 0.7, style="view-title"))
    out.append(Dim(0, 0, f.width, 0, f"{f.width:g}", 90, layer="equipment/dimensions"))
    out.append(
        Dim(
            0,
            0,
            0,
            f.depth,
            f"{f.depth:g}",
            -90 - (c.left_mm if c else 0),
            vertical=True,
            layer="equipment/dimensions",
        )
    )
    return out


def rack_plan(rack: Rack, clearance: Clearance | None = None) -> Drawing:
    """The top view, front at the bottom, with ``clearance`` zones around it."""
    return _drawing(f"Plan of {rack.label}", f"Top view of {rack.rack_type.model}.",
                    _plan_items(rack, clearance))  # fmt: skip


def _side_items(rack: Rack, side: str, c: Clearance | None) -> list:
    """Seen from the rack's ``side``: from the left the front is on the right, from the right
    it is on the left. x 0 is the left edge of the view's outline, y 0 the top, floor at y =
    height."""
    if side not in ("left", "right"):
        raise ValueError(f"Side must be left or right, not “{side}”.")
    rt = rack.rack_type
    f = frame(rt)

    def x(dist_from_front: float) -> float:
        return f.depth - dist_from_front if side == "left" else dist_from_front

    out = []
    if c:
        style = _zone_style(c)
        h = c.height_mm or f.height
        for name, size, at in (("front", c.front_mm, 0.0), ("rear", c.rear_mm, f.depth)):
            if not size:
                continue
            outward = -size if name == "front" else size
            x0, x1 = sorted((x(at), x(at + outward)))
            out.append(Rect(x0, f.height - h, x1 - x0, h, style=style, title=f"{name} clearance"))
            out.append(
                Dim(
                    x0,
                    f.height,
                    x1,
                    f.height,
                    f"{size:g}",
                    -60,
                    layer="spaces/clearances/dimensions",
                )
            )
    out.append(Rect(0, 0, f.depth, f.height, style="outline"))
    if f.doors:
        out += [Rect(min(x(0), x(SHELL_MM)), 0, SHELL_MM, f.height, style="shell"),
                Rect(min(x(f.depth), x(f.depth - SHELL_MM)), 0, SHELL_MM, f.height,
                     style="shell")]  # fmt: skip
    top_of_units = f.height - f.base - rt.u_height * RACK_UNIT_MM
    for r in sorted({f.front_rail, f.rear_rail}):
        out.append(Rect(x(r) - 10, top_of_units, 20, rt.u_height * RACK_UNIT_MM, style="rail"))
    for dev in rack.devices:
        dt = dev.device_type
        if dev.position is None or not dt.u_height:
            continue
        a, b = _extent(dev, f)
        k = (
            (dev.position - rt.starting_unit)
            if rt.desc_units
            else (rt.top_unit + 1 - (dev.position + dt.u_height))
        )
        y = top_of_units + k * RACK_UNIT_MM
        x0, x1 = sorted((x(a), x(b)))
        out.append(Rect(x0, y + 1, x1 - x0, dt.u_height * RACK_UNIT_MM - 2, style="device-side",
                        title=dev.label))  # fmt: skip
    front_x = x(0)
    out.append(Text(front_x, -60, "FRONT", LABEL * 0.6, style="view-title"))
    out.append(Text(x(f.depth), -60, "REAR", LABEL * 0.6, style="view-title"))
    out.append(Line(-200, f.height, f.depth + 200, f.height, style="hidden"))  # floor
    out.append(
        Dim(
            f.depth,
            0,
            f.depth,
            f.height,
            f"{f.height:g}",
            90,
            vertical=True,
            layer="equipment/dimensions",
        )
    )
    return out


def rack_side(rack: Rack, side: str = "left", clearance: Clearance | None = None) -> Drawing:
    """The ``left`` or ``right`` side view, with the front and rear ``clearance``."""
    return _drawing(f"{side.capitalize()} side of {rack.label}",
                    f"{side.capitalize()} side view of {rack.rack_type.model}.",
                    _side_items(rack, side, clearance))  # fmt: skip


def _face_items(rack: Rack, face: str, ports: bool = False) -> tuple[list, dict]:
    rt = rack.rack_type
    f = frame(rt)
    el = elevation(rack, faces=(face,), ports=ports)
    out = [Rect(0, 0, f.width, f.height, style="outline")]
    if f.doors:
        out.append(Rect(0, 0, SHELL_MM * 2, f.height, style="shell"))
        out.append(Rect(f.width - SHELL_MM * 2, 0, SHELL_MM * 2, f.height, style="shell"))
    if f.posts == 2 or not f.doors:
        inner = (f.width - RACK_WIDTH_MM) / 2
        out.append(Rect(inner - POST_MM, 0, POST_MM, f.height, style="post"))
        out.append(Rect(f.width - inner, 0, POST_MM, f.height, style="post"))
    if f.posts == 2:
        out.append(Rect(0, f.height - 40, f.width, 40, style="post", title="base"))
    top_of_units = f.height - f.base - rt.u_height * RACK_UNIT_MM
    kept = tuple(it for it in el.items if getattr(it, "style", "") != "face-title")
    out.append(Group(kept, translate((f.width - RACK_WIDTH_MM) / 2, top_of_units)))
    out.append(Line(-200, f.height, f.width + 200, f.height, style="hidden"))  # floor
    out.append(Dim(0, 0, f.width, 0, f"{f.width:g}", 90, layer="equipment/dimensions"))
    return out, el.styles


def rack_face(rack: Rack, face: str = "front", ports: bool = False) -> Drawing:
    """The ``front`` or ``rear`` elevation drawn inside the rack's outline."""
    items, styles = _face_items(rack, face, ports)
    d = _drawing(f"{face.capitalize()} of {rack.label}",
                 f"{face.capitalize()} elevation of {rack.rack_type.model}.", items)  # fmt: skip
    d.styles = {**styles, **d.styles}
    return d


def rack_views(rack: Rack, clearance: Clearance | None = None, ports: bool = False) -> Drawing:
    """Plan, front, left, right and rear views on one sheet in third-angle projection, the
    clearance zones on the plan and side views."""
    f = frame(rack.rack_type)
    c = clearance
    front_margin = (c.front_mm if c else 0) + 200
    rear_margin = (c.rear_mm if c else 0) + 200
    side_left = rear_margin + f.depth + front_margin  # left view, front on its right
    x_front = side_left + GAP
    x_right = x_front + f.width + GAP + front_margin
    x_rear = x_right + f.depth + rear_margin + GAP
    face_items, face_styles = _face_items(rack, "front", ports)
    rear_items, _ = _face_items(rack, "rear", ports)
    plan_y = -(GAP + f.depth + (c.front_mm if c else 0) + 200)
    views = [
        ("PLAN", x_front, plan_y, _plan_items(rack, c), f.width),
        ("LEFT SIDE", rear_margin, 0.0, _side_items(rack, "left", c), f.depth),
        ("FRONT", x_front, 0.0, face_items, f.width),
        ("RIGHT SIDE", x_right, 0.0, _side_items(rack, "right", c), f.depth),
        ("REAR", x_rear, 0.0, rear_items, f.width),
    ]
    items = []
    for name, x0, y0, its, w in views:
        items.append(Group(tuple(its), translate(x0, y0), title=name))
        items.append(Text(x0 + w / 2, y0 + (f.height if y0 == 0 else
                                                  f.depth + (c.front_mm if c else 0)) + 260,
                          name, LABEL, style="view-title"))  # fmt: skip
    note = c.name or "Clearance" if c else ""
    if c:
        items.append(Text(0, plan_y, f"Clearance: {note}", LABEL * 0.7, anchor="start",
                          style="note"))  # fmt: skip
        if c.source:
            items.append(Text(0, plan_y + 60, f"Source: {c.source[:110]}", LABEL * 0.5,
                              anchor="start", style="note"))  # fmt: skip
    d = _drawing(f"Views of {rack.label}", f"Plan, side, front and rear views of "
                 f"{rack.rack_type.model}.", items)  # fmt: skip
    d.styles = {**face_styles, **d.styles}
    return d


__all__ = ["Frame", "device_depth", "frame", "rack_face", "rack_plan", "rack_side",
           "rack_views"]  # fmt: skip
