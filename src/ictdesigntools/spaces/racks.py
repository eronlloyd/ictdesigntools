"""Racks and cabinets: what is mounted where, whether it fits, and the elevation drawing.

The model follows NetBox DCIM, so a design moves into NetBox and back without translation:
``RackType`` is a NetBox rack type, ``DeviceType`` a device type, ``Role`` a device role, and
``Device`` a device placed at a ``position`` (its lowest unit, counted on the rails from the
rack's ``starting_unit``) on a ``face``. Units are whole or half (``u_height`` 0.5, 1, 1.5 …).

``check`` finds what does not fit: positions off the rails, overlaps on a face (a full-depth
device takes both faces), weight over the rack's rating, power over a budget, and airflow that
runs against the rest of the rack. ``elevation`` draws the front and rear with the library's
drawing engine (``ictdesigntools.draw``), so it can be written out as SVG, PDF or DXF.

Generic racks and equipment come from ``data/racks.toml`` (``rack_types()``, ``device_types()``,
``roles()``); custom ones are made directly.

>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), [
...     Device(device_type("patch-panel-24-1u"), 42, name="PP-A"),
...     Device(device_type("server-2u"), 20),
... ])
>>> report = check(rack)
>>> report.passes, report.u_used
(True, 3.0)
"""

from dataclasses import dataclass, field, replace
from functools import cache
from typing import Any, Literal, get_args

from ..data import LENGTH_MM, rows, value
from ..draw import (
    INK,
    MUTED,
    RACK_UNIT_MM,
    RACK_WIDTH_MM,
    Drawing,
    Line,
    Meta,
    Rect,
    Style,
    Text,
    Use,
    fit_size,
    standard_layers,
    translate,
    truncate,
)
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict

# The closed sets of values a field takes, as types (for type checkers, editors, agents and the
# JSON Schemas) and as tuples of their values (for checks at run time).
FormFactor = Literal["2-post-frame", "4-post-frame", "4-post-cabinet", "wall-frame",
                     "wall-cabinet"]  # fmt: skip
RailWidthIn = Literal[10, 19, 21, 23]
Face = Literal["front", "rear"]
Airflow = Literal[
    "front-to-rear", "rear-to-front", "left-to-right", "right-to-left", "side-to-rear",
    "rear-to-side", "bottom-to-top", "top-to-bottom", "passive", "mixed",
]  # fmt: skip
RackProblemKind = Literal["range", "overlap", "depth", "weight", "power", "airflow"]
FORM_FACTORS: tuple[FormFactor, ...] = get_args(FormFactor)
WIDTHS_IN: tuple[RailWidthIn, ...] = get_args(RailWidthIn)
FACES: tuple[Face, ...] = get_args(Face)
AIRFLOWS: tuple[Airflow, ...] = get_args(Airflow)
WEIGHT_KG = {"kg": 1.0, "lb": 0.45359237}
_OPPOSITE: dict[Airflow | None, Airflow] = {"front-to-rear": "rear-to-front",
                                            "rear-to-front": "front-to-rear"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Role:
    """A device role, as NetBox names one: its slug, name and color."""

    slug: str
    name: str
    color: str = "#898781"


@dataclass(frozen=True, slots=True)
class RackType:
    """A rack or cabinet model with NetBox DCIM field names: height in units, form factor,
    rail width, unit numbering, outer size, mounting depth and weights."""

    model: str
    u_height: int
    form_factor: FormFactor = "4-post-cabinet"
    width: RailWidthIn = 19  # inches, rail-to-rail standard
    starting_unit: int = 1
    desc_units: bool = False  # units numbered from the top down
    outer_width_mm: float | None = None
    outer_height_mm: float | None = None
    outer_depth_mm: float | None = None
    mounting_depth_mm: float | None = None
    weight_kg: float | None = None  # the rack itself
    max_weight_kg: float | None = None  # what it may carry
    slug: str = ""
    source: str = ""

    def __post_init__(self):
        if self.u_height < 1:
            raise ValueError(f"{self.model}: a rack is at least 1U high.")
        if self.form_factor not in FORM_FACTORS:
            raise ValueError(f"{self.model}: unknown form factor “{self.form_factor}”.")
        if self.width not in WIDTHS_IN:
            raise ValueError(f"{self.model}: rail width must be one of {WIDTHS_IN} in.")

    @property
    def top_unit(self) -> int:
        return self.starting_unit + self.u_height - 1

    def to_dict(self) -> dict:
        """The rack type as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesigntools.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> RackType:
        """The rack type from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class PortTemplate:
    """A NetBox front or rear port template: ``count`` ports of a NetBox port ``type`` (such as
    ``8p8c``, ``lc``, ``sn``, ``mpo`` or ``f``), named by ``name`` with ``{n}`` for the number,
    each with ``positions`` fibers or circuits behind it (12 for an MPO-12 rear port). A port
    is one connector, as in NetBox: a duplex LC pair is two ports. ``connector`` names the
    footprint in ``data/connectors.toml`` for a type NetBox has no slug for, such as MMC
    (``type="other", connector="mmc"``)."""

    type: str
    count: int = 1
    name: str = "{n}"
    positions: int = 1
    connector: str = ""

    def __post_init__(self):
        if self.count < 1 or self.positions < 1:
            raise ValueError(
                f"A {self.type} port template needs a count and positions of 1 or more."
            )

    def names(self) -> list[str]:
        """The ports' names, from ``name`` with ``{n}`` counted from 1."""
        return [self.name.format(n=n) for n in range(1, self.count + 1)]

    def to_netbox(self, device_type: str) -> list[dict]:
        """The request bodies for NetBox's front or rear port templates
        (``dcim/front-port-templates``, ``dcim/rear-port-templates``), one per port, for the
        device type with slug ``device_type``. A front port's ``rear_ports`` mappings come
        from ``DeviceType.to_netbox``, which knows the rear ports.

        >>> PortTemplate("mpo", 2, "MPO {n}", positions=12).to_netbox("panel")[1]
        {'device_type': 'panel', 'name': 'MPO 2', 'type': 'mpo', 'positions': 12}
        """
        out = []
        for name in self.names():
            row = {"device_type": device_type, "name": name, "type": self.type,
                   "positions": self.positions}  # fmt: skip
            if self.connector:
                row["description"] = f"connector: {self.connector}"
            out.append(row)
        return out

    def to_dict(self) -> dict:
        """The port template as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesigntools.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> PortTemplate:
        """The port template from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class InterfaceTemplate:
    """A NetBox interface template: ``count`` network interfaces of a NetBox interface
    ``type`` (such as ``400gbase-x-osfp``, ``800gbase-x-osfp`` or ``1000base-t``), named by
    ``name`` with ``{n}`` for the number. ``cage`` gathers them into transceiver cages,
    ``per_cage`` to each (two for a twin-port OSFP), each a NetBox module bay named by
    ``cage`` with ``{n}``; none for a fixed port such as RJ45. ``mgmt_only`` marks a
    management port, a BMC's or a switch's own."""

    type: str
    count: int = 1
    name: str = "{n}"
    cage: str = ""
    per_cage: int = 1
    mgmt_only: bool = False

    def __post_init__(self):
        if self.count < 1 or self.per_cage < 1 or self.count % self.per_cage:
            raise ValueError(f"A {self.type} interface template needs a count of 1 or more "
                             "that fills its cages.")  # fmt: skip

    def names(self) -> list[str]:
        return [self.name.format(n=n) for n in range(1, self.count + 1)]

    def cages(self) -> list[str]:
        """The module bays, one per cage, in order (none for fixed ports)."""
        if not self.cage:
            return []
        return [self.cage.format(n=n) for n in range(1, self.count // self.per_cage + 1)]

    def cage_of(self, name: str) -> str:
        """The module bay the interface ``name`` sits in ("" for a fixed port)."""
        if not self.cage:
            return ""
        return self.cage.format(n=self.names().index(name) // self.per_cage + 1)


@dataclass(frozen=True, slots=True)
class PortMapping:
    """One front port position passing through to one rear port position (NetBox 4.5's port
    mapping; before it, a front port's ``rear_port`` and ``rear_port_position``)."""

    front_port: str
    front_position: int
    rear_port: str
    rear_position: int


def port_map(front: tuple[PortTemplate, ...], rear: tuple[PortTemplate, ...]) -> list[PortMapping]:
    """Front port positions mapped onto rear port positions in order, as NetBox assigns them
    when ports are made from a pattern: 48 LC front ports fill four MPO-12 rear ports, front
    port 13 landing on MPO 2 position 1. Raises ValueError when the positions differ."""
    fronts = [(n, k) for t in front for n in t.names() for k in range(1, t.positions + 1)]
    rears = [(n, k) for t in rear for n in t.names() for k in range(1, t.positions + 1)]
    if len(fronts) != len(rears):
        raise ValueError(f"{len(fronts)} front port positions do not match {len(rears)} rear ones.")
    return [PortMapping(f, fk, r, rk) for (f, fk), (r, rk) in zip(fronts, rears, strict=True)]


@dataclass(frozen=True, slots=True)
class DeviceType:
    """A rack-mounted device model with NetBox DCIM field names: height in units, depth,
    airflow, weight, power draw, role and port templates."""

    model: str
    u_height: float = 1.0
    is_full_depth: bool = True
    airflow: Airflow | None = None
    depth_mm: float | None = None  # body depth behind the mounting rail; None: a typical one
    weight_kg: float | None = None
    maximum_draw: float | None = None  # watts
    allocated_draw: float | None = None  # watts
    exclude_from_utilization: bool = False
    role: Role | None = None
    manufacturer: str = "Generic"
    part_number: str = ""
    slug: str = ""
    source: str = ""
    front_ports: tuple[PortTemplate, ...] = ()
    rear_ports: tuple[PortTemplate, ...] = ()
    interfaces: tuple[InterfaceTemplate, ...] = ()

    def __post_init__(self):
        if self.u_height < 0 or (self.u_height * 2) % 1:
            raise ValueError(f"{self.model}: height must be a whole or half number of units.")
        if self.airflow is not None and self.airflow not in AIRFLOWS:
            raise ValueError(f"{self.model}: unknown airflow “{self.airflow}”.")
        if self.front_ports and self.rear_ports:
            try:
                port_map(self.front_ports, self.rear_ports)
            except ValueError as exc:
                raise ValueError(f"{self.model}: {exc}") from None

    @property
    def port_mappings(self) -> list[PortMapping]:
        """How the front ports pass through to the rear ports (none without both)."""
        if not (self.front_ports and self.rear_ports):
            return []
        return port_map(self.front_ports, self.rear_ports)

    def to_netbox(self) -> dict[str, Any]:
        """The device type as request bodies for NetBox's REST API, in the order they are
        created: ``manufacturers``, ``device_types``, ``rear_port_templates`` and
        ``front_port_templates``, and for a device with network interfaces
        ``interface_templates`` and ``module_bay_templates`` (one per transceiver cage).
        Each front port template carries its ``rear_ports``
        mappings (NetBox 4.5's ``position``, ``rear_port`` and ``rear_port_position``).

        Objects refer to each other by slug or name, as a bulk import does: the manufacturer
        and device type by slug, a mapping's ``rear_port`` by the rear port's name, which a
        loader swaps for its id once the rear ports exist. Weights are in kg; the power draw
        is not sent, as NetBox keeps it on power port templates.

        >>> data = device_type("fiber-enclosure-1u").to_netbox()
        >>> data["device_types"][0]["slug"], len(data["front_port_templates"])
        ('fiber-enclosure-1u', 48)
        >>> data["front_port_templates"][12]["rear_ports"]
        [{'position': 1, 'rear_port': 'MPO 2', 'rear_port_position': 1}]
        """
        from .netbox import slugify

        slug = self.slug or slugify(self.model)
        maker = {"name": self.manufacturer, "slug": slugify(self.manufacturer)}
        dt: dict[str, Any] = {
            "manufacturer": maker["slug"], "model": self.model, "slug": slug,
            "u_height": self.u_height, "is_full_depth": self.is_full_depth,
            "exclude_from_utilization": self.exclude_from_utilization,
        }  # fmt: skip
        if self.part_number:
            dt["part_number"] = self.part_number
        if self.airflow:
            dt["airflow"] = self.airflow
        if self.weight_kg is not None:
            dt.update(weight=self.weight_kg, weight_unit="kg")
        rears = [r for t in self.rear_ports for r in t.to_netbox(slug)]
        fronts = [r for t in self.front_ports for r in t.to_netbox(slug)]
        mapped: dict[str, list[dict]] = {}
        for m in self.port_mappings:
            mapped.setdefault(m.front_port, []).append(
                {"position": m.front_position, "rear_port": m.rear_port,
                 "rear_port_position": m.rear_position})  # fmt: skip
        for f in fronts:
            if f["name"] in mapped:
                f["rear_ports"] = mapped[f["name"]]
        out = {"manufacturers": [maker], "device_types": [dt], "rear_port_templates": rears,
               "front_port_templates": fronts}  # fmt: skip
        if self.interfaces:
            out["interface_templates"] = [
                {"device_type": slug, "name": n, "type": t.type, "mgmt_only": t.mgmt_only}
                for t in self.interfaces for n in t.names()]  # fmt: skip
            out["module_bay_templates"] = [{"device_type": slug, "name": c}
                                           for t in self.interfaces for c in t.cages()]  # fmt: skip
        return out

    @property
    def draw_w(self) -> float:
        """Planned power: the allocated draw, else the maximum, else none."""
        return self.allocated_draw or self.maximum_draw or 0.0

    def to_dict(self) -> dict:
        """The device type as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesigntools.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> DeviceType:
        """The device type from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class Device:
    """A device in a rack. ``position`` None leaves it unracked (a 0U PDU, a device on a shelf):
    it still counts towards weight and power."""

    device_type: DeviceType
    position: float | None
    face: Face = "front"
    name: str = ""

    def __post_init__(self):
        if self.face not in FACES:
            raise ValueError(f"Face must be front or rear, not “{self.face}”.")
        if self.position is not None and (self.position * 2) % 1:
            raise ValueError(f"{self.label}: position must be a whole or half unit.")

    @property
    def label(self) -> str:
        return self.name or self.device_type.model

    @property
    def top(self) -> float:
        """The top of the device, in units (position 10 and 2U high: 12)."""
        return (self.position or 0) + self.device_type.u_height

    @property
    def faces(self) -> tuple[Face, ...]:
        return FACES if self.device_type.is_full_depth else (self.face,)

    @property
    def rack_airflow(self) -> Airflow | None:
        """The device's airflow as seen from the rack's front."""
        flow = self.device_type.airflow
        return _OPPOSITE.get(flow, flow) if self.face == "rear" else flow


@dataclass
class Rack:
    """A rack of a ``RackType`` with its devices, a name and an optional power budget."""

    rack_type: RackType
    devices: list[Device] = field(default_factory=list)
    name: str = ""
    power_budget_w: float | None = None  # what the circuits feeding the rack may supply

    @property
    def label(self) -> str:
        return self.name or self.rack_type.model

    def to_dict(self) -> dict:
        """The rack and its devices as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesigntools.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Rack:
        """The rack and its devices from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


# --- checks ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Problem:
    """Something wrong in a rack: its ``kind``, a ``message`` and the devices concerned."""

    kind: RackProblemKind
    message: str
    devices: tuple[int, ...] = ()  # indexes into rack.devices


@dataclass(frozen=True, slots=True)
class RackReport:
    """What ``check`` finds in a rack: space used and free, weight and power, and problems."""

    u_total: int
    u_used: float  # units taken on either face, by devices that count towards utilization
    largest_free: dict[str, float]  # longest run of free units on each face
    weight_kg: float  # equipment
    max_weight_kg: float | None
    allocated_w: float
    maximum_w: float
    power_budget_w: float | None
    problems: tuple[Problem, ...]

    @property
    def passes(self) -> bool:
        return not any(p.kind != "airflow" for p in self.problems)

    @property
    def utilization_pct(self) -> float:
        return 100 * self.u_used / self.u_total


def _slots(device: Device, start: int) -> range:
    """The half-unit slots a racked device covers, counted from the rack's first unit."""
    lo = round((device.position - start) * 2)
    return range(lo, lo + round(device.device_type.u_height * 2))


def check(rack: Rack) -> RackReport:
    """Space, weight, power and airflow of a rack and its devices."""
    rt = rack.rack_type
    n_slots = rt.u_height * 2
    owner: dict[str, list[int | None]] = {face: [None] * n_slots for face in FACES}
    used = [False] * n_slots
    problems: list[Problem] = []
    flows: dict[str, list[int]] = {}

    for i, d in enumerate(rack.devices):
        dt = d.device_type
        if d.position is None or dt.u_height == 0:
            continue
        if d.position < rt.starting_unit or d.top > rt.top_unit + 1:
            where = f"U{rt.starting_unit}–U{rt.top_unit}"
            problems.append(Problem("range", f"{d.label} at U{d.position:g} does not fit on the "
                                    f"rails ({where}).", (i,)))  # fmt: skip
            continue
        for s in _slots(d, rt.starting_unit):
            for face in d.faces:
                j = owner[face][s]
                if j is None:
                    owner[face][s] = i
                elif not any(p.kind in ("overlap", "depth") and p.devices == (j, i)
                             for p in problems):  # fmt: skip
                    other = rack.devices[j]
                    kind = "overlap" if d.face == other.face else "depth"
                    why = (f"{d.label} overlaps {other.label} on the {face}." if kind == "overlap"
                           else f"{d.label} and {other.label} both need the {face} at "
                           f"U{rt.starting_unit + s / 2:g}; a full-depth device takes both "
                           "faces.")  # fmt: skip
                    problems.append(Problem(kind, why, (j, i)))
            if not dt.exclude_from_utilization:
                used[s] = True
        if d.rack_airflow in _OPPOSITE:
            flows.setdefault(d.rack_airflow, []).append(i)

    if len(flows) > 1:
        minority = min(flows, key=lambda f: len(flows[f]))
        majority = next(f for f in flows if f != minority)
        names = ", ".join(rack.devices[i].label for i in flows[minority])
        problems.append(Problem("airflow", f"{names}: airflow runs {minority}, against the rest "
                                f"of the rack ({majority}); check its face or fan option.",
                                tuple(flows[minority])))  # fmt: skip

    weight = sum(d.device_type.weight_kg or 0.0 for d in rack.devices)
    if rt.max_weight_kg is not None and weight > rt.max_weight_kg:
        problems.append(Problem("weight", f"Equipment weighs {weight:.0f} kg, over the rack's "
                                f"rating of {rt.max_weight_kg:g} kg."))  # fmt: skip
    allocated = sum(d.device_type.draw_w for d in rack.devices)
    maximum = sum(d.device_type.maximum_draw or d.device_type.draw_w for d in rack.devices)
    if rack.power_budget_w is not None and allocated > rack.power_budget_w:
        problems.append(Problem("power", f"Planned draw {allocated:.0f} W is over the power "
                                f"budget of {rack.power_budget_w:g} W."))  # fmt: skip

    def longest_free(face: str) -> float:
        best = run = 0
        for slot in owner[face]:
            run = run + 1 if slot is None else 0
            best = max(best, run)
        return best / 2

    return RackReport(
        u_total=rt.u_height,
        u_used=sum(used) / 2,
        largest_free={face: longest_free(face) for face in FACES},
        weight_kg=weight,
        max_weight_kg=rt.max_weight_kg,
        allocated_w=allocated,
        maximum_w=maximum,
        power_budget_w=rack.power_budget_w,
        problems=tuple(problems),
    )


# --- catalog ---------------------------------------------------------------------------------


@cache
def roles() -> dict[str, Role]:
    return {r["slug"]: Role(r["slug"], r["name"], r["color"]) for r in rows("racks", "role")}


def _length(row, key):
    return value(row, key, LENGTH_MM)


@cache
def rack_types() -> dict[str, RackType]:
    out = {}
    for r in rows("racks", "rack_type"):
        out[r["slug"]] = RackType(
            model=r["model"], u_height=r["u_height"], form_factor=r["form_factor"],
            width=r.get("width", 19), starting_unit=r.get("starting_unit", 1),
            desc_units=r.get("desc_units", False),
            outer_width_mm=_length(r, "outer_width"), outer_height_mm=_length(r, "outer_height"),
            outer_depth_mm=_length(r, "outer_depth"),
            mounting_depth_mm=_length(r, "mounting_depth"),
            weight_kg=value(r, "weight", WEIGHT_KG),
            max_weight_kg=value(r, "max_weight", WEIGHT_KG),
            slug=r["slug"], source=r["source"],
        )  # fmt: skip
    return out


@cache
def device_types() -> dict[str, DeviceType]:
    known = roles()
    out = {}
    for r in rows("racks", "device_type"):
        out[r["slug"]] = DeviceType(
            model=r["model"], u_height=r["u_height"], is_full_depth=r.get("is_full_depth", True),
            airflow=r.get("airflow"), depth_mm=_length(r, "depth"),
            weight_kg=value(r, "weight", WEIGHT_KG),
            maximum_draw=r.get("maximum_draw"), allocated_draw=r.get("allocated_draw"),
            exclude_from_utilization=r.get("exclude_from_utilization", False),
            role=known[r["role"]] if r.get("role") else None,
            manufacturer=r.get("manufacturer", "Generic"), part_number=r.get("part_number", ""),
            slug=r["slug"], source=r["source"],
            front_ports=tuple(PortTemplate(**p) for p in r.get("front_ports", ())),
            rear_ports=tuple(PortTemplate(**p) for p in r.get("rear_ports", ())),
            interfaces=tuple(InterfaceTemplate(**p) for p in r.get("interfaces", ())),
        )  # fmt: skip
    return out


def rack_type(slug: str) -> RackType:
    """The rack type ``slug`` from ``data/racks.toml``."""
    try:
        return rack_types()[slug]
    except KeyError:
        raise ValueError(f"Unknown rack type “{slug}”.") from None


def device_type(slug: str) -> DeviceType:
    """The device type ``slug`` from ``data/racks.toml``."""
    try:
        return device_types()[slug]
    except KeyError:
        raise ValueError(f"Unknown device type “{slug}”.") from None


# --- elevation ---------------------------------------------------------------------------------

RAIL_MM = 15.875  # 5/8 in rail flange each side of the 450 mm opening, EIA/ECA-310
GAP_MM = 120.0  # between the front and rear views
LABEL_MM = 12.0  # largest device label
UNIT_LABEL_MM = 9.0
PORT_LABEL_MM = 44.0  # kept for the label, left of a device's ports


def _on(color: str) -> str:
    """Ink or white, whichever reads on ``color``."""
    c = color.lstrip("#")
    c = "".join(ch * 2 for ch in c) if len(c) == 3 else c
    r, g, b = (int(c[i : i + 2], 16) / 255 for i in (0, 2, 4))
    lum = sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
              for w, v in zip((0.2126, 0.7152, 0.0722), (r, g, b), strict=True))  # fmt: skip
    return INK if lum > 0.4 else "#ffffff"


def _key(text: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in text.lower()).strip("-") or "x"


def _port_shapes(i: int, dev: Device, face: str, x0: float, y: float, side: str) -> list:
    """The ports of a device on one face, as placements of each connector's component with a
    ``Meta`` per port. ``side`` is which templates show: the device's ``front`` or ``rear``.
    Templates whose type has no footprint are left out; several templates share the row."""
    from ..cabling.connectors import adapters, connector_component, connector_for, panel_layout

    dt = dev.device_type
    found = [(t, connector_for(t.type, t.connector))
             for t in (dt.front_ports if side == "front" else dt.rear_ports)]  # fmt: skip
    templates = [(t, c) for t, c in found if c is not None]
    out = []
    share = (RACK_WIDTH_MM - 2 * RAIL_MM - PORT_LABEL_MM) / max(len(templates), 1)
    for k, (t, c) in enumerate(templates):
        slug = c.slug
        label_mm = PORT_LABEL_MM + k * share
        right = RACK_WIDTH_MM - 2 * RAIL_MM - label_mm - share
        places = panel_layout(t.count, slug, dt.u_height, label_mm=label_mm, right_mm=right)
        out += [replace(u, layer=PORTS) for u in adapters(places, slug, x0, y)]
        for place, name in zip(places, t.names(), strict=True):
            meta = Meta.of(id=f"device-{i}-{side}-port-{_key(name)}", kind="port",
                           device=dev.label, port=name, type=t.type, side=side,
                           positions=str(t.positions))  # fmt: skip
            out.append(Use(connector_component(slug), translate(x0 + place.x, y + place.y),
                           title=f"{dev.label} · {side} port {name} · {t.type}",
                           meta=meta, layer=PORTS))  # fmt: skip
    return out


PORTS = "equipment/ports"  # the layer of ports placed on devices


def elevation(rack: Rack, faces: tuple[str, ...] = FACES, report: RackReport | None = None,
              ports: bool = False) -> Drawing:  # fmt: skip
    """Front and rear elevations side by side, in mm, with unit numbers on the rails, each device
    labeled to fit, full-depth devices shown from behind on the other face, and devices with a
    problem outlined. Devices carry a ``Meta`` (id ``device-<index>``, kind ``device``) for
    ``to_svg(interactive=True)``. With ``ports``, devices with port templates show their ports
    (front ports on the face they are mounted on, rear ports from behind when full depth), each
    a ``Meta`` of kind ``port`` with id ``device-<index>-<front|rear>-port-<name>``, and the
    label moves to the left of the ports; shapes are styled by name (``rail``, ``unit``, ``behind``,
    ``problem``, ``role-<slug>``) for ``to_svg(classes=True)``."""
    rt = rack.rack_type
    report = report or check(rack)
    flagged = {i for p in report.problems if p.kind != "airflow" for i in p.devices}
    height = rt.u_height * RACK_UNIT_MM
    title_h = 24.0
    pitch = RACK_WIDTH_MM + GAP_MM
    left = 30.0  # unit numbers
    styles = {
        "rail": Style(layer="equipment", fill="#d6d5cf", stroke=MUTED, width=0.5),
        "opening": Style(layer="equipment", fill="#fbfbf9", stroke=MUTED, width=0.5),
        "unit": Style(layer="equipment", stroke="#e3e3df", width=0.35),
        "unit-label": Style(layer="equipment/labels", color=MUTED),
        "face-title": Style(layer="notes", color=INK),
        "behind": Style(layer="equipment", fill="#efeeea", stroke="#b5b4ad", width=0.35, dash=True),
        "behind-label": Style(layer="equipment/labels", color=MUTED),
        "problem": Style(layer="checks", stroke="#b42318", width=1.2),
        "device": Style(layer="equipment", fill="#898781", stroke="#52514e", width=0.35),
        "device-label": Style(layer="equipment/labels", color="#ffffff"),
    }
    if ports:
        from ..cabling.connectors import PORT_STYLES

        styles.update(PORT_STYLES)
    for dev in rack.devices:
        role = dev.device_type.role
        if role:
            styles[f"role-{_key(role.slug)}"] = Style(fill=role.color, stroke="#52514e",
                                                      width=0.35, layer="equipment")  # fmt: skip
            styles[f"role-{_key(role.slug)}-label"] = Style(
                color=_on(role.color), layer="equipment/labels"
            )
    width = left + pitch * len(faces) - GAP_MM + 4
    d = Drawing(
        view=(-left, -title_h, width, height + title_h + 6), units="mm", stroke=0.35,
        font=UNIT_LABEL_MM, title=f"Elevation of {rack.label}",
        desc=f"{rt.u_height}U {rt.model}, {len(rack.devices)} devices, "
        f"{report.u_used:g}U used.", styles=styles, layers=standard_layers(),
    )  # fmt: skip

    def unit_top(u: float, h: float) -> float:
        """y of the top edge of something ``h`` units high whose lowest unit is ``u``."""
        k = (u - rt.starting_unit) if rt.desc_units else (rt.top_unit + 1 - (u + h))
        return k * RACK_UNIT_MM

    for n, face in enumerate(faces):
        x0 = n * pitch
        d.add(Text(x0 + RACK_WIDTH_MM / 2, -title_h / 2, face.capitalize(), 12, style="face-title"))
        d.add(Rect(x0, 0, RACK_WIDTH_MM, height, style="rail"))
        d.add(Rect(x0 + RAIL_MM, 0, RACK_WIDTH_MM - 2 * RAIL_MM, height, style="opening"))
        for k in range(rt.u_height):
            u = rt.starting_unit + k
            y = unit_top(u, 1)
            if k:
                edge = y + RACK_UNIT_MM if not rt.desc_units else y
                d.add(Line(x0 + RAIL_MM, edge, x0 + RACK_WIDTH_MM - RAIL_MM, edge, style="unit"))
            d.add(Text(x0 - 3, y + RACK_UNIT_MM / 2, str(u), UNIT_LABEL_MM * 0.8, anchor="end",
                       style="unit-label"))  # fmt: skip

        for i, dev in enumerate(rack.devices):
            dt = dev.device_type
            if dev.position is None or dt.u_height == 0 or face not in dev.faces:
                continue
            if dev.position < rt.starting_unit or dev.top > rt.top_unit + 1:
                continue
            y, h = unit_top(dev.position, dt.u_height), dt.u_height * RACK_UNIT_MM
            seen_from_behind = face != dev.face
            role = f"role-{_key(dt.role.slug)}" if dt.role else "device"
            style = "behind" if seen_from_behind else role
            label = f"Behind: {dev.label}" if seen_from_behind else dev.label
            meta = Meta.of(id=f"device-{i}", kind="device", name=dev.label,
                           position=f"{dev.position:g}", face=dev.face,
                           u_height=f"{dt.u_height:g}")  # fmt: skip
            title = f"{dev.label} · U{dev.position:g} · {dt.u_height:g}U · {dev.face}"
            d.add(Rect(x0 + 0.6, y + 0.4, RACK_WIDTH_MM - 1.2, h - 0.8, rx=1.0, style=style,
                       title=title, meta=meta))  # fmt: skip
            if i in flagged:
                d.add(Rect(x0 + 0.6, y + 0.4, RACK_WIDTH_MM - 1.2, h - 0.8, rx=1.0,
                           style="problem"))  # fmt: skip
            side = "rear" if seen_from_behind else "front"
            shown = []
            if ports and (not seen_from_behind or dt.is_full_depth):
                shown = _port_shapes(i, dev, face, x0, y, side)
            room = (PORT_LABEL_MM - 4) if shown else RACK_WIDTH_MM - 2 * RAIL_MM - 16
            size = fit_size(label, min(LABEL_MM, h * 0.5), room, smallest=4.0)
            if size is None:
                size = 4.0
                label = truncate(label, size, room)
            text_style = "behind-label" if seen_from_behind else f"{style}-label"
            if shown:
                d.add(Text(x0 + RAIL_MM + 2, y + h / 2, label, size, anchor="start",
                           style=text_style))  # fmt: skip
                d.add(*shown)
            else:
                d.add(Text(x0 + RACK_WIDTH_MM / 2, y + h / 2, label, size, style=text_style))
    return d


__all__ = [
    "AIRFLOWS", "FACES", "FORM_FACTORS", "WIDTHS_IN", "Airflow", "Face", "FormFactor",
    "RackProblemKind", "RailWidthIn", "Device", "DeviceType", "InterfaceTemplate",
    "PortMapping", "PortTemplate",
    "Problem",
    "Rack", "RackReport",
    "RackType", "Role", "check", "device_type", "device_types", "elevation",
    "port_map", "rack_type", "rack_types", "roles",
]  # fmt: skip
