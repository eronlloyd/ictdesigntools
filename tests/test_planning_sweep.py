"""Planning sweeps: options over ranges of settings, scores, the Pareto front, ranking,
tables and the bisection search."""

import pytest

from ictdesigntools.planning import (
    OBJECTIVES,
    Hall,
    PlanningError,
    Requirement,
    evaluate,
    pareto,
    rank,
    search,
    sweep,
    table,
)
from ictdesigntools.planning.sweep import csv

NEED = Requirement("B200", system="dgx-b200", sus=4, utility_kw=3000)


def test_every_combination_in_order_with_its_settings_and_scores():
    options = sweep(NEED, {"availability": ["F2", "F4"], "Hall.racks_per_row": [8, 16]})
    assert [o.settings for o in options] == [
        {"availability": "F2", "Hall.racks_per_row": 8},
        {"availability": "F2", "Hall.racks_per_row": 16},
        {"availability": "F4", "Hall.racks_per_row": 8},
        {"availability": "F4", "Hall.racks_per_row": 16},
    ]
    assert all(set(o.scores) == set(OBJECTIVES) for o in options)
    f2, f4 = options[0], options[2]
    assert f4.scores["ups_modules"] > f2.scores["ups_modules"]
    assert f4.scores["floor_m2"] > f2.scores["floor_m2"]
    # the setting reached the module: longer rows, fewer of them, less white space
    rows = [len(o.plan.spaces[0].rows) for o in options[:2]]
    assert rows == [4, 2]


def test_module_settings_apply_to_the_modules_given():
    o = evaluate(NEED, {"Hall.racks_per_hall": 10}, modules=[Hall(racks_per_row=5)])
    halls = [s for s in o.plan.spaces if s.kind == "computer-room"]
    assert len(halls) == 4 and all(len(h.rows) == 2 for h in halls[:3])
    assert o.scores["halls"] == 4


def test_misspelled_settings_and_objectives_are_errors():
    with pytest.raises(PlanningError, match="Requirement"):
        evaluate(NEED, {"gpu": 8})
    with pytest.raises(PlanningError, match="Module setting"):
        evaluate(NEED, {"Hall.rows": 8})
    with pytest.raises(PlanningError, match="Module setting"):
        evaluate(NEED, {"Plumbing.pipe_mm": 8})
    with pytest.raises(PlanningError, match="objective"):
        sweep(NEED, {"phases": [1]}, objectives=["cost"])


def test_an_option_that_cannot_be_composed_or_fails_its_checks_is_infeasible():
    o = evaluate(NEED, {"utility_kw": 1000})
    assert not o.feasible
    assert "power" in [p.kind for p in o.problems]
    bad = evaluate(Requirement("x", system="dgx-gb300", gpus=72), {})
    assert not bad.feasible and "it_kw" in bad.error and bad.plan is None
    assert not evaluate(NEED, {"floor_area_m2": 100}).feasible  # spaces over the floor


def test_pareto_keeps_options_no_other_beats_and_rank_orders_them():
    options = sweep(NEED, {"availability": ["F2", "F3", "F4"], "utility_kw": [1000, 3000]})
    front = pareto(options, ["floor_m2", "ups_modules"])
    assert front and all(o.feasible for o in front)
    assert all(o.settings["availability"] != "F4" for o in front)
    for o in options:
        if o.feasible and o not in front:
            assert any(p.scores["floor_m2"] <= o.scores["floor_m2"]
                       and p.scores["ups_modules"] <= o.scores["ups_modules"]
                       for p in front)  # fmt: skip
    ranked = rank(options, {"floor_m2": 1, "ups_modules": 1})
    assert len(ranked) == sum(o.feasible for o in options)
    assert ranked[-1].settings["availability"] == "F4"


def test_stranded_capacity_at_a_phase():
    need = Requirement("B200", system="dgx-b200", sus=4, phases=2)
    full, first = evaluate(need), evaluate(need, phase=1)
    assert first.scores["stranded_power_kw"] > full.scores["stranded_power_kw"]
    assert first.scores["stranded_cooling_kw"] > full.scores["stranded_cooling_kw"]


def test_table_and_csv():
    options = sweep(NEED, {"utility_kw": [1000, 3000]}, objectives=["floor_m2"])
    rows = table(options)
    assert list(rows[0]) == ["utility_kw", "feasible", "floor_m2", "problems"]
    assert rows[0]["feasible"] is False and "Facility" in rows[0]["problems"]
    text = csv(options)
    assert text.splitlines()[0] == "utility_kw,feasible,floor_m2,problems"
    assert len(text.splitlines()) == 3


def test_search_finds_the_edge_of_what_fits():
    assert search(NEED, "utility_kw", range(1000, 4001, 100)).settings == {"utility_kw": 2600}
    assert search(NEED, "utility_kw", [100, 200]) is None
    site = Requirement("x", system="dgx-gb200", sus=1, utility_kw=10000, floor_area_m2=3000)
    best = search(site, "sus", range(1, 17), largest=True)
    assert best.settings == {"sus": 7}
    assert not evaluate(site, {"sus": 8}).feasible
    assert search(site, "sus", [], largest=True) is None
