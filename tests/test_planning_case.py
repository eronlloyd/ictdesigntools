"""Planning case files: a study in TOML, run end to end, and the ``ictutils plan`` command."""

import io
import json
import tomllib
from pathlib import Path

import pytest

from ictdesigntools.cli import FAIL, PASS, USAGE, main
from ictdesigntools.planning import Hall, PlanningError, Requirement, compose
from ictdesigntools.planning.case import load, loads, run, summary, write
from ictdesigntools.spaces.capacity import CapacityPlan

ROOT = Path(__file__).resolve().parent.parent
DC2 = ROOT / "examples" / "planning" / "dc2.case.toml"

SMALL = """
[requirement]
name = "Small"
system = "dgx-b200"
sus = 1
availability = "F1"

[modules.Hall]
racks_per_row = 8

[study]
fit = false
"""


def cli(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out, err, io.StringIO(stdin))
    return code, out.getvalue(), err.getvalue()


def test_example_case_loads():
    c = load(DC2)
    assert c.requirement.gpus == 4608 and c.requirement.phases == 2
    assert c.modules == (Hall(racks_per_row=16),)
    assert c.ranges["availability"] == ["F3", "F4"]
    assert c.weights["fit_floor_m2"] == 2 and c.fit


def test_case_without_a_sweep_is_one_option():
    s = run(loads(SMALL))
    assert len(s.options) == 1 and s.chosen is s.options[0] and s.chosen.settings == {}
    assert s.chosen.plan == compose(
        Requirement("Small", system="dgx-b200", sus=1, availability="F1"), [Hall(racks_per_row=8)]
    )


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("[requirement]\nname='x'\nsus=1\n[sweeps]\n", "Unknown case tables"),
        ("[study]\n", "needs a \\[requirement\\]"),
        ("[requirement]\nname='x'\nsus=1\ncolor='red'\n", "unknown key color"),
        ("[requirement]\nname='x'\nsus=1\n[modules.Plumbing]\n", "no module Plumbing"),
        ("[requirement]\nname='x'\nsus=1\n[modules.Hall]\nrows=3\n", "unknown setting rows"),
        ("[requirement]\nname='x'\nsus=1\n[study]\nobjectives=['cost']\n", "unknown objective"),
        ("[requirement]\nname='x'\nsus=1\n[study]\nlimit=1\n", "unknown key limit"),
        ("[requirement]\nname='x'\nsus=1\n[sweep]\n'Hal.racks_per_row'=[8]\n", "not a module"),
    ],
)
def test_bad_cases_say_why(text, match):
    with pytest.raises(PlanningError, match=match):
        run(loads(text))


def test_nothing_feasible_has_no_choice():
    s = run(loads("[requirement]\nname='x'\nsus=4\nutility_kw=100\n[study]\nfit=false\n"))
    assert s.chosen is None and not s.failures
    assert "No option is feasible." in summary(s)


def test_write_gives_every_file_and_a_plan_that_reads_back(tmp_path):
    s = run(loads(SMALL))
    files = {p.name for p in write(s, tmp_path)}
    assert {"options.csv", "summary.md", "plan.toml", "power-graph.json", "plan.svg",
            "power-single-line.svg"} <= files  # fmt: skip
    assert CapacityPlan.load(tmp_path / "plan.toml") == s.chosen.plan
    assert json.loads((tmp_path / "power-graph.json").read_text())["nodes"]
    text = (tmp_path / "summary.md").read_text()
    assert text.startswith("# Small") and "## N−1 power failures not carried" in text


def test_plan_dumps_round_trips_every_parameter():
    plan = compose(Requirement("GB", gpus=1152, availability="F4", utility_kw=5000, phases=2))
    text = plan.dumps()
    tomllib.loads(text)
    again = CapacityPlan.loads(text)
    assert again == plan
    assert dict(again.parameters()) == dict(plan.parameters())


def test_plan_command_on_the_example_case(tmp_path):
    code, out, err = cli("plan", str(DC2), "-o", str(tmp_path))
    assert code == PASS
    assert "12 options, 1 on the front; chosen: availability=F3" in out
    assert "N-1: ats:A out" in err
    assert (tmp_path / "plan.toml").exists() and (tmp_path / "options.csv").exists()


def test_plan_command_json_and_exit_codes():
    code, out, _ = cli("plan", "-", "--json", "--no-fit", stdin=SMALL)
    data = json.loads(out)
    assert code == PASS and data["chosen"] == {} and data["options"][0]["feasible"]
    code, _, _ = cli("plan", "-", stdin="[requirement]\nname='x'\nsus=4\nutility_kw=100\n")
    assert code == FAIL
    code, _, err = cli("plan", "-", stdin="[requirement]\nname='x'\n")
    assert code == USAGE and "give one of gpus, nodes or sus" in err
    assert cli("plan", "-", stdin="not toml [")[0] == USAGE


def test_planning_notebook_runs(monkeypatch):
    """The planning notebook's code cells run in order, from the repository's root."""
    monkeypatch.chdir(ROOT)
    nb = json.loads((ROOT / "notebooks" / "planning.ipynb").read_text())
    scope: dict = {}
    for cell in nb["cells"]:
        if cell["cell_type"] == "code":
            exec("".join(cell["source"]), scope)
    assert scope["study"].chosen is not None
