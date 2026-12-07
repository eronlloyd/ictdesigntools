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


def _undocumented() -> set[str]:
    """Public modules, classes and functions with no docstring of their own."""
    import importlib
    import inspect
    import pkgutil

    import ictdesigntools as pkg

    found = set()
    for info in pkgutil.walk_packages(pkg.__path__, "ictdesigntools."):
        if any(p.startswith("_") for p in info.name.split(".")):
            continue
        m = importlib.import_module(info.name)
        if not (m.__doc__ or "").strip():
            found.add(info.name)
        for n in getattr(m, "__all__", None) or [n for n in vars(m) if not n.startswith("_")]:
            o = getattr(m, n, None)
            if not (inspect.isclass(o) or inspect.isfunction(o)) or o.__module__ != m.__name__:
                continue
            doc = (o.__doc__ or "").strip()
            if not doc or (inspect.isclass(o) and doc.startswith(o.__name__ + "(")):
                found.add(f"{m.__name__}.{n}")  # a dataclass's generated signature is not one
    return found


def test_public_objects_have_docstrings():
    """Every public module, class and function has a docstring. tests/docstring_baseline.txt
    lists the ones written before this check: document them and take them off the list, never
    add to it."""
    baseline = set((ROOT / "tests/docstring_baseline.txt").read_text().split())
    missing = _undocumented()
    new = sorted(missing - baseline)
    assert not new, "Add a docstring to: " + ", ".join(new)
    done = sorted(baseline - missing)
    assert not done, "Documented now; remove from tests/docstring_baseline.txt: " + ", ".join(done)
