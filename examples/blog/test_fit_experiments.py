"""Algorithmic data hall test fitting, Part 1: the planning tool stress tested on synthetic
cases that grow in size and complexity, for the research post of that name.

Each iteration composes a synthetic requirement (or a hand-written plan), reports it, test
fits it, draws the review set, builds the graphs and runs N−1, timing every step. It then
checks invariants the package must hold whatever the case (the *tool* checks), and grades the
plan the way a design team would read it (the *design* grade):

    uv run python examples/blog/test_fit_experiments.py [output folder]

writes ``results.json`` and, per iteration, its review set as SVG and as one PDF
(``review.pdf``), PNGs of its test fit and single line, its plan file and its power graph.
``drawings()`` and ``pdfs()`` give the charts, floor plans and review PDFs the post shows;
``scripts/docs_images.py`` writes them into the docs. Timings vary from run to run; nothing
the post draws depends on them.
"""

import functools
import json
import sys
import time
import traceback
from dataclasses import dataclass, field, replace
from pathlib import Path

from ictdesigntools.draw import Drawing, svg_file
from ictdesigntools.draw.chart import Axis, BarChart, Series
from ictdesigntools.planning import (
    Hall,
    Requirement,
    compose,
    fit_layout,
    n_minus_1,
    power_graph,
    review_set,
    search,
    single_points_of_failure,
    space_graph,
)
from ictdesigntools.planning.graphs import cooling_graph, disjoint_paths, network_graph
from ictdesigntools.planning.reference import availability_class
from ictdesigntools.planning.review import plan_view, power_single_line
from ictdesigntools.spaces.capacity import (
    CapacityPlan,
    Floor,
    Parameter,
    RackProfile,
    Row,
    Space,
    register,
    report,
)

# --- the iterations ---------------------------------------------------------------------------


@dataclass
class Case:
    key: str
    title: str
    why: str
    requirement: Requirement | None = None
    modules: list = field(default_factory=list)
    plan: CapacityPlan | None = None  # a hand-written plan in place of a requirement
    search: tuple | None = None  # (key, values, largest) to find the edge first
    limit: bool = False  # a case past what the package models: it must refuse it clearly


def hand_plan() -> CapacityPlan:
    """A mixed hall written by hand, not composed: air-cooled enterprise rows beside a liquid
    GPU pod, two phases, a tight floor and a hall power that the second phase overruns."""
    return CapacityPlan(
        name="Hand-written mixed hall",
        basis=__import__("ictdesigntools.spaces.capacity", fromlist=["Basis"]).Basis(
            utility_kw=4000, pue=1.4, power_redundancy="N+1", ups_module_kw=500,
            cooling_redundancy="N+1", cdu_module_kw=800, air_delta_t_k=11, liquid_delta_t_k=10,
        ),
        profiles=[
            RackProfile("enterprise", it_kw=8, weight_kg=700, fibers=24),
            RackProfile("gpu", it_kw=45, liquid_fraction=0.7, weight_kg=1300, fibers=96),
        ],
        floors=[Floor(1, area_m2=Parameter(900, status="confirmed", source="Site survey"),
                      load_kn_m2=12)],
        spaces=[
            Space("DH-1", floor=1, area_m2=260, power_kw=900, air_cooling_kw=900,
                  liquid_cooling_kw=600, rows=[
                      Row("A", "enterprise", racks=14), Row("B", "enterprise", racks=14),
                      Row("C", "gpu", racks=8), Row("D", "gpu", racks=8, phase=2)]),
            Space("MDA-1", kind="mda", floor=1, area_m2=40, power_kw=60, air_cooling_kw=60,
                  rows=[Row("M", "enterprise", racks=4)]),
            Space("ER-1", kind="entrance-room", floor=1, area_m2=20),
            Space("ELEC-A", kind="electrical-room", floor=1, area_m2=120),
            Space("ELEC-B", kind="electrical-room", floor=1, area_m2=120),
            Space("MECH-A", kind="mechanical-room", floor=1, area_m2=80),
        ],
    )  # fmt: skip


CASES = [
    Case(
        "I1",
        "One B200 SU, F1, air",
        "The smallest useful case: one scalable unit of air-cooled B200, one path, N UPS.",
        Requirement("I1 B200 1 SU F1", system="dgx-b200", sus=1, availability="F1"),
    ),
    Case(
        "I2",
        "Two H100 SUs, F2",
        "Two SUs of the densest air-cooled system, N+1 on one path.",
        Requirement("I2 H100 2 SU F2", system="dgx-h100", sus=2, availability="F2"),
    ),
    Case(
        "I3",
        "Four B200 SUs, F3",
        "The first two-path case: concurrently maintainable, A and B rooms, two entrance rooms.",
        Requirement("I3 B200 4 SU F3", system="dgx-b200", sus=4, availability="F3"),
    ),
    Case(
        "I4",
        "1,152 GB200 GPUs, F3, liquid",
        "Liquid cooling enters: 85 % of heat to CDUs, 120 kW racks.",
        Requirement("I4 GB200 1152 F3", system="dgx-gb200", gpus=1152, availability="F3"),
    ),
    Case(
        "I5",
        "4,608 GB200 GPUs, F3, 2 phases",
        "The reference study: two phases on a 20 MW utility.",
        Requirement(
            "I5 GB200 4608 F3",
            system="dgx-gb200",
            gpus=4608,
            availability="F3",
            utility_kw=20000,
            phases=2,
        ),
    ),
    Case(
        "I6",
        "4,608 GB200 GPUs, F4, 2 phases",
        "The same load at fault tolerant: 2N, two entrance rooms.",
        Requirement(
            "I6 GB200 4608 F4",
            system="dgx-gb200",
            gpus=4608,
            availability="F4",
            utility_kw=20000,
            phases=2,
        ),
    ),
    Case(
        "I7",
        "9,216 GB200 GPUs, F3, 3 phases, 2 halls",
        "Twice the load, hall size capped at 72 racks so it splits into halls, three phases.",
        Requirement(
            "I7 GB200 9216 F3",
            system="dgx-gb200",
            gpus=9216,
            availability="F3",
            utility_kw=40000,
            phases=3,
        ),
        [Hall(racks_per_hall=72)],
    ),
    Case(
        "I8",
        "9,216 GB200 GPUs, F4, 4 phases, 3 halls",
        "The largest the GB200 reference "
        "fabric builds (16 SUs) at 2N, in halls of at most 48 racks and rows of 10, four "
        "phases.",
        Requirement(
            "I8 GB200 9216 F4",
            system="dgx-gb200",
            gpus=9216,
            availability="F4",
            utility_kw=45000,
            phases=4,
        ),
        [Hall(racks_per_hall=48, racks_per_row=10)],
    ),
    Case(
        "I9",
        "Tight site: most GB200 SUs on 10 MW and 3,000 m²",
        "A fixed site: search the "
        "largest SU count that composes, test fits and stays inside the floor.",
        Requirement(
            "I9 GB200 site",
            system="dgx-gb200",
            sus=1,
            availability="F3",
            utility_kw=10000,
            floor_area_m2=Parameter(3000, status="confirmed", source="Site survey"),
        ),
        search=("sus", range(1, 17), True),
    ),
    Case(
        "I10",
        "Hand-written mixed hall",
        "Not composed: a plan written by hand with air and "
        "liquid rows, a confirmed floor and a second phase that overruns the hall.",
        plan=hand_plan(),
    ),
    Case(
        "I11",
        "18,432 GB200 GPUs: past the reference fabric",
        "Twice the largest GB200 "
        "SuperPOD the fabric data describes. The package should refuse it with a reason, not "
        "crash or return a wrong plan.",
        Requirement(
            "I11 GB200 18432 F3",
            system="dgx-gb200",
            gpus=18432,
            availability="F3",
            utility_kw=90000,
            phases=4,
        ),
        limit=True,
    ),
]

# --- grading ------------------------------------------------------------------------------------

LETTERS = [(3.5, "A"), (2.75, "B"), (2.0, "C"), (1.25, "D"), (0.0, "F")]

# Each criterion scores 0 to 4. Weights sum to 1.
CRITERIA = {
    "feasibility": (0.20, "Plan checks: no errors; fewer warnings is better"),
    "fit": (0.15, "Test fit passes, with little drift from the plan's areas"),
    "resilience": (0.25, "Power paths, SPOFs and N−1 against what the class promises"),
    "space": (0.15, "Fitted floor per MW of IT"),
    "utilization": (0.10, "Power and cooling stranded at full build-out"),
    "confidence": (0.15, "Share of parameters confirmed, and class data verified"),
}


def letter(score: float) -> str:
    return next(name for floor, name in LETTERS if score >= floor)


def grade(m: dict) -> dict:
    """Score a measured iteration on each criterion, 0 to 4, with the reason."""
    out = {}
    e, w = m["errors"], m["warnings"]
    out["feasibility"] = (
        (0, f"{e} error(s)")
        if e
        else ((4 if w == 0 else 3 if w <= 3 else 2), f"no errors, {w} warning(s)")
    )
    if not m.get("fit_passes"):
        out["fit"] = (0, "test fit fails")
    else:
        d = m["drift_warnings"]
        out["fit"] = (4 if d == 0 else 3 if d <= 2 else 2, f"passes, {d} drift warning(s)")
    # resilience: what the class promises
    k = m["class"]
    paths, spofs, n1 = m["paths"], m["spofs"], m["n1_failures"]
    if k in ("F0", "F1"):
        s = 4 if (k == "F0" or m["ups_modules"]) else 2
        why = f"{k} promises no redundancy; {len(spofs)} SPOF(s), {n1} N−1 failure(s) expected"
    elif k == "F2":
        mod_fail = m["n1_ups_module_failures"]
        s = 4 if mod_fail == 0 else 1
        why = (
            f"F2 promises N+1 components on one path: {mod_fail} UPS module failure(s) not carried"
        )
    elif k == "F3":
        s = 4 if (not spofs and paths >= 2 and n1 == 0) else 2 if not spofs and paths >= 2 else 0
        why = (
            f"F3 promises concurrent maintainability: {paths} path(s), {len(spofs)} SPOF(s), "
            f"{n1} N−1 failure(s) not carried"
        )
    else:
        s = 4 if (not spofs and paths >= 2 and n1 == 0) else 1
        why = f"F4 promises fault tolerance: {len(spofs)} SPOF(s), {n1} N−1 failure(s)"
    out["resilience"] = (s, why)
    mpm = m["fit_m2_per_mw"]
    s = 4 if mpm <= 250 else 3 if mpm <= 400 else 2 if mpm <= 600 else 1 if mpm <= 1000 else 0
    out["space"] = (s, f"{mpm:,.0f} m² of fitted floor per MW of IT")
    st = max(m["stranded_power_pct"], m["stranded_cooling_pct"])
    s = 4 if st <= 10 else 3 if st <= 20 else 2 if st <= 35 else 1 if st <= 50 else 0
    out["utilization"] = (
        s,
        f"{m['stranded_power_pct']:.0f} % power and "
        f"{m['stranded_cooling_pct']:.0f} % cooling stranded",
    )
    c = m["confirmed_pct"]
    s = 4 if c >= 80 else 3 if c >= 50 else 2 if c >= 20 else 1 if c > 0 else 0
    if not m["class_verified"]:
        s = min(s, 1)
    out["confidence"] = (
        s,
        f"{c:.0f} % of {m['parameters']} parameters confirmed; class data "
        f"{'verified' if m['class_verified'] else 'unverified'}",
    )
    total = sum(CRITERIA[k][0] * v[0] for k, v in out.items())
    return {
        "criteria": {k: {"score": v[0], "why": v[1]} for k, v in out.items()},
        "score": round(total, 2),
        "letter": letter(total),
    }


# --- the tool checks ------------------------------------------------------------------------


def tool_checks(c: Case, plan: CapacityPlan, r, fit, g, m: dict) -> list[tuple[str, bool, str]]:
    """Invariants the package must hold for any case; each (name, ok, detail)."""
    out = []

    def check(name, ok, detail=""):
        out.append((name, bool(ok), detail))

    req = c.requirement
    if req is not None and c.plan is None:
        want = req.node_count()
        prof = plan.profiles[0]
        nodes = sum(row.racks.value for s in plan.spaces for row in s.rows
                    if row.profile == prof.slug)  # fmt: skip
        check("compute racks planned", nodes > 0, f"{want} nodes in {nodes} compute racks")
        phases = {row.phase for s in plan.spaces for row in s.rows}
        check("every phase has racks", phases == set(range(1, req.phases + 1)), str(sorted(phases)))
    check(
        "every rack placed",
        len(fit.layout.racks) == r.racks,
        f"{len(fit.layout.racks)} placed of {r.racks}",
    )
    # rooms do not overlap
    boxes = []
    for name, sp in fit.rooms.items():
        xs = [x for x, _ in sp.outline]
        ys = [y for _, y in sp.outline]
        boxes.append((name, min(xs), min(ys), max(xs), max(ys)))
    overlaps = [
        (a[0], b[0])
        for i, a in enumerate(boxes)
        for b in boxes[i + 1 :]
        if a[1] < b[3] - 1 and b[1] < a[3] - 1 and a[2] < b[4] - 1 and b[2] < a[4] - 1
    ]
    check("rooms do not overlap", not overlaps, str(overlaps[:3]))
    check(
        "every plan space laid out",
        set(fit.rooms) == {s.name for s in plan.spaces},
        str(sorted({s.name for s in plan.spaces} - set(fit.rooms))),
    )
    check(
        "power reaches every space with racks",
        all(g.reaches(["utility"], n) for n in g.nodes if n.startswith("space:")),
    )
    check(
        "every parameter has a source",
        all(p.source for _, p in plan.parameters()) if c.plan is None else True,
    )
    check("plan round-trips through TOML", CapacityPlan.loads(plan.dumps()) == plan)
    check("review set complete", m["drawings"] >= 6, f"{m['drawings']} drawings")
    check(
        "n−1 runs on every power node",
        m["n1_runs"]
        == len(
            [
                n
                for n, a in g.nodes.items()
                if a["kind"]
                in (
                    "utility",
                    "transformer",
                    "switchgear",
                    "transfer-switch",
                    "generator",
                    "ups-module",
                    "distribution",
                )
            ]
        ),
    )
    return out


# --- one iteration ------------------------------------------------------------------------------


def stranded(plan, r) -> tuple[float, float]:
    loads = {s.name: s for s in r.spaces}
    p_prov = p_load = c_prov = c_load = 0.0
    for s in plan.spaces:
        if not s.rows or s.name not in loads:
            continue
        ld = loads[s.name]
        if s.power_kw:
            p_prov += s.power_kw.value
            p_load += ld.it_kw
        cool = (s.air_cooling_kw.value if s.air_cooling_kw else 0) + (
            s.liquid_cooling_kw.value if s.liquid_cooling_kw else 0
        )
        if cool:
            c_prov += cool
            c_load += ld.it_kw
    pct = lambda prov, load: 100 * (prov - load) / prov if prov else 0.0  # noqa: E731 (local)
    return pct(p_prov, p_load), pct(c_prov, c_load)


def resolve(c: Case) -> tuple[Case, str]:
    """The case with its search done: the requirement at the value found, and what was found
    (the case itself, and "", when it has no search; None for the case when nothing fits)."""
    if not c.search:
        return c, ""
    key, values, largest = c.search
    best = search(c.requirement, key, values, c.modules, largest=largest, fit=True)
    if best is None:
        return None, "no feasible value"
    return replace(c, requirement=replace(c.requirement, **best.settings)), (
        f"{key} = {best.settings[key]}"
    )


def run(c: Case, out: Path | None = None) -> dict:
    """Measure one iteration (and with ``out``, write its files to ``out / c.key``)."""
    t = {}
    m: dict = {"key": c.key, "title": c.title, "why": c.why}
    t0 = time.perf_counter()
    if c.search:
        c, found = resolve(c)
        t["search"] = time.perf_counter() - t0
        if c is None:
            m["error"] = found
            return m
        m["search"] = found
    t0 = time.perf_counter()
    if c.limit:
        from ictdesigntools.planning import PlanningError

        try:
            compose(c.requirement, c.modules)
        except PlanningError as exc:
            m["refused"] = str(exc)
            m["tool_checks"] = [{"name": "refused with a reason", "ok": True, "detail": str(exc)}]
            return m
        m["tool_checks"] = [
            {
                "name": "refused with a reason",
                "ok": False,
                "detail": "composed a plan past the fabric's limit",
            }
        ]
        return m
    plan = c.plan or compose(c.requirement, c.modules)
    t["compose"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    r = report(plan)
    t["report"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    fit = fit_layout(plan)
    t["fit"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    drawings = review_set(plan, fit)
    files = {name: svg_file(d) for name, d in drawings.items()}
    t["draw"] = time.perf_counter() - t0
    t0 = time.perf_counter()
    g = power_graph(plan, r)
    space_graph(fit)
    cooling_graph(plan, r)
    network_graph(plan, r)
    gens = [n for n, a in g.nodes.items() if a["kind"] == "generator"]
    spaces = [n for n in g.nodes if n.startswith("space:")]
    spofs = single_points_of_failure(g, ["utility", *gens], spaces)
    paths = min(disjoint_paths(g, "swgr", s) for s in spaces)
    n1 = n_minus_1(plan)
    t["graphs"] = time.perf_counter() - t0

    if out is not None:
        write(out / c.key, m, plan, fit, g, drawings, files)
    m.update(measures(c, plan, r, fit, spofs, paths, n1, files))
    m["seconds"] = {k: round(v, 3) for k, v in t.items()}
    checks = tool_checks(c, plan, r, fit, g, m)
    m["tool_checks"] = [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks]
    m["grade"] = grade(m)
    return m


def write(folder: Path, m: dict, plan, fit, g, drawings, files) -> None:
    """An iteration's files: the review set as SVG and PDF, PNGs of the plan and single
    line, the plan file and the power graph."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    try:
        from ictdesigntools.draw.png import png_file

        (folder / "plan.png").write_bytes(png_file(drawings["plan.svg"], width_px=1600))
        (folder / "power-single-line.png").write_bytes(
            png_file(drawings["power-single-line.svg"], width_px=1400)
        )
    except Exception as exc:
        m["png_error"] = repr(exc)
    try:
        from ictdesigntools.planning import review_pdf

        (folder / "review.pdf").write_bytes(review_pdf(plan, fit))
    except Exception as exc:
        m["pdf_error"] = repr(exc)
    (folder / "plan.toml").write_text(plan.dumps(), encoding="utf-8")
    (folder / "power-graph.json").write_text(g.to_json(), encoding="utf-8")


def measures(c: Case, plan, r, fit, spofs, paths, n1, files) -> dict:
    """What an iteration measures, for its grade and the report."""
    g = power_graph(plan, r)
    sg = space_graph(fit)
    probs = list(r.problems) + list(fit.problems)
    params = list(plan.parameters())
    confirmed = sum(p.status == "confirmed" for _, p in params)
    sp, sc = stranded(plan, r)
    klass = c.requirement.availability.upper() if c.requirement else "F3"
    fit_floor = fit.floor_m2
    return {
        "class": klass,
        "class_verified": availability_class(klass).verified if c.requirement else False,
        "racks": r.racks, "it_kw": r.it_kw, "facility_kw": r.facility_kw,
        "liquid_kw": r.liquid_kw, "air_kw": r.air_kw,
        "ups_modules": r.ups_modules or 0, "cdu_modules": r.cdu_modules or 0,
        "halls": len([s for s in plan.spaces if s.kind == "computer-room"]),
        "spaces": len(plan.spaces),
        "plan_floor_m2": sum(f.area_m2.value for f in plan.floors if f.area_m2),
        "fit_floor_m2": fit_floor,
        "white_space_m2": sum(fit.rooms[s.name].area_m2 for s in plan.spaces if s.rows),
        "fit_m2_per_mw": fit_floor / (r.it_kw / 1000) if r.it_kw else 0,
        "errors": sum(p.severity == "error" for p in probs),
        "warnings": sum(p.severity == "warning" for p in probs),
        "drift_warnings": sum(p.kind == "drift" and p.severity == "warning" for p in probs),
        "problems": [f"{p.severity}: {p.message}" for p in probs],
        "fit_passes": fit.passes,
        "paths": paths, "spofs": spofs,
        "n1_runs": len(n1),
        "n1_failures": sum(not f.carried for f in n1),
        "n1_ups_module_failures": sum(not f.carried for f in n1
                                      if f.failed[0].startswith("ups:")),  # fmt: skip
        "n1_messages": [p.message for f in n1 for p in f.problems],
        "parameters": len(params), "confirmed_pct": 100 * confirmed / len(params),
        "open_assumptions": len(list(register(plan))),
        "stranded_power_pct": sp, "stranded_cooling_pct": sc,
        "drawings": len(files), "svg_kb": round(sum(len(v) for v in files.values()) / 1024),
        "space_graph": (len(sg.nodes), len(sg.edges)),
        "power_graph": (len(g.nodes), len(g.edges)),
    }  # fmt: skip


# --- the post's charts, floor plans and PDFs ------------------------------------------------

SHORT = {"I1": "I1 B200, 1 SU, F1", "I2": "I2 H100, 2 SUs, F2", "I3": "I3 B200, 4 SUs, F3",
         "I4": "I4 GB200, 16 racks, F3", "I5": "I5 GB200, 64 racks, F3",
         "I6": "I6 GB200, 64 racks, F4", "I7": "I7 GB200, 128 racks, F3",
         "I8": "I8 GB200, 128 racks, F4", "I9": "I9 fixed site, F3",
         "I10": "I10 hand-written hall"}  # fmt: skip
PROVISIONAL = "Provisional: BICSI 002 classes unverified, planning defaults uncalibrated."
KINDS = {"Computer rooms": ("computer-room",), "MDA": ("mda",),
         "Electrical": ("electrical-room",), "Mechanical": ("mechanical-room",),
         "Entrance, telecom and support": ("entrance-room", "telecommunications-room",
                                           "other")}  # fmt: skip


@functools.cache
def built() -> tuple:
    """Each graded iteration's case (its search done), plan and test fit, in order."""
    out = []
    for c in CASES:
        if c.limit:
            continue
        c, _ = resolve(c)
        plan = c.plan or compose(c.requirement, c.modules)
        out.append((c, plan, fit_layout(plan)))
    return tuple(out)


@functools.cache
def results() -> tuple[dict, ...]:
    """Each graded iteration measured and graded (its timings vary; nothing drawn uses them)."""
    return tuple(run(c) for c, _, _ in built())


def floor_chart() -> BarChart:
    """Fitted floor per MW of IT, by iteration."""
    rs = results()
    return BarChart([SHORT[m["key"]] for m in rs],
                    [Series("Fitted floor per MW of IT", [round(m["fit_m2_per_mw"]) for m in rs])],
                    title="Test-fit floor per MW of IT load", across=True, value_labels=True,
                    value_axis=Axis("m² per MW"), notes=(PROVISIONAL,), height_mm=110)  # fmt: skip


def area_chart() -> BarChart:
    """The plan's net area by kind of space, as shares, by iteration."""
    rows = []
    for _, plan, _ in built():
        total = sum(s.area_m2.value for s in plan.spaces if s.area_m2)
        rows.append([100 * sum(s.area_m2.value for s in plan.spaces
                               if s.area_m2 and s.kind in kinds) / total
                     for kinds in KINDS.values()])  # fmt: skip
    series = [Series(name, [round(r[i], 1) for r in rows]) for i, name in enumerate(KINDS)]
    return BarChart([SHORT[c.key] for c, _, _ in built()], series,
                    title="Where the floor goes: net area by space, %", stacked=True, across=True,
                    value_axis=Axis("% of net area", lo=0, hi=100), notes=(PROVISIONAL,),
                    height_mm=120)  # fmt: skip


def grade_chart() -> BarChart:
    """Each iteration's design score, 0 to 4, labeled with its letter."""
    rs = results()
    return BarChart([SHORT[m["key"]] for m in rs],
                    [Series("Design score", [m["grade"]["score"] for m in rs],
                            labels=[f"{m['grade']['letter']} ({m['grade']['score']:.2f})"
                                    for m in rs])],
                    title="Design grade by iteration (0 to 4)", across=True, value_labels=True,
                    value_axis=Axis("Score", lo=0, hi=4),
                    notes=(PROVISIONAL, "Confidence scores 0 or 1 everywhere: nothing is "
                           "confirmed yet."), height_mm=110)  # fmt: skip


def drawings() -> dict[str, Drawing]:
    """The post's images: three charts, three test fits and a single line."""
    fits = {c.key: (plan, fit) for c, plan, fit in built()}
    out = {"test-fit-floor-per-mw.svg": floor_chart().drawing(),
           "test-fit-area-split.svg": area_chart().drawing(),
           "test-fit-grades.svg": grade_chart().drawing()}  # fmt: skip
    for key in ("I1", "I5", "I8", "I10"):
        out[f"test-fit-{key.lower()}-plan.svg"] = plan_view(fits[key][1])
    out["test-fit-i8-single-line.svg"] = power_single_line(fits["I8"][0]).drawing()
    return out


def pdfs() -> dict[str, bytes]:
    """The review set of I1, I5, I8 and I10, each as one PDF (needs ictdesigntools[pdf])."""
    from ictdesigntools.planning import review_pdf

    fits = {c.key: (plan, fit) for c, plan, fit in built()}
    return {f"test-fit-{k.lower()}-review.pdf": review_pdf(*fits[k])
            for k in ("I1", "I5", "I8", "I10")}  # fmt: skip


def main(out: Path) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for c in CASES:
        t0 = time.perf_counter()
        try:
            m = run(c, out)
        except Exception:
            m = {"key": c.key, "title": c.title, "why": c.why, "crash": traceback.format_exc()}
        m["total_s"] = round(time.perf_counter() - t0, 2)
        results.append(m)
        g = m.get("grade", {})
        bad = [x["name"] for x in m.get("tool_checks", []) if not x["ok"]]
        print(
            f"{c.key:4} {c.title[:44]:44} {m.get('racks', '-'):>5} racks "
            f"{g.get('letter', 'X')} {g.get('score', '')}  {m['total_s']} s "
            f"{'CRASH' if 'crash' in m else ''}{' tool: ' + ', '.join(bad) if bad else ''}"
        )
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    return results


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build/stress"))
