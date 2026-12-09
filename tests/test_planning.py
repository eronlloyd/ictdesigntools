"""Planning: availability classes, compute systems, requirements and the modules that compose a
capacity plan from them."""

import itertools

import pytest

from ictdesigntools.planning import (
    CLASSES,
    Compute,
    Hall,
    Network,
    PlanningError,
    Power,
    Requirement,
    availability_class,
    availability_classes,
    compose,
    default,
    system,
)
from ictdesigntools.planning.reference import defaults, systems
from ictdesigntools.spaces.capacity import REDUNDANCY, register, report

GB200 = {"system": "dgx-gb200", "gpus": 4608, "utility_kw": 20000}


def test_every_class_from_f0_to_f4_with_redundancy_that_never_drops():
    found = availability_classes()
    assert tuple(found) == CLASSES
    order = {r: i for i, r in enumerate(REDUNDANCY)}
    for a, b in itertools.pairwise(CLASSES):
        ca, cb = found[a], found[b]
        for key in ("ups_redundancy", "generator_redundancy", "cooling_redundancy"):
            assert order[getattr(cb, key)] >= order[getattr(ca, key)], (a, b, key)
        assert cb.paths >= ca.paths and cb.fuel_hours >= ca.fuel_hours
    assert not found["F0"].ups and not found["F0"].generator
    assert found["F4"].ups_redundancy == "2N" and found["F4"].entrance_rooms == 2
    assert not any(c.verified for c in found.values())  # until checked against BICSI 002


def test_class_labels_and_errors():
    assert availability_class("f3") == availability_class("3") == availability_class("F3")
    assert availability_class("F3").label == "F3"
    with pytest.raises(PlanningError, match="F0"):
        availability_class("F5")


def test_systems_cover_superpods_and_give_a_rack_load():
    from ictdesigntools.network.rail import superpods

    assert set(systems()) <= set(superpods())
    for s in systems().values():
        assert (s.rack_kw is None) != (s.node_kw is None), s.slug
        assert 0 <= s.liquid_fraction <= 1
    assert system("dgx-gb200").rack_kw == 120
    with pytest.raises(PlanningError, match="it_kw"):
        system("dgx-gb300")


def test_defaults_have_values_and_sources():
    for d in defaults().values():
        assert d.value >= 0 and d.source.startswith("Planning default"), d.slug
    with pytest.raises(KeyError):
        default("nothing")


def test_a_requirement_asks_for_one_amount_of_a_known_system():
    assert Requirement("x", system="dgx-b200", sus=2).node_count() == 64
    assert Requirement("x", system="dgx-b200", gpus=100).node_count() == 13
    assert Requirement("x", system="dgx-b200", nodes=5).node_count() == 5
    with pytest.raises(PlanningError, match="one of"):
        Requirement("x", gpus=8, nodes=1)
    with pytest.raises(PlanningError, match="one of"):
        Requirement("x")
    with pytest.raises(PlanningError, match="superpods"):
        Requirement("x", system="tpu", gpus=8)
    with pytest.raises(PlanningError, match="phases"):
        Requirement("x", gpus=8, phases=0)
    with pytest.raises(PlanningError, match="Availability"):
        Requirement("x", gpus=8, availability="Tier III")


def test_compose_a_gb200_hall_that_passes_its_checks():
    plan = compose(Requirement("GB200", availability="F3", **GB200))
    r = report(plan)
    assert r.problems == ()
    compute = plan.profile("dgx-gb200")
    assert compute.it_kw.value == 120 and compute.liquid_fraction.value == 0.85
    assert compute.fibers.value > 0
    hall = plan.spaces[0]
    assert hall.kind == "computer-room"
    assert sum(row.racks.value for row in hall.rows) == 64  # 1,152 nodes, 18 a rack
    assert all(row.racks.value <= 18 for row in hall.rows)
    assert hall.power_kw.value % 2500 == 0 and hall.power_kw.value >= 64 * 120
    assert plan.basis.power_redundancy.value == "N+1"
    assert [s.name for s in plan.spaces if s.kind == "electrical-room"] == ["ELEC-A", "ELEC-B"]
    assert r.ups_modules is not None and r.cdu_modules is not None


def test_every_parameter_the_modules_set_is_open_and_says_where_it_came_from():
    plan = compose(Requirement("GB200", **GB200))
    params = list(plan.parameters())
    assert params
    for path, p in params:
        assert p.status in ("assumed", "proposed"), path
        assert p.source.strip(), path
        assert p.owner, path
    assert dict(params)["basis.utility_kw"].status == "proposed"  # the requirement's own
    assert register(plan, owner="electrical")


def test_phases_split_racks_into_rows_that_never_mix_phases():
    plan = compose(Requirement("B200", system="dgx-b200", sus=4, phases=3))
    rows = [row for s in plan.spaces if s.kind == "computer-room" for row in s.rows]
    assert sum(row.racks.value for row in rows) == 32
    by_phase = {}
    for row in rows:
        by_phase[row.phase] = by_phase.get(row.phase, 0) + row.racks.value
    assert by_phase == {1: 11, 2: 11, 3: 10}
    assert report(plan, phase=1).racks < report(plan).racks


def test_a_new_hall_when_one_is_full():
    plan = compose(Requirement("B200", system="dgx-b200", sus=8),
                   [Hall(racks_per_row=10, racks_per_hall=30)])  # fmt: skip
    halls = [s for s in plan.spaces if s.kind == "computer-room"]
    assert [h.name for h in halls] == ["DH-1", "DH-2", "DH-3"]
    assert [sum(r.racks.value for r in h.rows) for h in halls] == [30, 30, 4]
    assert all(h.area_m2.value > 0 for h in halls)


def test_class_f0_has_no_ups_and_f4_doubles_it():
    f0 = compose(Requirement("x", system="dgx-b200", sus=1, availability="F0"))
    assert f0.basis.ups_module_kw is None
    assert [s.name for s in f0.spaces if s.kind == "electrical-room"] == ["ELEC-A"]
    f4 = report(compose(Requirement("x", system="dgx-b200", sus=1, availability="F4")))
    f1 = report(compose(Requirement("x", system="dgx-b200", sus=1, availability="F1")))
    assert f4.ups_modules == 2 * f1.ups_modules
    assert sum(s.kind == "entrance-room" for s in f4.plan.spaces) == 2


def test_modules_take_their_own_settings():
    plan = compose(Requirement("x", system="dgx-gb300", gpus=720),
                   [Compute(it_kw=135, liquid_fraction=0.9, weight_kg=1500),
                    Network(switches_per_rack=4), Power(block_kw=1000)])  # fmt: skip
    p = plan.profile("dgx-gb300")
    assert (p.it_kw.value, p.liquid_fraction.value, p.weight_kg.value) == (135, 0.9, 1500)
    assert "set on Compute" in p.it_kw.source
    assert plan.spaces[0].power_kw.value == 2000  # 10 racks × 135 kW in 1 MW blocks
    with pytest.raises(PlanningError, match="it_kw"):
        compose(Requirement("x", system="dgx-gb300", gpus=720))


def test_the_site_limits_are_checked():
    plan = compose(Requirement("GB200", system="dgx-gb200", gpus=4608, utility_kw=5000,
                               floor_area_m2=500))  # fmt: skip
    r = report(plan)
    assert "power" in [p.kind for p in r.problems]  # facility over the utility
    assert plan.floors[0].area_m2.value == 500
