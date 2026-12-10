"""Review sets: the drawings a team reviews an option by, generated from its plan and test fit.

A planned option is reviewed in drawings that always match its numbers, because they are made
from the same plan:

* ``plan_view``: the test fit's floor plan, with a section line across the first hall and an
  elevation mark on its first row;
* ``hall_section`` and ``hall_elevation``: that section and that row's front elevation, from
  ``spaces.hall``;
* ``power_single_line``: utility, transformer and switchgear, then for each distribution path
  a transfer switch with its generators, the UPS with its modules and redundancy, and a
  distribution board feeding each space with racks;
* ``cooling_schematic``: heat rejection, CDUs and air handling to each space, with the heat
  and flow each takes;
* ``network_schematic``: the entrance room, the MDA's fabric racks and each hall's compute
  racks, with the fibers between them;
* ``capacity_stack``: each space's IT load against its power, and its heat against its
  cooling, as bar charts;
* ``comparison``: options side by side, one bar chart per objective.

``review_set(plan)`` gives them all by file name, and ``review_pdf(plan)`` one PDF of them
(``ictdesigntools[pdf]``).

>>> from ictdesigntools.planning import Requirement, compose
>>> plan = compose(Requirement("B200", system="dgx-b200", sus=4, availability="F3"))
>>> sorted(review_set(plan))  # doctest: +NORMALIZE_WHITESPACE
['capacity-stack.svg', 'cooling.svg', 'elevation.svg', 'network.svg', 'plan.svg',
 'power-single-line.svg', 'section.svg']
"""

from collections.abc import Iterable, Sequence

from ..draw import Drawing
from ..draw.chart import Axis, BarChart, Series
from ..schematic import (
    UPS,
    Arrow,
    Box,
    Breaker,
    Generator,
    Line,
    Panelboard,
    Schematic,
    TransferSwitch,
    Transformer,
    Utility,
)
from ..spaces.capacity import CapacityPlan, CapacityReport, report
from ..spaces.floor import floor_plan
from ..spaces.hall import ElevationMark, SectionLine, row_elevation, section
from .fit import Fit, fit_layout

__all__ = ["plan_view", "hall_section", "hall_elevation", "power_single_line",
           "cooling_schematic", "network_schematic", "capacity_stack", "comparison",
           "review_set", "review_pdf"]  # fmt: skip


def _paths(plan: CapacityPlan) -> list[str]:
    """The distribution paths, from the electrical rooms' names (``ELEC-A``, ``ELEC-B``)."""
    found = sorted({s.name.rsplit("-", 1)[1] for s in plan.spaces
                    if s.kind == "electrical-room" and "-" in s.name})  # fmt: skip
    return found or ["A"]


def _first_hall(fit: Fit):
    halls = [s for s in fit.plan.spaces if s.kind == "computer-room" and s.rows]
    return halls[0] if halls else next((s for s in fit.plan.spaces if s.rows), None)


def _marks(fit: Fit) -> tuple[SectionLine | None, ElevationMark | None]:
    hall = _first_hall(fit)
    if hall is None:
        return None, None
    room = fit.rooms[hall.name]
    xs = [x for x, _ in room.outline]
    ys = [y for _, y in room.outline]
    racks = [p for p in fit.layout.racks if p.space is room]
    x = (racks[0].box[0] + racks[0].box[2]) / 2 if racks else (min(xs) + max(xs)) / 2
    line = SectionLine("A", (x, min(ys)), (x, max(ys)), sheet="R-301")
    group = f"{hall.name}-{hall.rows[0].name}".lower()
    return line, ElevationMark("1", group, sheet="R-401")


def plan_view(fit: Fit) -> Drawing:
    """The test fit's floor plan, marked with the section and elevation of the review set."""
    line, mark = _marks(fit)
    return floor_plan(fit.layout, title=f"{fit.plan.name}: plan, {fit.floor_m2:,.0f} m²",
                      sections=[line] if line else None,
                      elevations=[mark] if mark else None)  # fmt: skip


def hall_section(fit: Fit) -> Drawing | None:
    """Section A–A across the first hall's rows, or None without one."""
    line, _ = _marks(fit)
    return section(fit.layout, line, title=f"{fit.plan.name}: section A–A") if line else None


def hall_elevation(fit: Fit) -> Drawing | None:
    """The front elevation of the first hall's first row, or None without one."""
    _, mark = _marks(fit)
    if mark is None:
        return None
    return row_elevation(
        fit.layout, mark.group, title=f"{fit.plan.name}: elevation 1, row {mark.group.upper()}"
    )


def power_single_line(plan: CapacityPlan, r: CapacityReport | None = None) -> Schematic:
    """The plan's power single line, one block per space: utility, transformer and switchgear;
    for each path a transfer switch with its generator, the UPS (its modules and redundancy
    from the basis) and a distribution board with a feeder to each space with racks, labeled
    with the space's IT load and the power provided to it (each path sized for all of it)."""
    r = r or report(plan)
    b = plan.basis
    paths = _paths(plan)
    loads = {s.name: s for s in r.spaces}
    fed = [s for s in plan.spaces if s.rows]
    d = Schematic(f"{plan.name}: power single line")
    rating = {"kw": f"{b.utility_kw.value:,.0f}"} if b.utility_kw else {}
    d += Utility("Utility", **rating).down().at((0, 0))
    d += Transformer("T-1").length(16).main()
    d += Breaker("MB").length(12).main()
    pitch = 45.0  # mm between feeders, wide enough for a feeder's label box
    board = pitch * max(1, len(fed))
    width = max(60.0, len(paths) * max(70.0, board + 20.0))  # boards side by side, no overlap
    d += (sw := Panelboard("SWGR-1", taps=len(paths), w_mm=width)).down()
    ups_text = "UPS"
    if b.ups_module_kw is not None and r.ups_modules is not None:
        per = -(-r.ups_modules // len(paths))
        ups_text = f"{per} × {b.ups_module_kw.value:,.0f} kW, {b.power_redundancy.value}"
    for i, side in enumerate(paths):
        tap = sw.anchors[f"tap{i + 1}"]
        d += Breaker().down().at(tap).length(14).main()
        alt = "west" if i < len(paths) / 2 else "east"
        d += (ats := TransferSwitch(f"ATS-{side}", w_mm=16, alternate=alt)).anchor("normal")
        ax, ay = ats.alternate
        if alt == "west":
            d += Generator(f"GEN-{side}").right().at((ax - 30, ay))
        else:
            d += Generator(f"GEN-{side}").left().at((ax + 30, ay))
        d += Line().to(ats.alternate).main()
        d += Breaker().down().at(ats.load).length(12).main()
        d += UPS(f"UPS-{side}", redundancy=ups_text)
        d += Line().length(8).main()
        d += (pb := Panelboard(f"DIST-{side}", taps=max(1, len(fed)), w_mm=board))
        for j, s in enumerate(fed):
            ld = loads.get(s.name)
            text = f"{s.name}\n{ld.it_kw:,.0f} kW IT" if ld else s.name
            if s.power_kw is not None:
                text += f"\n{s.power_kw.value:,.0f} kW provided"
            d += Breaker().down().at(pb.anchors[f"tap{j + 1}"]).length(10)
            d += Box(text)
    return d


def cooling_schematic(plan: CapacityPlan, r: CapacityReport | None = None) -> Schematic:
    """The plan's cooling in blocks: heat rejection to CDUs (their count and redundancy) and to
    air handling, each feeding the spaces with racks, labeled with heat and flow."""
    r = r or report(plan)
    b = plan.basis
    d = Schematic(f"{plan.name}: cooling")
    d += (rej := Box(f"Heat rejection\n{r.it_kw:,.0f} kW").at((0, 0)))
    blocks = []
    if r.liquid_kw:
        cdus = (f"{r.cdu_modules} CDUs × {b.cdu_module_kw.value:,.0f} kW, "
                f"{b.cooling_redundancy.value}" if r.cdu_modules else "CDUs")  # fmt: skip
        flow = f"\n{r.liquid_l_min:,.0f} L/min" if r.liquid_l_min else ""
        blocks.append((f"Liquid: {r.liquid_kw:,.0f} kW\n{cdus}{flow}", "liquid_kw"))
    if r.air_kw:
        flow = f"\n{r.airflow_m3_s:,.1f} m³/s" if r.airflow_m3_s else ""
        blocks.append((f"Air: {r.air_kw:,.0f} kW, {b.cooling_redundancy.value}{flow}", "air_kw"))
    spaces = [s for s in r.spaces if s.racks]
    for i, (text, key) in enumerate(blocks):
        x = (i - (len(blocks) - 1) / 2) * 90
        d += Arrow().down().at(rej.south).to((x, 30))
        d += (blk := Box(text).anchor("north"))
        fed = [s for s in spaces if getattr(s, key) > 0]
        for j, s in enumerate(fed):
            sx = x + (j - (len(fed) - 1) / 2) * 40
            d += Arrow().down().at(blk.south).to((sx, blk.south[1] + 24))
            d += Box(f"{s.name}\n{getattr(s, key):,.0f} kW").anchor("north")
    return d


def network_schematic(plan: CapacityPlan, r: CapacityReport | None = None) -> Schematic:
    """The plan's network in blocks: the entrance rooms to the MDA's fabric racks, and the
    MDA to each hall's compute racks, labeled with their racks and fibers."""
    r = r or report(plan)
    d = Schematic(f"{plan.name}: network")
    loads = {s.name: s for s in r.spaces}
    ers = [s for s in plan.spaces if s.kind == "entrance-room"]
    mdas = [s for s in plan.spaces if s.kind == "mda"]
    halls = [s for s in plan.spaces if s.kind == "computer-room" and s.rows]
    x0 = -(len(ers) - 1) * 30
    boxes = []
    for i, er in enumerate(ers):
        d += (eb := Box(er.name).at((x0 + i * 60, 0)).anchor("south"))
        boxes.append(eb)
    top = 24.0
    for mda in mdas or [None]:
        ld = loads.get(mda.name) if mda else None
        text = f"{mda.name}\n{ld.racks} fabric racks" if ld else "MDA"
        d += (m := Box(text).at((0, top)).anchor("north"))
        for eb in boxes:
            d += Line().at(eb.south).to(m.north)
        for j, h in enumerate(halls):
            hl = loads.get(h.name)
            x = (j - (len(halls) - 1) / 2) * 50
            label = f"{hl.fibers:,} fibers" if hl else ""
            d += Arrow().down().at(m.south).to((x, m.south[1] + 30)).label(label)
            d += Box(f"{h.name}\n{hl.racks if hl else 0} racks").anchor("north")
    return d


def capacity_stack(plan: CapacityPlan, r: CapacityReport | None = None) -> Drawing:
    """Each space with racks: its IT load against the power provided, and its heat to air and
    liquid against the cooling provided, as grouped bars."""
    r = r or report(plan)
    spaces = [s for s in plan.spaces if s.rows]
    loads = {s.name: s for s in r.spaces}
    names = tuple(s.name for s in spaces)

    def v(p):
        return 0.0 if p is None else float(p.value)

    chart = BarChart(names, (
        Series("IT load", tuple(loads[n].it_kw for n in names)),
        Series("Power provided", tuple(v(s.power_kw) for s in spaces)),
        Series("Heat to liquid", tuple(loads[n].liquid_kw for n in names)),
        Series("Liquid cooling", tuple(v(s.liquid_cooling_kw) for s in spaces)),
        Series("Heat to air", tuple(loads[n].air_kw for n in names)),
        Series("Air cooling", tuple(v(s.air_cooling_kw) for s in spaces)),
    ), value_axis=Axis("kW"), title=f"{plan.name}: load against capacity",
        width_mm=60 + 40 * len(names), height_mm=110)  # fmt: skip
    return chart.drawing()


def comparison(options: Sequence, objectives: Iterable[str]) -> list[Drawing]:
    """Options from ``planning.sweep`` side by side: one bar chart for each objective, the
    feasible options only, labeled by their settings."""
    feasible = [o for o in options if o.feasible]
    labels = tuple(o.label() or f"Option {i + 1}" for i, o in enumerate(feasible))
    return [BarChart(labels, (Series(k, tuple(o.scores[k] for o in feasible)),), across=True,
                     value_axis=Axis(k), title=k, value_labels=True,
                     width_mm=180, height_mm=30 + 9 * len(labels)).drawing()
            for k in objectives]  # fmt: skip


def review_set(plan: CapacityPlan, fit: Fit | None = None) -> dict[str, Drawing]:
    """Every drawing of the review set, by file name: the plan, section and elevation from the
    test fit (``fit``, or a new one), the power single line, cooling and network schematics,
    and the capacity stack."""
    fit = fit or fit_layout(plan)
    r = report(plan)
    out = {"plan.svg": plan_view(fit)}
    if (s := hall_section(fit)) is not None:
        out["section.svg"] = s
    if (e := hall_elevation(fit)) is not None:
        out["elevation.svg"] = e
    out["power-single-line.svg"] = power_single_line(plan, r).drawing()
    out["cooling.svg"] = cooling_schematic(plan, r).drawing()
    out["network.svg"] = network_schematic(plan, r).drawing()
    out["capacity-stack.svg"] = capacity_stack(plan, r)
    return out


TABLOID_PT = (1224.0, 792.0)  # 17 × 11 in, landscape


def review_pdf(plan: CapacityPlan, fit: Fit | None = None,
               page: tuple[float, float] = TABLOID_PT, margin: float = 36.0) -> bytes:  # fmt: skip
    """The review set as one PDF, each drawing fitted to a ``page`` (in points; tabloid by
    default, turned to portrait for a drawing taller than it is wide) inside ``margin``, as
    vector graphics with its layers (needs ``ictdesigntools[pdf]``). A floor plan is drawn in
    millimeters at full size, so it is scaled down to the sheet, not printed 1:1."""
    import io

    from reportlab.graphics import renderPDF
    from reportlab.pdfgen.canvas import Canvas

    from ..draw.pdf import to_reportlab

    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=page)
    canvas.setTitle(f"{plan.name}: review set")
    canvas.setCreator("ictdesigntools")
    long, short = max(page), min(page)
    for d in review_set(plan, fit).values():
        w, h = (short, long) if d.view[3] > d.view[2] else (long, short)
        canvas.setPageSize((w, h))
        rd = to_reportlab(d, w - 2 * margin, h - 2 * margin)
        renderPDF.draw(rd, canvas, (w - rd.width) / 2, h - margin - rd.height)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()
