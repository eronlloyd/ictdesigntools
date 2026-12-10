"""Case files: one study in one TOML file, run end to end.

A case file states a study the way a design team reviews it: the requirement and the site's
limits, the modules' settings, the ranges to sweep and how to choose. It is plain TOML, so it
is kept with the project, reviewed and diffed like the capacity plan it produces.

.. code-block:: toml

    [requirement]          # a planning.Requirement
    name = "DC-2 study"
    system = "dgx-gb200"
    gpus = 4608
    availability = "F3"
    utility_kw = 20000
    phases = 2

    [modules.Hall]         # settings of a module, by its class name
    racks_per_row = 16

    [sweep]                # values to sweep: requirement fields or Module.setting
    availability = ["F3", "F4"]
    "Power.block_kw" = [1250, 2500]

    [study]
    objectives = ["floor_m2", "stranded_power_kw"]   # the Pareto front (default: all)
    weights = { floor_m2 = 2, stranded_power_kw = 1 } # rank the front (default: equal)
    phase = 1                                        # report at a phase (default: all)
    fit = true                                       # test fit every option (default)

``run(case)`` sweeps the case (or evaluates it once, with no ``[sweep]``), keeps the Pareto
front and ranks it, and checks the chosen option's power for N−1 (``planning.graphs``).
``write(study, folder)`` writes what the team reviews: ``options.csv``, the chosen plan as
``plan.toml`` (a ``spaces.capacity.CapacityPlan`` file), ``summary.md``, the review set's
drawings and, with ``pdf``, ``review.pdf``, and the power graph as ``power-graph.json``.
``ictutils plan CASE.toml`` does both.

>>> study = run(loads('''
... [requirement]
... name = "B200"
... system = "dgx-b200"
... sus = 4
... [sweep]
... availability = ["F2", "F3", "F4"]
... [study]
... objectives = ["floor_m2", "ups_modules"]
... fit = false
... '''))
>>> [o.label() for o in study.front], study.chosen.label()
(['availability=F3'], 'availability=F3')
>>> [f.failed for f in study.failures]
[('ats:A',), ('dist:A',)]
"""

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from ..spaces.capacity import report, view
from .graphs import Failure, n_minus_1, power_graph
from .modules import DEFAULT_MODULES, Module, Requirement
from .reference import PlanningError
from .sweep import OBJECTIVES, Option, csv, evaluate, pareto, rank, sweep

__all__ = ["Case", "Study", "case", "loads", "load", "run", "write", "summary"]

_TOP = {"requirement", "modules", "sweep", "study"}
_STUDY = {"objectives", "weights", "phase", "fit"}


@dataclass(frozen=True)
class Case:
    """A study: the ``requirement``, the ``modules`` with their settings, the ``ranges`` to
    sweep, the ``objectives`` for the Pareto front, the ``weights`` that rank it, the
    ``phase`` to report at, and whether to test ``fit`` every option."""

    requirement: Requirement
    modules: tuple[Module, ...] = ()
    ranges: dict = field(default_factory=dict)
    objectives: tuple[str, ...] = ()
    weights: dict = field(default_factory=dict)
    phase: int | None = None
    fit: bool = True


def case(data: dict) -> Case:
    """A case from parsed TOML, each unknown key named in a ``PlanningError``."""
    unknown = set(data) - _TOP
    if unknown:
        raise PlanningError(f"Unknown case tables: {', '.join(sorted(unknown))}; a case has "
                            f"{', '.join(sorted(_TOP))}.")  # fmt: skip
    if "requirement" not in data:
        raise PlanningError("A case needs a [requirement] table.")
    req_fields = {f.name for f in fields(Requirement)}
    bad = set(data["requirement"]) - req_fields
    if bad:
        raise PlanningError(f"[requirement]: unknown key {', '.join(sorted(bad))}; use "
                            f"{', '.join(sorted(req_fields))}.")  # fmt: skip
    requirement = Requirement(**data["requirement"])
    classes = {cls.__name__: cls for cls in DEFAULT_MODULES}
    modules = []
    for name, settings in data.get("modules", {}).items():
        cls = classes.get(name)
        if cls is None:
            raise PlanningError(f"[modules.{name}]: no module {name}; use "
                                f"{', '.join(classes)}.")  # fmt: skip
        known = {f.name for f in fields(cls)}
        if bad := set(settings) - known:
            raise PlanningError(f"[modules.{name}]: unknown setting {', '.join(sorted(bad))}; "
                                f"use {', '.join(sorted(known))}.")  # fmt: skip
        modules.append(cls(**settings))
    study = data.get("study", {})
    if bad := set(study) - _STUDY:
        raise PlanningError(f"[study]: unknown key {', '.join(sorted(bad))}; use "
                            f"{', '.join(sorted(_STUDY))}.")  # fmt: skip
    objectives = tuple(study.get("objectives", ()))
    weights = dict(study.get("weights", {}))
    if bad := (set(objectives) | set(weights)) - set(OBJECTIVES):
        raise PlanningError(f"[study]: unknown objective {', '.join(sorted(bad))}; use "
                            f"{', '.join(OBJECTIVES)}.")  # fmt: skip
    ranges = {k: v if isinstance(v, list) else [v] for k, v in data.get("sweep", {}).items()}
    return Case(requirement, tuple(modules), ranges, objectives, weights,
                study.get("phase"), bool(study.get("fit", True)))  # fmt: skip


def loads(text: str) -> Case:
    """A case from TOML text."""
    return case(tomllib.loads(text))


def load(path: str | Path) -> Case:
    """A case from a TOML file."""
    return loads(Path(path).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Study:
    """A case run: every ``option``, the Pareto ``front``, the ``chosen`` option (the front's
    best by the case's weights; None when nothing is feasible) and its N−1 ``failures`` (the
    single power failures it does not carry)."""

    case: Case
    options: list[Option]
    front: list[Option]
    chosen: Option | None
    failures: list[Failure]


def run(c: Case) -> Study:
    """Sweep the case (or evaluate it once), keep the Pareto front on its objectives, rank
    the front by its weights (equal weights on the objectives by default) and check the
    chosen option for N−1."""
    objectives = list(c.objectives or OBJECTIVES)
    if c.ranges:
        options = sweep(c.requirement, c.ranges, c.modules, c.phase, fit=c.fit)
    else:
        options = [evaluate(c.requirement, {}, c.modules, c.phase, fit=c.fit)]
    front = pareto(options, objectives)
    ranked = rank(front, c.weights or dict.fromkeys(objectives, 1.0))
    chosen = ranked[0] if ranked else None
    failures = [f for f in n_minus_1(chosen.plan) if not f.carried] if chosen else []
    return Study(c, options, front, chosen, failures)


def summary(study: Study) -> str:
    """The study as Markdown: the case, the options and front, the chosen plan's numbers,
    problems, N−1 failures and open assumptions."""
    c = study.case
    req = c.requirement
    lines = [f"# {req.name}", "",
             f"{req.system}, {req.gpus or req.nodes or req.sus} "
             f"{'GPUs' if req.gpus else 'nodes' if req.nodes else 'SUs'}, class "
             f"{req.availability}, {req.phases} phase(s).", "",
             f"{len(study.options)} options, {sum(o.feasible for o in study.options)} "
             f"feasible, {len(study.front)} on the Pareto front.", ""]  # fmt: skip
    if study.chosen is None:
        lines.append("No option is feasible.")
        for o in study.options:
            why = o.error or "; ".join(p.message for p in o.problems if p.severity == "error")
            lines.append(f"- {o.label() or 'as stated'}: {why}")
        return "\n".join(lines) + "\n"
    o = study.chosen
    r = o.report
    lines += [f"## Chosen: {o.label() or 'as stated'}", "",
              "| Measure | Value |", "| --- | --- |"]  # fmt: skip
    for k, v in o.scores.items():
        lines.append(f"| {k} | {v:,.1f} |")
    lines += ["", f"{r.racks} racks, {r.it_kw:,.0f} kW IT, {r.facility_kw:,.0f} kW facility.", ""]
    lines.append("## Problems")
    lines += [f"- {p.severity}: {p.message}" for p in o.problems] or ["- none"]
    lines += ["", "## N−1 power failures not carried"]
    lines += [f"- {p.message}" for f in study.failures for p in f.problems] or ["- none"]
    lines += ["", "## By discipline"]
    for d in ("architectural", "electrical", "mechanical", "telecom"):
        lines += ["", f"### {d.capitalize()}", ""]
        lines += [f"- {line}" for line in view(report(o.plan, c.phase), d)]
    open_ = [p for _, p in o.plan.parameters() if p.status != "confirmed"]
    lines += ["", f"{len(open_)} parameters are not yet confirmed."]
    return "\n".join(lines) + "\n"


def write(study: Study, folder: str | Path, pdf: bool = False) -> list[Path]:
    """Write the study to ``folder``: ``options.csv``, ``summary.md`` and, for the chosen
    option, ``plan.toml``, ``power-graph.json``, the review set's SVGs and with ``pdf``
    ``review.pdf``. Returns the files written."""
    from ..draw import svg_file
    from .fit import fit_layout
    from .review import review_pdf, review_set

    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    files = {"options.csv": csv(study.options), "summary.md": summary(study)}
    o = study.chosen
    if o is not None:
        files["plan.toml"] = o.plan.dumps()
        files["power-graph.json"] = power_graph(o.plan).to_json()
    written = []
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
        written.append(out / name)
    if o is not None:
        fit = o.fit or fit_layout(o.plan)
        for name, d in review_set(o.plan, fit).items():
            (out / name).write_bytes(svg_file(d))
            written.append(out / name)
        if pdf:
            (out / "review.pdf").write_bytes(review_pdf(o.plan, fit))
            written.append(out / "review.pdf")
    return written
