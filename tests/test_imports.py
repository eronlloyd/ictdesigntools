"""Modules talk to other packages through public names (#288): a private name (``_x``) may be
imported only within its own package, such as ``spaces`` or ``draw``."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "ictdesigntools"


def _package(module: tuple[str, ...]) -> str:
    """The subpackage a module is in (``spaces`` for ``spaces.floor``), or the module itself
    for a top-level one (``serialize``)."""
    return module[0] if module else ""


def private_imports_across_packages() -> list[str]:
    found = []
    for path in sorted(SRC.rglob("*.py")):
        here = path.relative_to(SRC).with_suffix("").parts
        if here[-1] == "__init__":
            here = here[:-1]
        package_of_file = here if path.name == "__init__.py" else here[:-1]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or not node.level:
                continue
            base = package_of_file[: len(package_of_file) - (node.level - 1)]
            target = base + tuple(node.module.split(".") if node.module else ())
            for alias in node.names:
                name = alias.name
                private = name.startswith("_") and not name.startswith("__")
                if private and _package(target) != _package(here):
                    found.append(f"{'.'.join(here)} imports {'.'.join(target)}.{name}")
    return found


def test_no_private_name_crosses_a_package():
    assert private_imports_across_packages() == []


def test_the_check_sees_a_private_import_across_packages(tmp_path, monkeypatch):
    pkg = tmp_path / "ictdesigntools"
    (pkg / "draw").mkdir(parents=True)
    (pkg / "cabling").mkdir()
    (pkg / "draw" / "route.py").write_text("def _crosses(): ...\n")
    (pkg / "cabling" / "sheet.py").write_text("from ..draw.route import _crosses\n")
    (pkg / "cabling" / "other.py").write_text("from .sheet import _helper\n")
    monkeypatch.setitem(globals(), "SRC", pkg)
    assert private_imports_across_packages() == ["cabling.sheet imports draw.route._crosses"]
