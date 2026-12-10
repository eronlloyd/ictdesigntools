"""A building's capacity plan: one set of numbers that every discipline works from.

The IT load of each hall and row, rack density and weight, power and cooling capacity,
redundancy, PUE, fibers per rack and floor loading are decided once, but each discipline's
documents carry their own copy, and the copies drift. A ``CapacityPlan`` holds them in one
place, read from a TOML file that is reviewed like code and compared between revisions, and
every figure a discipline needs is derived from it rather than typed again (#193).

Every number in the plan is a ``Parameter``: its value, the discipline that owns it
(``DISCIPLINES``), how settled it is (``STATUSES``: ``assumed``, ``proposed`` or
``confirmed``) and its source. A bare number is an assumed parameter owned by the field's
default discipline (``OWNERS``).

* ``Basis``: the building's design basis: the utility's capacity, the design PUE, power and
  cooling redundancy and module sizes, the air and liquid temperature rise, and a row density
  limit.
* ``RackProfile``: a kind of rack: its IT load, the share of its heat taken by liquid, its
  weight, footprint, power feeds and fibers.
* ``Floor`` and ``Space``: the floors and the spaces on them, each space with its power and
  cooling capacity and its ``Row``\\s of racks of a profile, built in phases.

``report(plan, phase)`` works out the loads by row, space and building up to a phase, and
checks them: a space's load over its power or cooling, the spaces on a floor over its area,
the facility over the utility, a row over the density limit, a rack heavier than the floor
carries, racks that need more area than their space has, a floor short of
telecommunications rooms (one per floor, and another for each 1,000 m² outside its computer
rooms, which their own distributors serve), a reference to a profile or floor that does not
exist, and a confirmed parameter with no source. ``view(report, discipline)`` gives the
figures one discipline needs, each with the parameters it came from; ``register`` lists the
parameters, by owner and status, and ``diff`` what changed between two revisions.

Flows come from heat and temperature rise, flow = heat / (density × specific heat × ΔT), with
the fluids in ``data/capacity.toml``; PUE is total facility power over IT power, as
ISO/IEC 30134-2 defines it for energy, used here as a design figure for sizing.

>>> plan = CapacityPlan("DC-1", basis=Basis(utility_kw=3000, pue=1.3, air_delta_t_k=11))
>>> plan.profiles.append(RackProfile("ai", it_kw=40, liquid_fraction=0.75, weight_kg=1400))
>>> plan.spaces.append(Space("DH-1", power_kw=2000, air_cooling_kw=500, liquid_cooling_kw=1500,
...                          rows=[Row("A", "ai", racks=24), Row("B", "ai", racks=24)]))
>>> r = report(plan)
>>> r.it_kw, r.facility_kw, round(r.airflow_cfm)
(1920.0, 2496.0, 76591)
>>> [p.kind for p in r.problems]
[]
"""

import itertools
import json
import math
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from ..data import rows as data_rows
from ..units import ft_to_m
from .floor import SPACE_KINDS, G

__all__ = ["DISCIPLINES", "STATUSES", "REDUNDANCY", "OWNERS", "SCHEMA", "Parameter", "Basis",
           "RackProfile", "Row", "Floor", "Space", "CapacityPlan", "Problem", "RowLoad",
           "SpaceLoad", "CapacityReport", "Line", "Change", "fluid", "modules", "report",
           "view", "register", "diff"]  # fmt: skip

SCHEMA = "ictdesigntools.capacity/1"
DISCIPLINES = ("owner", "architectural", "structural", "mechanical", "electrical", "plumbing",
               "telecom")  # fmt: skip
STATUSES = ("assumed", "proposed", "confirmed")
REDUNDANCY = ("N", "N+1", "N+2", "2N", "2N+1")
PLAN_KINDS = ("computer-room", "electrical-room", "mechanical-room", "other")
SERVING_KINDS = ("telecommunications-room", "hda", "mda", "equipment-room")
CFM_PER_M3_S = 60 / ft_to_m(1.0) ** 3  # 1 m³/s in cubic feet per minute

# The discipline that owns each field when the plan does not say.
OWNERS = {
    "utility_kw": "electrical", "pue": "mechanical", "power_redundancy": "electrical",
    "ups_module_kw": "electrical", "cooling_redundancy": "mechanical",
    "cdu_module_kw": "mechanical", "air_delta_t_k": "mechanical",
    "liquid_delta_t_k": "mechanical", "liquid_fluid": "mechanical",
    "max_row_kw_per_m": "owner",
    "it_kw": "owner", "liquid_fraction": "owner", "weight_kg": "owner", "width_mm": "owner",
    "depth_mm": "owner", "feeds": "electrical", "fibers": "telecom",
    "area_m2": "architectural", "load_kn_m2": "structural", "power_kw": "electrical",
    "air_cooling_kw": "mechanical", "liquid_cooling_kw": "mechanical", "racks": "owner",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Parameter:
    """One number (or choice) in the plan: its ``value``, the discipline that ``owner``\\s it,
    its ``status`` (``assumed``, ``proposed`` or ``confirmed``), its ``source`` and a
    ``note``. A confirmed parameter should cite its source."""

    value: float | str
    owner: str = ""
    status: str = "assumed"
    source: str = ""
    note: str = ""

    def __post_init__(self):
        if self.owner and self.owner not in DISCIPLINES:
            raise ValueError(f"Owner must be one of {', '.join(DISCIPLINES)}, not “{self.owner}”.")
        if self.status not in STATUSES:
            raise ValueError(f"Status must be one of {', '.join(STATUSES)}, not “{self.status}”.")

    def __str__(self) -> str:
        return f"{self.value:g}" if isinstance(self.value, int | float) else str(self.value)


def _param(value, name: str) -> Parameter | None:
    """A field's value as a Parameter: None stays None, a bare value is assumed and owned by
    the field's default discipline, and a Parameter without an owner takes that discipline."""
    if value is None or (isinstance(value, Parameter) and value.owner):
        return value
    owner = OWNERS.get(name, "")
    if isinstance(value, Parameter):
        return Parameter(value.value, owner, value.status, value.source, value.note)
    if isinstance(value, dict):
        unknown = set(value) - {"value", "owner", "status", "source", "note"}
        if unknown or "value" not in value:
            extra = f"; not {', '.join(sorted(unknown))}" if unknown else ""
            raise ValueError(f"{name}: a parameter takes value, owner, status, source and "
                             f"note{extra}.")  # fmt: skip
        return Parameter(**{"owner": owner, **value})
    return Parameter(value, owner)


class _Params:
    """Turns every parameter field into a ``Parameter`` after construction."""

    PARAMS: tuple[str, ...] = ()

    def __post_init__(self):
        for name in self.PARAMS:
            setattr(self, name, _param(getattr(self, name), name))

    def parameters(self):
        """The parameters that are set, by field name."""
        for name in self.PARAMS:
            if (p := getattr(self, name)) is not None:
                yield name, p


def _v(p: Parameter | None, default: float | None = None) -> float | None:
    """A parameter's number, or ``default`` when it is not set."""
    return default if p is None else p.value


@dataclass
class Basis(_Params):
    """The building's design basis. ``power_redundancy`` and ``cooling_redundancy`` are one
    of ``REDUNDANCY``; the module sizes turn a load into a number of UPS modules or CDUs.
    ``air_delta_t_k`` and ``liquid_delta_t_k`` are the temperature rise across the IT
    equipment, for airflow and liquid flow; ``liquid_fluid`` a fluid in
    ``data/capacity.toml``. ``max_row_kw_per_m`` limits a row's density."""

    utility_kw: Parameter | float | None = None
    pue: Parameter | float | None = None
    power_redundancy: Parameter | str = "N"
    ups_module_kw: Parameter | float | None = None
    cooling_redundancy: Parameter | str = "N"
    cdu_module_kw: Parameter | float | None = None
    air_delta_t_k: Parameter | float | None = None
    liquid_delta_t_k: Parameter | float | None = None
    liquid_fluid: Parameter | str = "water"
    max_row_kw_per_m: Parameter | float | None = None

    PARAMS = ("utility_kw", "pue", "power_redundancy", "ups_module_kw", "cooling_redundancy",
              "cdu_module_kw", "air_delta_t_k", "liquid_delta_t_k", "liquid_fluid",
              "max_row_kw_per_m")  # fmt: skip

    def __post_init__(self):
        super().__post_init__()
        for name in ("power_redundancy", "cooling_redundancy"):
            if getattr(self, name).value not in REDUNDANCY:
                raise ValueError(f"{name} must be one of {', '.join(REDUNDANCY)}.")


@dataclass
class RackProfile(_Params):
    """A kind of rack: its IT load, the share of its heat removed by liquid (0 for an
    air-cooled rack), its weight loaded, its footprint, its power feeds and the fibers that
    reach it."""

    slug: str
    it_kw: Parameter | float = 0.0
    liquid_fraction: Parameter | float = 0.0
    weight_kg: Parameter | float | None = None
    width_mm: Parameter | float = 600.0
    depth_mm: Parameter | float = 1200.0
    feeds: Parameter | int = 2
    fibers: Parameter | int = 0

    PARAMS = ("it_kw", "liquid_fraction", "weight_kg", "width_mm", "depth_mm", "feeds", "fibers")

    def __post_init__(self):
        super().__post_init__()
        if not 0 <= self.liquid_fraction.value <= 1:
            raise ValueError(f"{self.slug}: liquid_fraction is between 0 and 1.")


@dataclass
class Row(_Params):
    """A row of ``racks`` racks of one profile, built in ``phase`` (1 first)."""

    name: str
    profile: str
    racks: Parameter | int = 1
    phase: int = 1

    PARAMS = ("racks",)


@dataclass
class Floor(_Params):
    """A floor by its ``level`` (1 for the ground floor): its area and the load it carries."""

    level: int
    name: str = ""
    area_m2: Parameter | float | None = None
    load_kn_m2: Parameter | float | None = None

    PARAMS = ("area_m2", "load_kn_m2")


@dataclass
class Space(_Params):
    """A space on a floor: its ``kind`` (from ``spaces.floor.SPACE_KINDS``, or a computer,
    electrical or mechanical room), its area, the power and cooling provided to it, the load
    its floor carries where it differs from the floor's, and its rows of racks."""

    name: str
    kind: str = "computer-room"
    floor: int | None = None
    area_m2: Parameter | float | None = None
    power_kw: Parameter | float | None = None
    air_cooling_kw: Parameter | float | None = None
    liquid_cooling_kw: Parameter | float | None = None
    load_kn_m2: Parameter | float | None = None
    rows: list[Row] = field(default_factory=list)

    PARAMS = ("area_m2", "power_kw", "air_cooling_kw", "liquid_cooling_kw", "load_kn_m2")

    def __post_init__(self):
        super().__post_init__()
        if self.kind not in SPACE_KINDS and self.kind not in PLAN_KINDS:
            raise ValueError(f"{self.name}: unknown space kind “{self.kind}”.")


def _build(cls, data: dict, where: str):
    """A plan object from a TOML table, naming any key the class does not take."""
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"{where}: unknown key{'s' * (len(unknown) > 1)} "
                         f"{', '.join(sorted(unknown))}.")  # fmt: skip
    try:
        return cls(**data)
    except TypeError as exc:
        raise ValueError(f"{where}: {exc}") from None


@dataclass
class CapacityPlan:
    """A building's capacity plan: its design basis, rack profiles, floors and spaces. Load
    one from a TOML file with ``CapacityPlan.load`` or build it in code."""

    name: str
    revision: str = ""
    basis: Basis = field(default_factory=Basis)
    profiles: list[RackProfile] = field(default_factory=list)
    floors: list[Floor] = field(default_factory=list)
    spaces: list[Space] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> CapacityPlan:
        """A plan from parsed TOML: ``schema``, ``name``, ``revision``, ``[basis]``,
        ``[[profiles]]``, ``[[floors]]`` and ``[[spaces]]`` with their ``[[spaces.rows]]``."""
        data = dict(data)
        if (schema := data.pop("schema", SCHEMA)) != SCHEMA:
            raise ValueError(f"This reads plans of schema {SCHEMA}, not {schema}.")
        unknown = set(data) - {"name", "revision", "basis", "profiles", "floors", "spaces"}
        if unknown:
            raise ValueError(f"Unknown plan keys: {', '.join(sorted(unknown))}.")
        spaces = []
        for i, s in enumerate(data.get("spaces", []), 1):
            s = dict(s)
            where = f"space {s.get('name', i)}"
            rows = [_build(Row, r, f"{where}, row {j}") for j, r in enumerate(s.pop("rows", []), 1)]
            spaces.append(_build(Space, {**s, "rows": rows}, where))
        return cls(
            name=data.get("name", ""),
            revision=str(data.get("revision", "")),
            basis=_build(Basis, data.get("basis", {}), "basis"),
            profiles=[_build(RackProfile, p, f"profile {i}")
                      for i, p in enumerate(data.get("profiles", []), 1)],
            floors=[_build(Floor, f, f"floor {i}")
                    for i, f in enumerate(data.get("floors", []), 1)],
            spaces=spaces,
        )  # fmt: skip

    @classmethod
    def loads(cls, text: str) -> CapacityPlan:
        """A plan from TOML text."""
        return cls.from_dict(tomllib.loads(text))

    @classmethod
    def load(cls, path: str | Path) -> CapacityPlan:
        """A plan from a TOML file."""
        return cls.loads(Path(path).read_text(encoding="utf-8"))

    def to_dict(self) -> dict:
        """The plan as data for TOML, the inverse of ``from_dict``: a parameter is a table of
        its value, owner, status and the source and note it has, and a field not set is left
        out."""

        def params(obj, keep=()) -> dict:
            out = {k: getattr(obj, k) for k in keep}
            for name, p in obj.parameters():
                out[name] = {k: v for k, v in (("value", p.value), ("owner", p.owner),
                             ("status", p.status), ("source", p.source), ("note", p.note))
                             if v != ""}  # fmt: skip
            return out

        data: dict = {"schema": SCHEMA, "name": self.name}
        if self.revision:
            data["revision"] = self.revision
        data["basis"] = params(self.basis)
        data["profiles"] = [params(p, ("slug",)) for p in self.profiles]
        data["floors"] = [params(f, ("level", "name") if f.name else ("level",))
                          for f in self.floors]  # fmt: skip
        data["spaces"] = []
        for s in self.spaces:
            keep = ("name", "kind") + (("floor",) if s.floor is not None else ())
            d = params(s, keep)
            if s.rows:
                d["rows"] = [params(r, ("name", "profile", "phase")) for r in s.rows]
            data["spaces"].append(d)
        return data

    def dumps(self) -> str:
        """The plan as TOML text that ``loads`` reads back to an equal plan."""
        return _toml_dumps(self.to_dict())

    def profile(self, slug: str) -> RackProfile | None:
        return next((p for p in self.profiles if p.slug == slug), None)

    def floor(self, level: int | None) -> Floor | None:
        return next((f for f in self.floors if f.level == level), None)

    def parameters(self):
        """Every parameter, by its path: ``basis.pue``, ``profiles.ai.it_kw``,
        ``floors.1.area_m2``, ``spaces.DH-1.power_kw``, ``spaces.DH-1.rows.A.racks``."""
        for name, p in self.basis.parameters():
            yield f"basis.{name}", p
        for prof in self.profiles:
            for name, p in prof.parameters():
                yield f"profiles.{prof.slug}.{name}", p
        for f in self.floors:
            for name, p in f.parameters():
                yield f"floors.{f.level}.{name}", p
        for s in self.spaces:
            for name, p in s.parameters():
                yield f"spaces.{s.name}.{name}", p
            for r in s.rows:
                for name, p in r.parameters():
                    yield f"spaces.{s.name}.rows.{r.name}.{name}", p


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + " }"
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)  # a JSON string is a TOML basic string


def _toml_dumps(data: dict, prefix: str = "") -> str:
    """TOML for nested data of tables, arrays of tables and plain values; a table whose
    values are all plain values is written inline."""
    lines, tables = [], []
    for k, v in data.items():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            tables += [(f"[[{prefix}{k}]]", x, f"{prefix}{k}.") for x in v]
        elif isinstance(v, dict) and any(isinstance(x, dict | list) for x in v.values()):
            tables.append((f"[{prefix}{k}]", v, f"{prefix}{k}."))
        else:
            lines.append(f"{k} = {_toml_value(v)}")
    out = "\n".join(lines)
    for head, body, sub in tables:
        out += f"\n\n{head}\n" + _toml_dumps(body, sub)
    return out.strip("\n") + "\n"


# --- reference data and arithmetic -----------------------------------------------------------


def fluid(slug: str) -> tuple[float, float]:
    """A cooling medium's density (kg/m³) and specific heat (kJ/(kg·K)), from
    ``data/capacity.toml``."""
    for row in data_rows("capacity", "fluid"):
        if row["slug"] == slug:
            return row["density_kg_per_m3"], row["specific_heat_kj_per_kg_k"]
    raise KeyError(f"No fluid “{slug}” in data/capacity.toml.")


def _rule(slug: str) -> float:
    return next(r["value"] for r in data_rows("capacity", "rule") if r["slug"] == slug)


def _flow_m3_s(heat_kw: float, medium: str, delta_t_k: float | None) -> float | None:
    """The volume flow that carries ``heat_kw`` away at a temperature rise of ``delta_t_k``."""
    if not delta_t_k:
        return None
    density, cp = fluid(medium)
    return heat_kw / (density * cp * delta_t_k)


def modules(load_kw: float, module_kw: float, redundancy: str = "N") -> int:
    """The modules of ``module_kw`` (UPS modules, CDUs) a load needs under a redundancy
    scheme: N carries the load, N+1 and N+2 add spares, 2N doubles it, 2N+1 doubles it and
    adds one.

    >>> modules(2600, 1250, "N"), modules(2600, 1250, "N+1"), modules(2600, 1250, "2N")
    (3, 4, 6)
    """
    if redundancy not in REDUNDANCY:
        raise ValueError(f"Redundancy must be one of {', '.join(REDUNDANCY)}.")
    n = math.ceil(load_kw / module_kw - 1e-9) if load_kw > 0 else 0
    return {"N": n, "N+1": n + 1, "N+2": n + 2, "2N": 2 * n, "2N+1": 2 * n + 1}[redundancy]


# --- the report ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Problem:
    """Something the plan does not close: its ``kind``, a ``message``, the parameter paths
    or names it concerns (``refs``) and its ``severity`` (``error`` or ``warning``)."""

    kind: str  # reference, power, cooling, density, structure, area, telecom or unsourced
    message: str
    refs: tuple[str, ...] = ()
    severity: str = "error"

    @property
    def warning(self) -> bool:
        return self.severity == "warning"


@dataclass(frozen=True, slots=True)
class RowLoad:
    """A row's loads: its racks, IT load and how its heat leaves, its length and density, its
    weight and each rack's load on its footprint, and its fibers and power feeds."""

    space: str
    row: str
    profile: str
    phase: int
    racks: int
    it_kw: float
    air_kw: float
    liquid_kw: float
    length_m: float
    footprint_m2: float
    weight_kg: float | None
    rack_load_kn_m2: float | None
    fibers: int
    feeds: int

    @property
    def kw_per_m(self) -> float:
        return self.it_kw / self.length_m if self.length_m else 0.0

    @property
    def kw_per_ft(self) -> float:
        return self.kw_per_m * ft_to_m(1.0)


@dataclass(frozen=True, slots=True)
class SpaceLoad:
    """A space's loads against what is provided to it, and the flows its cooling needs."""

    name: str
    kind: str
    floor: int | None
    racks: int
    it_kw: float
    air_kw: float
    liquid_kw: float
    weight_kg: float
    footprint_m2: float
    fibers: int
    feeds: int
    airflow_m3_s: float | None
    liquid_l_min: float | None
    max_rack_load_kn_m2: float | None


@dataclass(frozen=True, slots=True)
class CapacityReport:
    """What ``report`` works out for a plan up to a phase: rows, spaces, the building's
    loads, flows and modules, the telecommunications rooms each floor has and needs, and the
    problems found."""

    plan: CapacityPlan
    phase: int | None
    rows: tuple[RowLoad, ...]
    spaces: tuple[SpaceLoad, ...]
    it_kw: float
    air_kw: float
    liquid_kw: float
    facility_kw: float | None
    ups_modules: int | None
    cdu_modules: int | None
    airflow_m3_s: float | None
    liquid_l_min: float | None
    telecom_rooms: dict[int, tuple[int, int]]  # floor level: (has, needs)
    problems: tuple[Problem, ...]

    @property
    def racks(self) -> int:
        return sum(r.racks for r in self.rows)

    @property
    def airflow_cfm(self) -> float | None:
        return None if self.airflow_m3_s is None else self.airflow_m3_s * CFM_PER_M3_S

    @property
    def passes(self) -> bool:
        return not any(p.severity == "error" for p in self.problems)


def _row_load(space: Space, row: Row, prof: RackProfile) -> RowLoad:
    n = int(row.racks.value)
    it = float(prof.it_kw.value * n)
    liquid = it * prof.liquid_fraction.value
    w, d = prof.width_mm.value, prof.depth_mm.value
    weight = _v(prof.weight_kg)
    load = weight * G / 1000 / (w * d / 1e6) if weight is not None else None
    return RowLoad(space.name, row.name, prof.slug, row.phase, n, it, it - liquid, liquid,
                   n * w / 1000, n * w * d / 1e6, None if weight is None else weight * n, load,
                   int(prof.fibers.value) * n, int(prof.feeds.value) * n)  # fmt: skip


def _over(kind, load, cap, what, refs, unit="kW") -> list[Problem]:
    if cap is None or load <= cap + 1e-9:
        return []
    return [Problem(kind, f"{what}: {load:,.0f} {unit} over the {cap:,.0f} {unit} provided.", refs)]


def report(plan: CapacityPlan, phase: int | None = None) -> CapacityReport:
    """The plan's loads by row, space and building, with the rows built up to ``phase``
    (None: every phase), and the problems found."""
    b = plan.basis
    problems: list[Problem] = []
    rows: list[RowLoad] = []
    spaces: list[SpaceLoad] = []
    levels = {f.level for f in plan.floors}

    for s in plan.spaces:
        here = f"spaces.{s.name}"
        if s.floor is not None and plan.floors and s.floor not in levels:
            problems.append(Problem("reference", f"{s.name} is on floor {s.floor}, which the "
                                    "plan does not have.", (here,)))  # fmt: skip
        mine = []
        for r in s.rows:
            if phase is not None and r.phase > phase:
                continue
            prof = plan.profile(r.profile)
            if prof is None:
                problems.append(Problem("reference", f"Row {r.name} in {s.name} names the rack "
                                        f"profile “{r.profile}”, which the plan does not have.",
                                        (f"{here}.rows.{r.name}",)))  # fmt: skip
                continue
            mine.append(_row_load(s, r, prof))
        rows += mine

        it, air, liquid = (
            sum(getattr(r, k) for r in mine) for k in ("it_kw", "air_kw", "liquid_kw")
        )
        loads = [r.rack_load_kn_m2 for r in mine if r.rack_load_kn_m2 is not None]
        footprint = sum(r.footprint_m2 for r in mine)
        air_flow = _flow_m3_s(air, "air", _v(b.air_delta_t_k))
        liq_flow = _flow_m3_s(liquid, b.liquid_fluid.value, _v(b.liquid_delta_t_k))
        spaces.append(
            SpaceLoad(
                s.name,
                s.kind,
                s.floor,
                sum(r.racks for r in mine),
                it,
                air,
                liquid,
                sum(r.weight_kg or 0 for r in mine),
                footprint,
                sum(r.fibers for r in mine),
                sum(r.feeds for r in mine),
                air_flow,
                None if liq_flow is None else liq_flow * 60_000,
                max(loads, default=None),
            )
        )

        problems += _over("power", it, _v(s.power_kw), f"{s.name} IT load", (f"{here}.power_kw",))
        problems += _over("cooling", air, _v(s.air_cooling_kw), f"{s.name} heat to air",
                          (f"{here}.air_cooling_kw",))  # fmt: skip
        problems += _over("cooling", liquid, _v(s.liquid_cooling_kw), f"{s.name} heat to liquid",
                          (f"{here}.liquid_cooling_kw",))  # fmt: skip
        problems += _over("area", footprint, _v(s.area_m2), f"{s.name} rack footprint",
                          (f"{here}.area_m2",), "m²")  # fmt: skip

        floor = plan.floor(s.floor)
        rating = _v(s.load_kn_m2) or _v(floor.load_kn_m2 if floor else None)
        where = f"{here}.load_kn_m2" if s.load_kn_m2 else f"floors.{s.floor}.load_kn_m2"
        for r in mine:
            ref = f"{here}.rows.{r.row}"
            if rating is not None and r.rack_load_kn_m2 is not None and r.rack_load_kn_m2 > rating:
                problems.append(Problem("structure", f"A {r.profile} rack in row {r.row} of "
                                        f"{s.name} puts {r.rack_load_kn_m2:.1f} kN/m² on its "
                                        f"footprint; the floor carries {rating:g} kN/m².",
                                        (ref, where)))  # fmt: skip
            limit = _v(b.max_row_kw_per_m)
            if limit is not None and r.kw_per_m > limit + 1e-9:
                problems.append(Problem("density", f"Row {r.row} of {s.name} is {r.kw_per_m:.1f} "
                                        f"kW/m ({r.kw_per_ft:.1f} kW/ft), over the "
                                        f"{limit:g} kW/m limit.",
                                        (ref, "basis.max_row_kw_per_m")))  # fmt: skip

    it = sum(s.it_kw for s in spaces)
    air = sum(s.air_kw for s in spaces)
    liquid = sum(s.liquid_kw for s in spaces)
    facility = it * b.pue.value if b.pue else None
    if facility is not None:
        problems += _over("power", facility, _v(b.utility_kw), f"Facility load at PUE {b.pue}",
                          ("basis.utility_kw", "basis.pue"))  # fmt: skip
    ups = (modules(it, b.ups_module_kw.value, b.power_redundancy.value)
           if b.ups_module_kw else None)  # fmt: skip
    cdus = (modules(liquid, b.cdu_module_kw.value, b.cooling_redundancy.value)
            if b.cdu_module_kw else None)  # fmt: skip
    air_flow = _flow_m3_s(air, "air", _v(b.air_delta_t_k))
    liq_flow = _flow_m3_s(liquid, b.liquid_fluid.value, _v(b.liquid_delta_t_k))

    for f in plan.floors:
        if f.area_m2 is None:
            continue
        on = [s for s in plan.spaces if s.floor == f.level and s.area_m2 is not None]
        problems += _over("area", sum(s.area_m2.value for s in on), f.area_m2.value,
                          f"Floor {f.level} spaces", (f"floors.{f.level}.area_m2",),
                          "m²")  # fmt: skip

    rooms = {}
    per_room = _rule("tr-area-m2")
    for f in plan.floors:
        if f.area_m2 is None:
            continue
        here = [s for s in plan.spaces if s.floor == f.level]
        has = sum(1 for s in here if s.kind in SERVING_KINDS)
        rooms_m2 = sum(_v(s.area_m2, 0) for s in here if s.kind == "computer-room")
        served = max(0.0, f.area_m2.value - rooms_m2)
        needs = max(1, math.ceil(served / per_room - 1e-9))
        rooms[f.level] = (has, needs)
        if has < needs:
            problems.append(Problem("telecom", f"Floor {f.level} has {has} telecommunications "
                                    f"room{'s' * (has != 1)} or distributors; its {served:,.0f} m² "
                                    f"outside computer rooms asks for {needs}.",
                                    (f"floors.{f.level}.area_m2",), "warning"))  # fmt: skip

    for path, p in plan.parameters():
        if p.status == "confirmed" and not p.source.strip():
            problems.append(Problem("unsourced", f"{path} is confirmed but cites no source.",
                                    (path,), "warning"))  # fmt: skip

    return CapacityReport(plan, phase, tuple(rows), tuple(spaces), it, air, liquid, facility,
                          ups, cdus, air_flow, None if liq_flow is None else liq_flow * 60_000,
                          rooms, tuple(problems))  # fmt: skip


# --- views, register and diff ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Line:
    """One figure in a discipline's view: what it is, its value and unit, and the parameter
    paths it was worked out from."""

    quantity: str
    value: float | int | str
    unit: str = ""
    basis: tuple[str, ...] = ()

    def __str__(self) -> str:
        if isinstance(self.value, float):
            v = f"{self.value:,.1f}"
        else:
            v = f"{self.value:,}" if isinstance(self.value, int) else str(self.value)
        return f"{self.quantity}: {v}{' ' + self.unit if self.unit else ''}"


def _cap(p: Parameter | None) -> str:
    return "" if p is None else f" of {p.value:,g}"


def view(r: CapacityReport, discipline: str) -> list[Line]:
    """The figures one discipline needs from the plan, each with the parameters behind it.

    * electrical: IT and facility load, the utility, UPS modules, and each space's IT load
      against its power and the feeds it takes;
    * mechanical: heat to air and to liquid, airflow, liquid flow and CDUs, building and per
      space;
    * plumbing: liquid flow, building and per space;
    * telecom: racks and fibers per space, and telecommunications rooms per floor;
    * structural: weight per space and the heaviest rack's footprint load;
    * architectural: rack footprint per space and row lengths;
    * owner: racks by profile and density by row.
    """
    if discipline not in DISCIPLINES:
        raise ValueError(f"Discipline must be one of {', '.join(DISCIPLINES)}.")
    plan, b = r.plan, r.plan.basis
    loads = ("profiles.*.it_kw", "spaces.*.rows.*.racks")
    split = (*loads, "profiles.*.liquid_fraction")
    out: list[Line] = []
    add = out.append
    if discipline == "electrical":
        add(Line("IT load", r.it_kw, "kW", loads))
        if r.facility_kw is not None:
            add(Line(f"Facility load at PUE {b.pue}", r.facility_kw, "kW", (*loads, "basis.pue")))
        if b.utility_kw:
            add(Line("Utility capacity", b.utility_kw.value, "kW", ("basis.utility_kw",)))
        if r.ups_modules is not None:
            add(Line(f"UPS modules of {b.ups_module_kw} kW ({b.power_redundancy})",
                     r.ups_modules, "", (*loads, "basis.ups_module_kw",
                                         "basis.power_redundancy")))  # fmt: skip
        for s, sp in zip(r.spaces, plan.spaces, strict=True):
            if not s.racks:
                continue
            add(Line(f"{s.name} IT load{_cap(sp.power_kw)}", s.it_kw, "kW",
                     (*loads, f"spaces.{s.name}.power_kw")))  # fmt: skip
            add(Line(f"{s.name} rack power feeds", s.feeds, "", ("profiles.*.feeds",)))
    elif discipline in ("mechanical", "plumbing"):
        mech = discipline == "mechanical"
        if mech:
            add(Line("Heat to air", r.air_kw, "kW", split))
            add(Line("Heat to liquid", r.liquid_kw, "kW", split))
            if r.airflow_m3_s is not None:
                add(Line(f"Airflow at ΔT {b.air_delta_t_k} K", r.airflow_m3_s, "m³/s",
                         (*split, "basis.air_delta_t_k")))  # fmt: skip
                add(Line(f"Airflow at ΔT {b.air_delta_t_k} K", r.airflow_cfm, "CFM",
                         (*split, "basis.air_delta_t_k")))  # fmt: skip
        if r.liquid_l_min is not None:
            add(Line(f"Liquid flow ({b.liquid_fluid}) at ΔT {b.liquid_delta_t_k} K",
                     r.liquid_l_min, "L/min", (*split, "basis.liquid_delta_t_k",
                                               "basis.liquid_fluid")))  # fmt: skip
        if mech and r.cdu_modules is not None:
            add(Line(f"CDUs of {b.cdu_module_kw} kW ({b.cooling_redundancy})", r.cdu_modules,
                     "", (*split, "basis.cdu_module_kw", "basis.cooling_redundancy")))  # fmt: skip
        for s, sp in zip(r.spaces, plan.spaces, strict=True):
            if not s.racks:
                continue
            here = f"spaces.{s.name}"
            if mech:
                add(Line(f"{s.name} heat to air{_cap(sp.air_cooling_kw)}", s.air_kw, "kW",
                         (*split, f"{here}.air_cooling_kw")))  # fmt: skip
                add(Line(f"{s.name} heat to liquid{_cap(sp.liquid_cooling_kw)}", s.liquid_kw,
                         "kW", (*split, f"{here}.liquid_cooling_kw")))  # fmt: skip
            if s.liquid_l_min is not None and s.liquid_kw:
                add(Line(f"{s.name} liquid flow", s.liquid_l_min, "L/min",
                         (*split, "basis.liquid_delta_t_k")))  # fmt: skip
    elif discipline == "telecom":
        add(Line("Racks", r.racks, "", ("spaces.*.rows.*.racks",)))
        add(Line("Fibers to racks", sum(s.fibers for s in r.spaces), "",
                 ("profiles.*.fibers", "spaces.*.rows.*.racks")))  # fmt: skip
        for s in r.spaces:
            if s.racks:
                add(Line(f"{s.name} racks / fibers", f"{s.racks} / {s.fibers}", "",
                         ("profiles.*.fibers", f"spaces.{s.name}.rows.*.racks")))  # fmt: skip
        for level, (has, needs) in sorted(r.telecom_rooms.items()):
            add(Line(f"Floor {level} telecommunications rooms (has / needs)", f"{has} / {needs}",
                     "", (f"floors.{level}.area_m2",)))  # fmt: skip
    elif discipline == "structural":
        for s, sp in zip(r.spaces, plan.spaces, strict=True):
            if not s.racks:
                continue
            add(Line(f"{s.name} rack weight", s.weight_kg, "kg",
                     ("profiles.*.weight_kg", f"spaces.{s.name}.rows.*.racks")))  # fmt: skip
            if s.max_rack_load_kn_m2 is not None:
                f = plan.floor(sp.floor)
                rating = sp.load_kn_m2 or (f.load_kn_m2 if f else None)
                add(Line(f"{s.name} heaviest rack on its footprint{_cap(rating)}",
                         s.max_rack_load_kn_m2, "kN/m²",
                         ("profiles.*.weight_kg", "profiles.*.width_mm",
                          "profiles.*.depth_mm")))  # fmt: skip
    elif discipline == "architectural":
        for s, sp in zip(r.spaces, plan.spaces, strict=True):
            if s.racks:
                add(Line(f"{s.name} rack footprint{_cap(sp.area_m2)}", s.footprint_m2, "m²",
                         ("profiles.*.width_mm", "profiles.*.depth_mm",
                          f"spaces.{s.name}.area_m2")))  # fmt: skip
        for row in r.rows:
            add(Line(f"{row.space} row {row.row} length", row.length_m, "m",
                     ("profiles.*.width_mm",
                      f"spaces.{row.space}.rows.{row.row}.racks")))  # fmt: skip
    else:  # owner
        for slug, group in itertools.groupby(sorted(r.rows, key=lambda x: x.profile),
                                             key=lambda x: x.profile):  # fmt: skip
            add(
                Line(
                    f"Racks of {slug}", sum(x.racks for x in group), "", ("spaces.*.rows.*.racks",)
                )
            )
        for row in r.rows:
            add(Line(f"{row.space} row {row.row} density", row.kw_per_m, "kW/m",
                     (f"profiles.{row.profile}.it_kw", f"profiles.{row.profile}.width_mm",
                      "basis.max_row_kw_per_m")))  # fmt: skip
    return out


def register(plan: CapacityPlan, owner: str | None = None,
             status: str | None = None) -> list[tuple[str, Parameter]]:  # fmt: skip
    """The plan's parameters by path, optionally only one discipline's or one status: the
    assumptions still open for the mechanical engineer are ``register(plan, "mechanical",
    "assumed")``."""
    return [(path, p) for path, p in plan.parameters()
            if owner in (None, p.owner) and status in (None, p.status)]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Change:
    """A parameter added, removed or changed between two revisions of a plan."""

    path: str
    old: Parameter | None
    new: Parameter | None

    @property
    def owner(self) -> str:
        return (self.new or self.old).owner

    def __str__(self) -> str:
        if self.old is None:
            return f"{self.path}: added, {self.new} ({self.new.status})"
        if self.new is None:
            return f"{self.path}: removed (was {self.old})"
        if self.old.value != self.new.value:
            return f"{self.path}: {self.old} → {self.new} ({self.new.status})"
        what = [k for k in ("owner", "status", "source", "note")
                if getattr(self.old, k) != getattr(self.new, k)]  # fmt: skip
        return f"{self.path}: {', '.join(what)} changed ({self.new.status})"


def diff(old: CapacityPlan, new: CapacityPlan) -> list[Change]:
    """What changed from one revision of a plan to the next, parameter by parameter, in the
    new plan's order and then what it removed."""
    a, b = dict(old.parameters()), dict(new.parameters())
    out = [Change(k, a.get(k), v) for k, v in b.items() if a.get(k) != v]
    out += [Change(k, v, None) for k, v in a.items() if k not in b]
    return out
