import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ictdesigntools.cli import FAIL, PASS, USAGE, main

ROOT = Path(__file__).resolve().parent.parent
LINK = ROOT / "examples" / "channel" / "link.toml"
SKUS = ROOT / "examples" / "catalog" / "skus.toml"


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


def test_catalog_check_and_build(tmp_path):
    code, out, _ = run("catalog", str(SKUS), "--check", "--json")
    data = json.loads(out)
    assert code == PASS and len(data["assemblies"]) == 5 and data["files"] == []
    code, out, _ = run("catalog", str(SKUS), "-o", str(tmp_path / "cat"), "--no-pdf")
    assert code == PASS and "5 assemblies, 1 kit, 0 problems; 8 files written" in out
    assert (tmp_path / "cat" / "index.html").exists()
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]  # no temp left


def test_catalog_problems_fail_and_csv_reads_from_stdin():
    code, out, err = run(
        "catalog",
        "-",
        "--format",
        "csv",
        "--json",
        stdin="part_number\n2LCU-2LCU-OS2-3M-B\n2LCA-2LCA-OM4-2M-B\n",
    )
    data = json.loads(out)
    assert code == FAIL and len(data["assemblies"]) == 1 and len(data["problems"]) == 2
    assert "sku row 2 (2LCA-2LCA-OM4-2M-B): End A: APC" in err
    assert run("catalog", "-", stdin="[[sku]\n")[0] == USAGE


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


def test_channel_budgets_at_the_presets_wavelength():
    stdin = LINK.read_text().replace('"10gbase-lr"', '"1000base-bx10-d"')
    code, out, _ = run("channel", "-", "--json", stdin=stdin)
    data = json.loads(out)
    assert code == PASS and [x["wavelength_nm"] for x in data["loss"]] == [1310, 1550]
    assert data["budget"]["wavelength_nm"] == 1490  # its own, not the worst listed
    assert "Path attenuation       2.71 dB at 1490 nm" in run("channel", "-", stdin=stdin)[1]


def test_channel_budgets_a_preset_without_a_wavelength_at_the_worst_listed():
    stdin = 'items = ["2LCU-2LCU-OM4-300M-B"]\nwavelengths_nm = [1300, 850]\npreset = "custom"'
    data = json.loads(run("channel", "-", "--json", stdin=stdin)[1])
    worst = max(data["loss"], key=lambda x: x["total_db"])
    assert worst["wavelength_nm"] == 850 and data["budget"]["wavelength_nm"] == 850
    assert data["budget"]["attenuation_db"] == round(worst["total_db"], 2)


def test_catalog_build_removes_stale_sheets(tmp_path):
    out = tmp_path / "cat"
    (out / "sheets").mkdir(parents=True)
    stale = out / "sheets" / "GONE-1M-A.svg"
    stale.write_text("<svg/>")
    keep = out / "notes.txt"  # not a sheet: left alone
    keep.write_text("mine")
    assert run("catalog", str(SKUS), "-o", str(out), "--no-pdf")[0] == PASS
    assert not stale.exists() and keep.exists()
    assert len(list((out / "sheets").glob("*.svg"))) == 6  # 5 assemblies and 1 kit


def test_catalog_problems_name_their_table():
    skus = '[[sku]]\npart_number = "2LCU-2LCU-OS2-3M-B"\n[[kit]]\nname = "K"\npart_number = "K1"\n'
    code, out, err = run("catalog", "-", "--json", stdin=skus + 'items = ["NOPE-1"]\n')
    (p,) = json.loads(out)["problems"]
    assert code == FAIL and (p["table"], p["row"]) == ("kit", 1)
    assert "-, kit row 1 (K1)" in err


# --- otdr --------------------------------------------------------------------------------------


@pytest.fixture
def shots(tmp_path):
    """A clean link's traces at 1310 and 1550 nm from each end, and a bent one's."""
    import tomllib

    from ictdesigntools.cabling.catalog import channel
    from ictdesigntools.optical import otdr

    (tmp_path / "link.toml").write_bytes(LINK.read_bytes())
    ch = channel(tomllib.loads(LINK.read_text(encoding="utf-8"))["items"])
    for nm in (1310, 1550):
        otdr.write(otdr.synthetic(ch, nm, 10, seed=nm), tmp_path / f"a{nm}.sor")
        otdr.write(otdr.synthetic(ch, nm, 10, seed=nm + 1), tmp_path / f"b{nm}.sor")
        bend = otdr.SyntheticEvent(600.0, 0.8 if nm == 1550 else 0.15)
        otdr.write(otdr.synthetic(ch, nm, 10, seed=nm, extra=[bend]), tmp_path / f"bent{nm}.sor")
    return tmp_path


def test_otdr_passes_a_clean_link_from_both_ends(shots):
    code, out, err = run("otdr", str(shots / "a1310.sor"), str(shots / "a1550.sor"),
                         "-c", str(shots / "link.toml"), "--b-to-a", str(shots / "b1310.sor"),
                         str(shots / "b1550.sor"), "--json")  # fmt: skip
    assert (code, err) == (PASS, "")
    data = json.loads(out)
    assert data["passes"] is True
    assert [t["wavelength_nm"] for t in data["traces"]] == [1310, 1550]
    assert data["traces"][0]["b_to_a_file"].endswith("b1310.sor")


def test_otdr_names_a_bend_and_fails(shots):
    code, out, err = run("otdr", str(shots / "bent1310.sor"), str(shots / "bent1550.sor"),
                         "-c", str(shots / "link.toml"))  # fmt: skip
    assert code == FAIL
    assert "OTDR acceptance at 1550 nm: FAIL" in out
    assert "a bend at 600.0 m: 0.80 dB at the longer wavelength against 0.15 dB" in err


def test_otdr_input_errors_exit_2(shots, tmp_path):
    link = str(shots / "link.toml")
    (tmp_path / "junk.sor").write_bytes(b"not a trace")
    for argv in (
        [str(tmp_path / "missing.sor"), "-c", link],
        [str(tmp_path / "junk.sor"), "-c", link],
        [str(shots / "a1310.sor"), str(shots / "bent1310.sor"), "-c", link],
        [str(shots / "a1310.sor"), "-c", link, "--b-to-a", str(shots / "b1550.sor")],
        [str(shots / "a1310.sor"), "-c", str(shots / "a1310.sor")],
    ):
        code, _, err = run("otdr", *argv)
        assert code == USAGE, argv
        assert err.startswith("ictutils otdr: error:"), err


def test_otdr_can_find_the_events_itself(shots):
    code, out, _ = run("otdr", str(shots / "bent1310.sor"), str(shots / "bent1550.sor"),
                       "-c", str(shots / "link.toml"), "--analyze", "--json")  # fmt: skip
    assert code == FAIL
    problems = json.loads(out)["traces"][1]["problems"]
    errors = [(p["kind"], round(p["position_m"])) for p in problems if p["severity"] == "error"]
    # The 3 m launch cord's connection is in the dead zone: analysis can't see it.
    assert errors == [("missing", 3), ("bend", 600)]
