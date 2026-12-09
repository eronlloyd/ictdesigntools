"""Requirement modules: building blocks that turn a compute requirement into a capacity plan.

A ``Requirement`` says what a case asks for in a planner's terms: a compute system of
``data/superpods.toml`` and how many GPUs, nodes or scalable units of it, a BICSI 002
availability class, the phases it is built in, and the site's limits. Modules each own one
part of the design and add it to a ``spaces.capacity.CapacityPlan``:

* ``Compute`` (ICT): the compute racks and their profile, from the system's rack data;
* ``Network`` (ICT): the fabric's switches from ``network.rail.superpod``, in network racks in
  a main distribution area, and the fabric's fibers to each compute rack;
* ``Hall`` (architectural): computer rooms of rows, the area of each from its rows, aisles
  and circulation;
* ``Power`` (electrical): the design basis's UPS modules and redundancy from the class, power
  provided to each space in blocks, the utility and PUE, and electrical rooms per path;
* ``Cooling`` (mechanical): cooling redundancy and CDUs, air and liquid cooling provided in
  blocks, temperature rises, and mechanical rooms per path;
* ``Support`` (architectural): entrance rooms for the class, staging and operations space,
  telecommunications rooms for the rest of the floor, and the floor that holds it all.

``compose(requirement, modules)`` runs them in that order and returns the plan, so its
``report``, ``view``, ``register`` and ``diff`` work as on a plan written by hand. Every
number a module adds is an *assumed* parameter whose source says which module set it, from
what: a value from the reference data cites its row, and a planning default says so. The
plan's register is then the list of what to confirm.

>>> from ictdesigntools.spaces.capacity import report
>>> plan = compose(Requirement("GB200 study", system="dgx-gb200", gpus=4608,
...                            availability="F3", utility_kw=20000))
>>> r = report(plan)
>>> r.racks, round(r.it_kw), r.ups_modules
(129, 8720, 8)
>>> [s.name for s in plan.spaces]
['DH-1', 'MDA-1', 'ELEC-A', 'ELEC-B', 'MECH-A', 'MECH-B', 'ER-1', 'SUPPORT', 'TR-1', 'TR-2']
>>> r.problems
()
>>> plan.spaces[0].area_m2.source[:47]
'Hall: 4 rows with Data center row, 1.2 m cold a'
"""

import math
from dataclasses import dataclass, field

from ..data import rows as data_rows
from ..network.rail import fabric_counts, superpod, superpods
from ..network.topology import fiber_runs
from ..spaces.capacity import (
    SERVING_KINDS,
    Basis,
    CapacityPlan,
    Floor,
    Parameter,
    RackProfile,
    Row,
    Space,
)
from ..spaces.capacity import modules as count_modules
from ..spaces.clearances import clearance
from .reference import AvailabilityClass, PlanningError, availability_class, default, system

__all__ = ["Requirement", "Draft", "Module", "Compute", "Network", "Hall", "Power", "Cooling",
           "Support", "DEFAULT_MODULES", "compose"]  # fmt: skip

DATA = "data/planning.toml"


def _assumed(value, owner: str, source: str) -> Parameter:
    return Parameter(value, owner, "assumed", source)


def _given(value, owner: str, what: str) -> Parameter | None:
    """A requirement's own number, or a Parameter it gave, as the plan carries it."""
    if value is None or isinstance(value, Parameter):
        return value
    return Parameter(value, owner, "proposed", f"Requirement: {what}")


def _pick(given, slug: str) -> tuple[float, str]:
    """A module's own setting, or the planning default, with where it came from."""
    if given is not None:
        return given, "set on the module"
    d = default(slug)
    return d.value, f"{DATA} default {slug}: {d.source}"


def _blocks(load: float, block: float) -> float:
    """``load`` rounded up to whole blocks."""
    return math.ceil(load / block - 1e-9) * block if load > 0 else 0.0


def _row_names(n: int) -> str:
    """Row names A, B, …, Z, AA, AB, …"""
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


@dataclass(frozen=True, slots=True)
class Requirement:
    """What a case asks for: a ``system`` (a row of ``data/superpods.toml``) and how much of
    it, as ``gpus``, ``nodes`` or scalable units (``sus``); the BICSI 002 ``availability``
    class (``F0`` to ``F4``); the ``phases`` it is built in, its racks split evenly; and the
    site's limits: ``utility_kw``, ``pue``, ``floor_area_m2`` and ``floor_load_kn_m2``."""

    name: str
    system: str = "dgx-gb200"
    gpus: int | None = None
    nodes: int | None = None
    sus: int | None = None
    availability: str = "F3"
    phases: int = 1
    utility_kw: float | Parameter | None = None
    pue: float | Parameter | None = None
    floor_area_m2: float | Parameter | None = None
    floor_load_kn_m2: float | Parameter | None = None

    def __post_init__(self):
        if sum(x is not None for x in (self.gpus, self.nodes, self.sus)) != 1:
            raise PlanningError(f"{self.name}: give one of gpus, nodes or sus.")
        if self.system not in superpods():
            raise PlanningError(f"{self.name}: no system “{self.system}” in "
                                f"data/superpods.toml; use one of "
                                f"{', '.join(sorted(superpods()))}.")  # fmt: skip
        if self.phases < 1:
            raise PlanningError(f"{self.name}: phases is 1 or more.")
        availability_class(self.availability)

    def node_count(self) -> int:
        """The compute nodes the requirement asks for."""
        row = superpods()[self.system]
        if self.nodes is not None:
            return self.nodes
        if self.sus is not None:
            return self.sus * row["nodes_per_su"]
        return math.ceil(self.gpus / row["gpus_per_node"])


@dataclass
class Draft:
    """The plan as the modules build it, with what each leaves for the next: the
    requirement and its class, the compute racks per phase and their profile, the fabric's
    counts, and the spaces each module added."""

    requirement: Requirement
    klass: AvailabilityClass
    plan: CapacityPlan
    nodes: int = 0
    compute_profile: str = ""
    compute_racks: list[int] = field(default_factory=list)  # per phase
    fabric_strands: int = 0
    halls: list[Space] = field(default_factory=list)

    def it_kw(self, space: Space) -> tuple[float, float]:
        """A space's IT load at full build, and the share of it to liquid."""
        it = liquid = 0.0
        for r in space.rows:
            p = self.plan.profile(r.profile)
            kw = p.it_kw.value * r.racks.value
            it += kw
            liquid += kw * p.liquid_fraction.value
        return it, liquid


class Module:
    """A building block: ``apply(draft)`` adds its part of the design to the draft's plan.
    ``STAGE`` orders the modules in ``compose``: compute 10, network 20, hall 30, power 40,
    cooling 50, support 60."""

    STAGE = 100

    def apply(self, draft: Draft) -> None:  # pragma: no cover (abstract)
        raise NotImplementedError


@dataclass
class Compute(Module):
    """The compute racks: the requirement's nodes, ``nodes_per_rack`` of
    ``data/superpods.toml`` to a rack, as one rack profile. The rack's load, weight, liquid
    share and footprint come from ``data/planning.toml``, or from ``it_kw``,
    ``weight_kg`` and ``liquid_fraction`` given here."""

    it_kw: float | None = None
    weight_kg: float | None = None
    liquid_fraction: float | None = None

    STAGE = 10

    def apply(self, draft: Draft) -> None:
        req = draft.requirement
        row = superpods()[req.system]
        per_rack = row["nodes_per_rack"]
        nodes = req.node_count()
        racks = math.ceil(nodes / per_rack)
        draft.nodes = nodes
        where = f"Compute: {req.system}, {per_rack} nodes a rack (data/superpods.toml)"

        if self.it_kw is None:
            spec = system(req.system)
            ref = f"{where}; {DATA} system {req.system}: {spec.source}"
            kw = spec.rack_kw if spec.rack_kw is not None else spec.node_kw * per_rack
            weight = spec.node_weight_kg * per_rack if spec.node_weight_kg else None
            liquid, w, d = spec.liquid_fraction, spec.width_mm, spec.depth_mm
        else:
            spec, ref = None, f"{where}; set on Compute"
            kw, weight, liquid, w, d = self.it_kw, None, 0.0, 600.0, 1200.0
        if self.weight_kg is not None:
            weight = self.weight_kg
        if self.liquid_fraction is not None:
            liquid = self.liquid_fraction

        draft.plan.profiles.append(RackProfile(
            req.system,
            it_kw=_assumed(kw, "owner", ref),
            liquid_fraction=_assumed(liquid, "owner", ref),
            weight_kg=None if weight is None else _assumed(weight, "owner", ref),
            width_mm=_assumed(w, "owner", ref),
            depth_mm=_assumed(d, "owner", ref),
            feeds=_assumed(2, "electrical", f"{where}; two power feeds a rack assumed"),
        ))  # fmt: skip
        draft.compute_profile = req.system
        base, extra = divmod(racks, req.phases)
        draft.compute_racks = [base + (i < extra) for i in range(req.phases)]


@dataclass
class Network(Module):
    """The compute fabric: ``network.rail.superpod`` for the requirement's nodes, its leaf,
    spine and core switches ``switches_per_rack`` to a network rack of ``switch_kw`` each,
    in rows in a main distribution area built in phase 1; and each compute rack's fibers,
    the strands from its nodes to the leaves. Where the generation has a fabric manager and
    the nodes fill their last SU, the manager takes one node's place, as NVIDIA's designs
    do."""

    switches_per_rack: int | None = None
    switch_kw: float | None = None
    space: str = "MDA-1"

    STAGE = 20

    def apply(self, draft: Draft) -> None:
        req = draft.requirement
        row = superpods()[req.system]
        nodes = draft.nodes
        if row.get("management_links") and nodes % row["nodes_per_su"] == 0:
            nodes -= 1  # the fabric manager takes a node's place, as NVIDIA's designs do
        try:
            t = superpod(req.system, nodes=nodes)
        except ValueError as exc:
            raise PlanningError(f"The {req.system} fabric cannot be built for {nodes} nodes: "
                                f"{exc}") from None  # fmt: skip
        counts = fabric_counts(t)
        switches = counts.leaves + counts.spines + counts.cores
        per_rack, per_src = _pick(self.switches_per_rack, "switches-per-rack")
        kw, kw_src = _pick(self.switch_kw, "switch-kw")
        racks = math.ceil(switches / per_rack)
        load = switches * kw / racks
        where = (f"Network: {switches} switches of the {req.system} fabric "
                 f"(network.rail.superpod, {nodes} nodes)")  # fmt: skip

        node_runs = [r for r in fiber_runs(t, by=lambda d: d.tier) if {r.a, r.b} ==
                     {"server", "leaf"}]  # fmt: skip
        strands = sum(r.strands for r in node_runs)
        draft.fabric_strands = counts.strands
        compute = draft.plan.profile(draft.compute_profile)
        if compute is not None and (n := sum(draft.compute_racks)):
            compute.fibers = _assumed(math.ceil(strands / n), "telecom",
                                      f"{where}: {strands:,} strands from nodes to leaves "
                                      f"over {n} compute racks")  # fmt: skip

        draft.plan.profiles.append(RackProfile(
            "network",
            it_kw=_assumed(load, "telecom", f"{where}; {kw:g} kW a switch, {kw_src}"),
            liquid_fraction=_assumed(0.0, "telecom", f"{where}; air-cooled switches assumed"),
            width_mm=_assumed(600.0, "telecom", f"{where}; 600 mm network rack assumed"),
            depth_mm=_assumed(1200.0, "telecom", f"{where}; 1200 mm network rack assumed"),
            feeds=_assumed(2, "electrical", f"{where}; two power feeds a rack assumed"),
            fibers=_assumed(0, "telecom", f"{where}; counted with the compute racks"),
        ))  # fmt: skip
        row_len, _ = _pick(None, "racks-per-row")
        rows = [Row(_row_names(i), "network",
                    racks=_assumed(min(row_len, racks - i * row_len), "telecom",
                                   f"{where}; {per_rack:g} switches a rack, {per_src}"))
                for i in range(math.ceil(racks / row_len))]  # fmt: skip
        draft.plan.spaces.append(Space(self.space, kind="mda", floor=1, rows=rows))


@dataclass
class Hall(Module):
    """Computer rooms: the compute racks in rows of up to ``racks_per_row``, phase by
    phase, a new hall when one holds ``racks_per_hall``. A space's area is its rows at a
    pitch of the rack's depth and the ``clearance``'s front and rear aisles shared between
    facing rows, each row as long as its racks plus an end aisle at each end, grown by
    ``circulation`` (the MDA by its own default)."""

    racks_per_row: int | None = None
    racks_per_hall: int | None = None
    clearance: str = "generic-cold-aisle"
    circulation: float | None = None
    prefix: str = "DH"

    STAGE = 30

    def apply(self, draft: Draft) -> None:
        per_row, row_src = _pick(self.racks_per_row, "racks-per-row")
        per_hall, hall_src = _pick(self.racks_per_hall, "racks-per-hall")
        per_row, per_hall = int(per_row), int(per_hall)
        halls: list[Space] = []
        used = per_hall  # start a hall at the first rack
        for phase, n in enumerate(draft.compute_racks, 1):
            while n > 0:
                if used >= per_hall:
                    halls.append(Space(f"{self.prefix}-{len(halls) + 1}", kind="computer-room",
                                       floor=1))  # fmt: skip
                    used = 0
                hall = halls[-1]
                k = min(n, per_row, per_hall - used)
                src = (f"Hall: rows of up to {per_row} ({row_src}), halls of up to {per_hall} "
                       f"({hall_src}), phase {phase}")  # fmt: skip
                hall.rows.append(Row(_row_names(len(hall.rows)), draft.compute_profile,
                                     racks=_assumed(k, "owner", src), phase=phase))  # fmt: skip
                used += k
                n -= k
        draft.halls = halls
        draft.plan.spaces[:0] = halls

        c = clearance(self.clearance)
        circ, circ_src = _pick(self.circulation, "hall-circulation-fraction")
        mda, mda_src = _pick(None, "mda-circulation-fraction")
        for s in draft.plan.spaces:
            if s.area_m2 is not None or not s.rows:
                continue
            grow, grow_src = (circ, circ_src) if s.kind == "computer-room" else (mda, mda_src)
            area = self._area(draft, s, c) * (1 + grow)
            s.area_m2 = _assumed(round(area, 1), "architectural",
                                 f"Hall: {len(s.rows)} rows with {c.name} ({self.clearance}, "
                                 f"data/clearances.toml), grown by {grow:g}: "
                                 f"{grow_src}")  # fmt: skip

    @staticmethod
    def _area(draft: Draft, space: Space, c) -> float:
        """Rows at a shared-aisle pitch, as long as the longest row and its end aisles."""
        area = 0.0
        longest = 0.0
        for r in space.rows:
            p = draft.plan.profile(r.profile)
            pitch = p.depth_mm.value + (c.front_mm + c.rear_mm) / 2
            area += pitch
            longest = max(longest, r.racks.value * p.width_mm.value)
        return area * (longest + 2 * c.front_mm) / 1e6


@dataclass
class Power(Module):
    """Electrical: UPS modules of ``ups_module_kw`` at the class's redundancy (none for a
    class without a UPS), power provided to each computer room in blocks of ``block_kw``
    and to other spaces to the next 50 kW, the utility and PUE from the requirement, and an
    electrical room for each of the class's distribution paths, sized at
    ``room_m2_per_mw`` of IT load and scaled by the UPS modules the redundancy adds."""

    block_kw: float | None = None
    ups_module_kw: float | None = None
    room_m2_per_mw: float | None = None

    STAGE = 40

    def apply(self, draft: Draft) -> None:
        req, k, plan = draft.requirement, draft.klass, draft.plan
        b: Basis = plan.basis
        cls_src = f"Power: class {k.label}, {DATA}: {k.source}"
        b.power_redundancy = _assumed(k.ups_redundancy, "electrical", cls_src)
        module, mod_src = _pick(self.ups_module_kw, "ups-module-kw")
        if k.ups:
            b.ups_module_kw = _assumed(module, "electrical", f"Power: {mod_src}")
        b.utility_kw = _given(req.utility_kw, "electrical", "utility_kw")
        pue, pue_src = (req.pue, "Requirement: pue") if req.pue is not None else _pick(
            None, "pue")  # fmt: skip
        b.pue = _given(pue, "mechanical", "pue") if req.pue is not None else _assumed(
            pue, "mechanical", f"Power: {pue_src}")  # fmt: skip

        block, block_src = _pick(self.block_kw, "power-block-kw")
        total = 0.0
        for s in plan.spaces:
            if not s.rows or s.power_kw is not None:
                continue
            it, _ = draft.it_kw(s)
            total += it
            if s.kind == "computer-room":
                s.power_kw = _assumed(_blocks(it, block), "electrical",
                                      f"Power: {it:,.0f} kW of IT at full build in blocks of "
                                      f"{block:g} kW, {block_src}")  # fmt: skip
            else:
                s.power_kw = _assumed(_blocks(it, 50), "electrical",
                                      f"Power: {it:,.0f} kW of IT at full build, to the next "
                                      "50 kW")  # fmt: skip

        rate, rate_src = _pick(self.room_m2_per_mw, "electrical-room-m2-per-mw")
        n = count_modules(total, module, "N")
        scale = count_modules(total, module, k.ups_redundancy) / n if k.ups and n else 1.0
        area = rate * total / 1000 * scale / k.paths
        for path in "AB"[: k.paths]:
            plan.spaces.append(Space(
                f"ELEC-{path}", kind="electrical-room", floor=1,
                area_m2=_assumed(round(area, 1), "electrical",
                                 f"Power: {rate:g} m²/MW ({rate_src}) × {total / 1000:,.2f} MW "
                                 f"× {scale:.2f} for {k.ups_redundancy}, over {k.paths} "
                                 "path(s)"),
            ))  # fmt: skip


@dataclass
class Cooling(Module):
    """Mechanical: cooling redundancy from the class, CDUs of ``cdu_module_kw`` where any
    heat goes to liquid, the liquid ``fluid`` (a row of ``data/capacity.toml``), the air
    and liquid temperature rises, air and liquid cooling
    provided to each space with racks in blocks of ``block_kw``, and a mechanical room for
    each distribution path, sized at ``room_m2_per_mw`` of heat and scaled by the
    redundancy."""

    cdu_module_kw: float | None = None
    block_kw: float | None = None
    air_delta_t_k: float | None = None
    liquid_delta_t_k: float | None = None
    room_m2_per_mw: float | None = None
    fluid: str = "water"

    STAGE = 50

    def apply(self, draft: Draft) -> None:
        k, plan = draft.klass, draft.plan
        b: Basis = plan.basis
        b.cooling_redundancy = _assumed(
            k.cooling_redundancy, "mechanical", f"Cooling: class {k.label}, {DATA}: {k.source}"
        )
        b.liquid_fluid = _assumed(
            self.fluid, "mechanical", f"Cooling: {self.fluid}, a fluid of data/capacity.toml"
        )
        for name, given, slug in (("air_delta_t_k", self.air_delta_t_k, "air-delta-t-k"),
                                  ("liquid_delta_t_k", self.liquid_delta_t_k,
                                   "liquid-delta-t-k")):  # fmt: skip
            v, src = _pick(given, slug)
            setattr(b, name, _assumed(v, "mechanical", f"Cooling: {src}"))

        block, block_src = _pick(self.block_kw, "cooling-block-kw")
        heat = liquid_total = 0.0
        for s in plan.spaces:
            if not s.rows:
                continue
            it, liquid = draft.it_kw(s)
            heat += it
            liquid_total += liquid
            src = f"Cooling: in blocks of {block:g} kW, {block_src}"
            if s.air_cooling_kw is None:
                s.air_cooling_kw = _assumed(_blocks(it - liquid, block), "mechanical", src)
            if s.liquid_cooling_kw is None and liquid > 0:
                s.liquid_cooling_kw = _assumed(_blocks(liquid, block), "mechanical", src)

        cdu, cdu_src = _pick(self.cdu_module_kw, "cdu-module-kw")
        if liquid_total > 0:
            b.cdu_module_kw = _assumed(cdu, "mechanical", f"Cooling: {cdu_src}")
        n = count_modules(heat, block, "N")
        scale = count_modules(heat, block, k.cooling_redundancy) / n if n else 1.0
        rate, rate_src = _pick(self.room_m2_per_mw, "mechanical-room-m2-per-mw")
        area = rate * heat / 1000 * scale / k.paths
        for path in "AB"[: k.paths]:
            plan.spaces.append(Space(
                f"MECH-{path}", kind="mechanical-room", floor=1,
                area_m2=_assumed(round(area, 1), "mechanical",
                                 f"Cooling: {rate:g} m²/MW ({rate_src}) × {heat / 1000:,.2f} MW "
                                 f"× {scale:.2f} for {k.cooling_redundancy}, over {k.paths} "
                                 "path(s)"),
            ))  # fmt: skip


@dataclass
class Support(Module):
    """Support spaces and the floor: the class's entrance rooms of ``entrance_room_m2``
    each, ``support_m2`` of staging, storage and operations, telecommunications rooms of
    ``telecom_room_m2`` for the floor outside the computer rooms (one per 1,000 m², the MDA
    counting as one), and floor 1, as large as the
    requirement's ``floor_area_m2`` or as its spaces grown by ``gross``, rated at the
    requirement's ``floor_load_kn_m2`` or the default."""

    entrance_room_m2: float | None = None
    support_m2: float | None = None
    telecom_room_m2: float | None = None
    gross: float | None = None

    STAGE = 60

    def apply(self, draft: Draft) -> None:
        req, k, plan = draft.requirement, draft.klass, draft.plan
        er, er_src = _pick(self.entrance_room_m2, "entrance-room-m2")
        for i in range(1, k.entrance_rooms + 1):
            plan.spaces.append(Space(
                f"ER-{i}", kind="entrance-room", floor=1,
                area_m2=_assumed(er, "telecom", f"Support: class {k.label} asks for "
                                 f"{k.entrance_rooms} entrance room(s); {er_src}"),
            ))  # fmt: skip
        sup, sup_src = _pick(self.support_m2, "support-m2")
        plan.spaces.append(
            Space(
                "SUPPORT",
                kind="other",
                floor=1,
                area_m2=_assumed(sup, "architectural", f"Support: {sup_src}"),
            )
        )

        gross, gross_src = _pick(self.gross, "gross-fraction")

        def floor_area() -> Parameter:
            if req.floor_area_m2 is not None:
                return _given(req.floor_area_m2, "architectural", "floor_area_m2")
            net = sum(s.area_m2.value for s in plan.spaces if s.area_m2 is not None)
            return _assumed(round(net * (1 + gross), 1), "architectural",
                            f"Support: {net:,.0f} m² of spaces grown by {gross:g}, "
                            f"{gross_src}")  # fmt: skip

        # Telecommunications rooms for the floor outside the computer rooms, by the rule
        # spaces.capacity checks; the MDA and any other distributor count toward them.
        per_room = next(r["value"] for r in data_rows("capacity", "rule")
                        if r["slug"] == "tr-area-m2")  # fmt: skip
        tr, tr_src = _pick(self.telecom_room_m2, "telecom-room-m2")
        for _ in range(2):  # the rooms add area, which can ask for one more
            rooms = sum(s.area_m2.value for s in plan.spaces
                        if s.kind == "computer-room" and s.area_m2 is not None)  # fmt: skip
            served = max(0.0, floor_area().value - rooms)
            needs = max(1, math.ceil(served / per_room - 1e-9))
            has = sum(s.kind in SERVING_KINDS for s in plan.spaces)
            for _ in range(has, needs):
                n = sum(s.kind == "telecommunications-room" for s in plan.spaces) + 1
                plan.spaces.append(Space(
                    f"TR-{n}", kind="telecommunications-room", floor=1,
                    area_m2=_assumed(tr, "telecom", f"Support: {served:,.0f} m² outside "
                                     f"computer rooms at {per_room:g} m² a room (data/"
                                     f"capacity.toml tr-area-m2) asks for {needs}; {tr_src}"),
                ))  # fmt: skip
        area = floor_area()
        if req.floor_load_kn_m2 is not None:
            load = _given(req.floor_load_kn_m2, "structural", "floor_load_kn_m2")
        else:
            v, src = _pick(None, "floor-load-kn-m2")
            load = _assumed(v, "structural", f"Support: {src}")
        plan.floors.append(Floor(1, "Level 1", area_m2=area, load_kn_m2=load))


DEFAULT_MODULES = (Compute, Network, Hall, Power, Cooling, Support)


def compose(requirement: Requirement, modules=None, revision: str = "") -> CapacityPlan:
    """The capacity plan the ``modules`` build for a ``requirement``, run in stage order.
    Without ``modules``, one of each with its defaults; give a module to change its
    settings, such as ``[Hall(racks_per_row=12)]``, and the others are added with theirs."""
    given = list(modules or [])
    kinds = {type(m) for m in given}
    given += [cls() for cls in DEFAULT_MODULES if cls not in kinds]
    draft = Draft(requirement, availability_class(requirement.availability),
                  CapacityPlan(requirement.name, revision))  # fmt: skip
    for m in sorted(given, key=lambda m: m.STAGE):
        m.apply(draft)
    return draft.plan
