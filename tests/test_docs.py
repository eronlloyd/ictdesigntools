"""The documentation stays true: its examples run, and the API reference is complete."""

import doctest
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted((ROOT / "docs").rglob("*.md"))
PYCON = re.compile(r"```pycon\n(.*?)```", re.S)


@pytest.mark.parametrize("page", [p for p in PAGES if "```pycon" in p.read_text()],
                         ids=lambda p: str(p.relative_to(ROOT)))  # fmt: skip
def test_examples_in_the_docs_run(page):
    text = "\n".join(PYCON.findall(page.read_text()))
    parser = doctest.DocTestParser()
    test = parser.get_doctest(text, {}, page.name, str(page), 0)
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS)
    runner.run(test)
    assert runner.failures == 0, f"{runner.failures} example(s) failed in {page.name}"


def test_api_reference_is_up_to_date():
    script = ROOT / "scripts" / "docs_reference.py"
    result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True,
                            text=True)  # fmt: skip
    assert result.returncode == 0, result.stdout


def test_release_notes_come_from_the_changelog():
    sys.path.insert(0, str(ROOT / "scripts"))
    from release_notes import notes

    text = "# Changelog\n\n## 0.2.0 (2026-01-02)\n\n### Added\n- B\n\n## 0.1.0 (2026-01-01)\n- A\n"
    assert notes("v0.2.0", text) == "### Added\n- B\n"
    assert notes("0.1.0", text) == "- A\n"
    with pytest.raises(SystemExit):
        notes("0.3.0", text)
    assert notes("0.3.1").strip()  # the real changelog has every released version


def test_docs_images_are_up_to_date():
    """The images in the docs are what the example scripts draw now
    (``python scripts/docs_images.py`` rewrites them)."""
    spec = importlib.util.spec_from_file_location("docs_images", ROOT / "scripts/docs_images.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0


@pytest.mark.parametrize(
    "script",
    [
        "channel/draw_channel.py",
        "racks/cabinet_views.py",
        "floor/data_hall.py",
        "catalogue/make_catalogue.py",
    ],
)
def test_examples_run(script, tmp_path, monkeypatch):
    import runpy

    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    argv = [script, str(out / "channel.svg")] if "channel" in script else [script, str(out)]
    if "catalogue" in script:
        argv = [script, str(ROOT / "examples/catalogue/skus.toml"), str(out)]
    out.mkdir()
    monkeypatch.setattr("sys.argv", argv)
    code = None
    try:
        runpy.run_path(str(ROOT / "examples" / script), run_name="__main__")
    except SystemExit as exc:
        code = exc.code
    assert not code
    assert any(out.iterdir())
