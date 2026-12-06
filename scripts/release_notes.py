"""Print one version's section of CHANGELOG.md, for its GitHub release notes.

    python scripts/release_notes.py 0.3.1        # or v0.3.1

Exits with an error when the changelog has no section for the version, so a tag without
notes fails the release instead of publishing an empty one."""

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"


def notes(version: str, text: str | None = None) -> str:
    """The body of ``## <version> (...)``, up to the next version heading."""
    version = version.removeprefix("v")
    text = CHANGELOG.read_text(encoding="utf-8") if text is None else text
    found = re.search(rf"^## {re.escape(version)}\b[^\n]*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not found or not found.group(1).strip():
        raise SystemExit(f"CHANGELOG.md has no notes for {version}.")
    return found.group(1).strip() + "\n"


if __name__ == "__main__":
    sys.stdout.write(notes(sys.argv[1]))
