"""Planning test fits: a layout generated from a capacity plan, its checks and its drift from
the plan."""

from dataclasses import replace

from ictdesigntools.planning import Hall, Requirement, compose, drift, evaluate, fit_layout, search
from ictdesigntools.spaces.capacity import CapacityPlan, Floor, Parameter, RackProfile, Row, Space

GB200 = Requirement("GB200", system="dgx-gb200", gpus=4608, availability="F3", utility_kw=20000,
                    phases=2)  # fmt: skip


def boxes_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def box(space):
    xs = [x for x, _ in space.outline]
    ys = [y for _, y in space.outline]
    return min(xs), min(ys), max(xs), max(ys)


def test_every_planned_rack_is_placed_in_its_room_by_row_and_phase():
    plan = compose(GB200)
    fit = fit_layout(plan)
    assert len(fit.layout.racks) == sum(r.racks.value for s in plan.spaces for r in s.rows)
    for p in fit.layout.racks:
        assert p.space.holds(p.box)
        assert p.tags[0].startswith("phase-")
        assert p.facility_id.startswith(p.space.name)
    by_group = {}
    for p in fit.layout.racks:
        by_group[p.group.slug] = by_group.get(p.group.slug, 0) + 1
    assert by_group["dh-1-a"] == plan.spaces[0].rows[0].racks.value
    assert not [p for p in fit.problems if p.kind == "drift" and p.severity == "error"]


def test_rooms_do_not_overlap_and_cover_the_floor():
    fit = fit_layout(compose(GB200))
    spaces = fit.layout.spaces
    for i, a in enumerate(spaces):
        assert a.area_m2 > 0, a.name
        for b in spaces[i + 1 :]:
            assert not boxes_overlap(box(a), box(b)), (a.name, b.name)
    assert sum(s.area_m2 for s in spaces) == fit.floor_m2


def test_paths_a_and_b_are_on_opposite_sides():
    fit = fit_layout(compose(GB200))
    north = max(y for _, y in fit.rooms["ELEC-A"].outline)
    south = min(y for _, y in fit.rooms["ELEC-B"].outline)
    hall = fit.rooms["DH-1"].outline
    assert north <= min(y for _, y in hall) and south >= max(y for _, y in hall)


def test_rows_alternate_facing_with_fronts_on_tile_lines_and_aisles_kept():
    fit = fit_layout(compose(GB200))
    assert fit.passes
    kinds = {p.kind for p in fit.problems}
    assert not kinds & {"fit-clearance", "fit-overlap", "fit-grid", "fit-floor", "fit-height"}
    facings = {}
    for p in fit.layout.racks:
        facings.setdefault(p.group.slug, p.facing)
    assert [facings[f"dh-1-{r}"] for r in "abcd"] == ["south", "north", "south", "north"]
    cold = [w for *_, kind, w, _ in fit.layout.aisles() if kind == "cold"]
    assert cold and min(cold) >= 1200


def test_drift_finds_missing_racks_and_rooms_larger_than_planned():
    plan = compose(Requirement("B200", system="dgx-b200", sus=4))
    fit = fit_layout(plan)
    fit.layout.racks.pop()
    found = drift(plan, fit.layout)
    assert any(p.kind == "drift" and p.severity == "error" and "placed" in p.message
               for p in found)  # fmt: skip
    small = replace(plan.spaces[0], area_m2=10)
    plan.spaces[0] = small
    msgs = [p.message for p in drift(plan, fit.layout)]
    assert any("more than the 10 m²" in m for m in msgs)


def test_a_site_too_small_for_the_fit_is_an_error_and_an_assumed_floor_only_a_warning():
    plan = compose(replace(GB200, floor_area_m2=1500))
    fit = fit_layout(plan)
    area = [p for p in fit.problems if p.kind == "area"]
    assert area and area[0].severity == "error"
    plan.floors[0] = Floor(1, area_m2=Parameter(1500, "architectural"), load_kn_m2=12)
    assert all(p.severity == "warning" for p in drift(plan, fit.layout) if p.kind == "area")


def test_a_plan_written_by_hand_fits_too():
    plan = CapacityPlan("Hand", profiles=[RackProfile("ai", it_kw=40, weight_kg=800)],
                        floors=[Floor(1, load_kn_m2=12)],
                        spaces=[Space("Hall", rows=[Row("A", "ai", racks=6),
                                                    Row("B", "ai", racks=6)]),
                                Space("Office", kind="other", area_m2=40)])  # fmt: skip
    fit = fit_layout(plan)
    assert len(fit.layout.racks) == 12 and fit.passes
    assert set(fit.rooms) == {"Hall", "Office"}


def test_heavy_racks_overload_the_floor():
    plan = compose(Requirement("B200", system="dgx-b200", sus=1))
    plan.profiles[0].weight_kg = Parameter(3000, "owner")
    fit = fit_layout(plan)
    assert "fit-load" in {p.kind for p in fit.problems} and not fit.passes


def test_sweeps_and_searches_can_test_fit_each_option():
    site = Requirement("Site", system="dgx-gb200", sus=1, utility_kw=40000, floor_area_m2=3000)
    plain = evaluate(site, {"sus": 4})
    fitted = evaluate(site, {"sus": 4}, fit=True)
    assert plain.fit is None and fitted.fit is not None
    assert fitted.scores["fit_floor_m2"] == fitted.fit.floor_m2
    assert plain.scores["fit_floor_m2"] == plain.scores["floor_m2"]
    best = search(site, "sus", range(1, 17), largest=True, fit=True)
    assert best is not None and best.fit.floor_m2 <= 3000
    assert search(site, "sus", range(1, 17), largest=True).settings["sus"] >= best.settings["sus"]


def test_halls_split_by_the_hall_module_fit_side_by_side():
    plan = compose(Requirement("B200", system="dgx-b200", sus=8),
                   [Hall(racks_per_row=10, racks_per_hall=30)])  # fmt: skip
    fit = fit_layout(plan)
    halls = [fit.rooms[n] for n in ("DH-1", "DH-2", "DH-3")]
    xs = [min(x for x, _ in h.outline) for h in halls]
    assert xs == sorted(xs) and len(set(xs)) == 3
