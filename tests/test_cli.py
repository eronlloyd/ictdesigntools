import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ictdesigntools.cli import FAIL, PASS, USAGE, main

ROOT = Path(__file__).resolve().parent.parent
LINK = ROOT / "examples" / "channel" / "link.toml"
SKUS = ROOT / "examples" / "catalogue" / "skus.toml"


def run(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out, err, io.StringIO(stdin))
    return code, out.getvalue(), err.getvalue()


def test_budget_passes_and_fails_by_exit_code():
    code, out, _ = run("budget", "--preset", "10gbase-lr", "--loss", "2.71")
    assert code == PASS and "Sensitivity margin     3.49 dB" in out
    code, out, err = run("budget", "--preset", "10gbase-lr", "--loss", "9", "--json")
    data = json.loads(out)
    assert code == FAIL and data["passes"] is False and data["sensitivity_margin_db"] == -2.8
    assert "exceeds the power budget" in err


def test_budget_lists_presets_and_refuses_bad_input():
    code, out, _ = run("budget", "--list", "--json")
    assert code == PASS and any(p["preset"] == "gpon-b-plus" for p in json.loads(out)["presets"])
    assert run("budget", "--preset", "10gbase-lr")[0] == USAGE  # no --loss
    code, _, err = run("budget", "--preset", "nonsense", "--loss", "1")
    assert code == USAGE and "not a supported equipment preset" in err


def test_channel_from_a_file_and_from_stdin():
    code, out, _ = run("channel", str(LINK))
    assert code == PASS and "Total: 2.71 dB" in out and "Result                 pass" in out
    code, out, _ = run("channel", "-", "-w", "1310", "--json", stdin=LINK.read_text())
    data = json.loads(out)
    assert code == PASS and [x["wavelength_nm"] for x in data["loss"]] == [1310]
    assert round(data["loss"][0]["total_db"], 2) == 2.71 and data["budget"]["passes"]


def test_channel_fails_on_a_mismatch_or_an_overloaded_receiver():
    code, _out, err = run("channel", "-", stdin='items = ["2LCU-2LCU-OS2-3M-B", "sc-adapter"]')
    assert (
        code == FAIL
        and json.loads(
            run("channel", "-", "--json", stdin='items = ["2LCU-2LCU-OS2-3M-B", "sc-adapter"]')[1]
        )["problems"]
    )
    assert "meets" in err
    code, _, err = run("channel", str(LINK), "--preset", "10gbase-zr")
    assert code == FAIL and "overloaded" in err


@pytest.mark.parametrize("text", ["name = 1", "items = [", 'items = ["NOPE-1"]'])
def test_channel_input_errors_exit_2(text):
    assert run("channel", "-", stdin=text)[0] == USAGE


def test_missing_files_and_bad_commands_exit_2(tmp_path):
    code, _, err = run("channel", str(tmp_path / "missing.toml"))
    assert code == USAGE and "cannot read" in err
    assert main(["nonsense"], io.StringIO(), io.StringIO()) == USAGE
    assert main(["--version"], io.StringIO(), io.StringIO()) == PASS


def test_catalogue_check_and_build(tmp_path):
    code, out, _ = run("catalogue", str(SKUS), "--check", "--json")
    data = json.loads(out)
    assert code == PASS and len(data["assemblies"]) == 5 and data["files"] == []
    code, out, _ = run("catalogue", str(SKUS), "-o", str(tmp_path / "cat"), "--no-pdf")
    assert code == PASS and "5 assemblies, 1 kit, 0 problems; 8 files written" in out
    assert (tmp_path / "cat" / "index.html").exists()
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]  # no temp left


def test_catalogue_problems_fail_and_csv_reads_from_stdin():
    code, out, err = run(
        "catalogue",
        "-",
        "--format",
        "csv",
        "--json",
        stdin="part_number\n2LCU-2LCU-OS2-3M-B\n2LCA-2LCA-OM4-2M-B\n",
    )
    data = json.loads(out)
    assert code == FAIL and len(data["assemblies"]) == 1 and len(data["problems"]) == 2
    assert "row 2 (2LCA-2LCA-OM4-2M-B): End A: APC" in err
    assert run("catalogue", "-", stdin="[[sku]\n")[0] == USAGE


def test_grid():
    code, out, _ = run("grid", "dwdm", "--spacing", "50", "--json")
    data = json.loads(out)
    assert code == PASS and len(data["channels"]) == 87
    assert "42 channels at 100 GHz in the C band" in run("grid", "dwdm")[1]


def test_the_module_runs_as_a_command():
    result = subprocess.run([sys.executable, "-m", "ictdesigntools", "grid", "cwdm", "--json"],
                            capture_output=True, text=True)  # fmt: skip
    assert result.returncode == 0 and json.loads(result.stdout)["channels"][0]["nm"] == 1271


def test_a_multimode_channel_defaults_to_850_and_1300_nm():
    toml = 'items = ["2LCU-2LCU-OM4-2M-B", "lc-adapter", "2LCU-2LCU-OM4-2M-B"]\n'
    code, out, _ = run("channel", "-", "--json", stdin=toml)
    assert code == PASS
    assert [r["wavelength_nm"] for r in json.loads(out)["loss"]] == [850, 1300]
