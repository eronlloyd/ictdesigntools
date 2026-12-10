"""The planning stress-test harness (``scripts/planning_stress.py``) on its smallest cases."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _harness():
    spec = importlib.util.spec_from_file_location(
        "planning_stress", ROOT / "scripts/planning_stress.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_small_case_and_refused_case(tmp_path):
    stress = _harness()
    results = stress.main(tmp_path, keys={"I1", "I11"})
    by_key = {m["key"]: m for m in results}
    assert set(by_key) == {"I1", "I11"}
    assert not any("crash" in m for m in results)
    for m in results:
        assert all(c["ok"] for c in m["tool_checks"]), m["tool_checks"]
    assert by_key["I1"]["grade"]["letter"] in "ABCDF"
    assert "refused" in by_key["I11"]
    assert json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "| I1 |" in report and "Refused:" in report
    assert (tmp_path / "I1" / "plan.toml").exists()


def test_grade_letters():
    stress = _harness()
    assert [stress.letter(s) for s in (4, 3, 2.2, 1.5, 0)] == ["A", "B", "C", "D", "F"]
    assert abs(sum(w for w, _ in stress.CRITERIA.values()) - 1) < 1e-9
