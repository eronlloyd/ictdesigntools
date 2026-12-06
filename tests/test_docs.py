"""The documentation stays true: its examples run, and the API reference is complete."""

import doctest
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
