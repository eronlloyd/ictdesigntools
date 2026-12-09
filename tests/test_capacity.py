"""Capacity plans: parameters, loads, checks, discipline views, the register and revisions."""

from pathlib import Path

import pytest

from ictdesigntools.spaces.capacity import (
    CFM_PER_M3_S,
    DISCIPLINES,
    Basis,
    CapacityPlan,
    Floor,
    Parameter,
    RackProfile,
    Row,
    Space,
    diff,
    fluid,
    modules,
    register,
    report,
    view,
)

EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "capacity"


def hall(**basis) -> CapacityPlan:
    plan = CapacityPlan("T", basis=Basis(**basis))
    plan.profiles += [RackProfile("ai", it_kw=100, liquid_fraction=0.8, weight_kg=1200),
                      RackProfile("net", it_kw=10, weight_kg=600, fibers=288)]  # fmt: skip
    plan.floors.append(Floor(1, area_m2=1500, load_kn_m2=20))
    plan.spaces.append(Space("DH", floor=1, area_m2=500, power_kw=1000, air_cooling_kw=300,
                             liquid_cooling_kw=800,
                             rows=[Row("A", "ai", racks=4), Row("B", "ai", racks=4, phase=2),
                                   Row("N", "net", racks=2)]))  # fmt: skip
    plan.spaces.append(Space("TR-1", "telecommunications-room", floor=1))
    return plan


def kinds(plan, phase=None):
    return [p.kind for p in report(plan, phase).problems]


def test_bare_values_become_assumed_parameters_owned_by_their_discipline():
    b = Basis(utility_kw=5000, pue={"value": 1.3, "status": "proposed", "source": "BOD"})
    assert b.utility_kw == Parameter(5000, "electrical")
    assert b.pue == Parameter(1.3, "mechanical", "proposed", "BOD")
    assert Basis(utility_kw=Parameter(1, "owner")).utility_kw.owner == "owner"
    assert RackProfile("x").fibers.owner == "telecom"
    with pytest.raises(ValueError, match="Owner"):
        Parameter(1, "civil")
    with pytest.raises(ValueError, match="Status"):
        Parameter(1, status="final")
    with pytest.raises(ValueError, match="not colour"):
        Basis(pue={"value": 1.2, "colour": "red"})
    with pytest.raises(ValueError, match="redundancy"):
        Basis(power_redundancy="3N")
    with pytest.raises(ValueError, match="liquid_fraction"):
        RackProfile("x", liquid_fraction=1.5)
    with pytest.raises(ValueError, match="kind"):
        Space("X", kind="garage")


def test_modules_by_redundancy():
    assert [modules(2600, 1250, r) for r in ("N", "N+1", "N+2", "2N", "2N+1")] == [3, 4, 5, 6, 7]
    assert modules(2500, 1250) == 2
    assert modules(0, 1250, "N+1") == 1
    with pytest.raises(ValueError):
        modules(1, 1, "3N")


def test_loads_by_row_space_and_building_and_by_phase():
    plan = hall(pue=1.25, ups_module_kw=500, power_redundancy="N+1", cdu_module_kw=400,
                cooling_redundancy="N+1")  # fmt: skip
    r = report(plan)
    assert r.racks == 10 and r.it_kw == 820
    assert r.liquid_kw == pytest.approx(640) and r.air_kw == pytest.approx(180)
    assert r.facility_kw == 1025
    assert (r.ups_modules, r.cdu_modules) == (3, 3)
    a = r.rows[0]
    assert (a.length_m, a.kw_per_m) == (2.4, pytest.approx(166.67, abs=0.01))
    assert a.kw_per_ft == pytest.approx(a.kw_per_m * 0.3048)
    assert a.rack_load_kn_m2 == pytest.approx(1200 * 9.80665 / 1000 / 0.72)
    dh = r.spaces[0]
    assert (dh.racks, dh.fibers, dh.feeds, dh.weight_kg) == (10, 576, 20, 10_800)
    assert dh.footprint_m2 == pytest.approx(7.2)
    one = report(plan, phase=1)
    assert (one.racks, one.it_kw, one.phase) == (6, 420, 1)
    assert r.passes and not r.problems


def test_flows_follow_the_sensible_heat_equation():
    r = report(hall(air_delta_t_k=20 / 1.8, liquid_delta_t_k=10))
    # CFM = 3.16 × W / ΔT°F, the rule of thumb from 1.08 × CFM × ΔT°F
    assert r.airflow_cfm == pytest.approx(3.16 * r.air_kw * 1000 / 20, rel=0.005)
    assert r.airflow_m3_s * CFM_PER_M3_S == r.airflow_cfm
    density, cp = fluid("water")
    assert r.liquid_l_min == pytest.approx(r.liquid_kw / (density * cp * 10) * 60_000)
    assert r.liquid_l_min == pytest.approx(640 * 1.435, rel=0.01)  # about 1.43 L/min per kW
    assert report(hall()).airflow_m3_s is None
    with pytest.raises(KeyError):
        fluid("pg25")


def test_capacity_checks():
    plan = hall(utility_kw=900, pue=1.2, max_row_kw_per_m=100)
    dh = plan.spaces[0]
    dh.power_kw, dh.air_cooling_kw, dh.liquid_cooling_kw, dh.area_m2 = (
        Parameter(800),
        Parameter(100),
        Parameter(500),
        Parameter(5),
    )
    found = report(plan).problems
    errors = sorted({p.kind for p in found if not p.warning})
    assert errors == ["area", "cooling", "density", "power"]
    assert sum(p.kind == "power" for p in found) == 2  # the space and the utility
    assert sum(p.kind == "density" for p in found) == 2  # rows A and B, not N
    utility = next(p for p in found if "Facility" in p.message)
    assert utility.refs == ("basis.utility_kw", "basis.pue") and not utility.warning
    assert "kW/ft" in next(p for p in found if p.kind == "density").message


def test_structure_checks_the_space_rating_before_the_floor():
    plan = hall()
    plan.floors[0].load_kn_m2 = Parameter(12, "structural")
    found = [p for p in report(plan).problems if p.kind == "structure"]
    assert len(found) == 2 and found[0].refs == ("spaces.DH.rows.A", "floors.1.load_kn_m2")
    plan.spaces[0].load_kn_m2 = Parameter(20, "structural")
    assert "structure" not in kinds(plan)


def test_references_telecom_rooms_and_sources():
    plan = hall()
    plan.spaces[0].rows.append(Row("X", "nope"))
    plan.spaces.append(Space("Office", "work-area", floor=3))
    plan.floors.append(Floor(2, area_m2=2500))
    plan.basis.utility_kw = Parameter(9000, "electrical", "confirmed")
    r = report(plan)
    assert [p.kind for p in r.problems if not p.warning] == ["reference", "reference"]
    assert {p.kind for p in r.problems if p.warning} == {"telecom", "unsourced"}
    # floor 1: 1,500 m² less the 500 m² computer room is served by its one TR
    assert r.telecom_rooms == {1: (1, 1), 2: (0, 3)}
    assert r.passes is False


def test_load_a_plan_from_toml(tmp_path):
    plan = CapacityPlan.load(EXAMPLES / "dc1-rev-a.toml")
    assert (plan.name, plan.revision, len(plan.spaces)) == ("DC-1", "A", 4)
    assert plan.basis.utility_kw.status == "confirmed"
    assert plan.basis.max_row_kw_per_m.owner == "owner"
    assert plan.spaces[0].rows[2].phase == 2
    with pytest.raises(ValueError, match="schema"):
        CapacityPlan.loads('schema = "other/1"')
    with pytest.raises(ValueError, match="Unknown plan keys: site"):
        CapacityPlan.loads('name = "x"\nsite = "y"')
    with pytest.raises(ValueError, match="space DH, row 1: unknown key rack"):
        CapacityPlan.loads('[[spaces]]\nname = "DH"\n[[spaces.rows]]\nname = "A"\n'
                           'profile = "p"\nrack = 2')  # fmt: skip
    with pytest.raises(ValueError, match="profile 1"):
        CapacityPlan.loads("[[profiles]]\nit_kw = 3")


def test_example_revisions_close_and_differ():
    a = CapacityPlan.load(EXAMPLES / "dc1-rev-a.toml")
    b = CapacityPlan.load(EXAMPLES / "dc1-rev-b.toml")
    assert {"structure", "telecom"} <= set(kinds(a))
    assert kinds(b) == []
    changes = {c.path: c for c in diff(a, b)}
    assert list(changes) == ["basis.pue", "floors.1.load_kn_m2", "spaces.TR-2B.area_m2"]
    assert str(changes["basis.pue"]) == "basis.pue: 1.25 → 1.3 (proposed)"
    assert changes["floors.1.load_kn_m2"].owner == "structural"
    assert str(changes["spaces.TR-2B.area_m2"]).endswith("added, 12 (assumed)")
    assert str(diff(b, a)[-1]) == "spaces.TR-2B.area_m2: removed (was 12)"


def test_diff_reports_a_status_change():
    a, b = hall(pue=1.3), hall(pue={"value": 1.3, "status": "confirmed", "source": "M-1"})
    assert [str(c) for c in diff(a, b)] == ["basis.pue: status, source changed (confirmed)"]


def test_register_by_owner_and_status():
    plan = CapacityPlan.load(EXAMPLES / "dc1-rev-b.toml")
    every = register(plan)
    assert len(every) == len(list(plan.parameters()))
    assert {p.owner for _, p in every} <= set(DISCIPLINES)
    confirmed = [path for path, _ in register(plan, status="confirmed")]
    assert confirmed == ["basis.utility_kw", "basis.power_redundancy", "floors.1.load_kn_m2"]
    assert all(p.owner == "telecom" for _, p in register(plan, "telecom"))


def test_every_discipline_has_a_view_with_its_basis():
    r = report(CapacityPlan.load(EXAMPLES / "dc1-rev-b.toml"))
    for discipline in DISCIPLINES:
        lines = view(r, discipline)
        assert lines and all(line.basis for line in lines), discipline
    electrical = {line.quantity: line for line in view(r, "electrical")}
    assert electrical["UPS modules of 1250 kW (2N)"].value == 8
    assert str(electrical["Utility capacity"]) == "Utility capacity: 12,000 kW"
    assert not any("ER-1" in q for q in electrical)  # spaces without racks are left out
    telecom = {line.quantity: line.value for line in view(r, "telecom")}
    assert telecom["Floor 2 telecommunications rooms (has / needs)"] == "2 / 2"
    with pytest.raises(ValueError):
        view(r, "civil")
