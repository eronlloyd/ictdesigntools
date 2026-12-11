"""Write each model's JSON Schema, from ``ictdesigntools.serialize.json_schema``, into the
package (``src/ictdesigntools/schemas``) and the docs site (``docs/schemas``), where its
``$id`` points.

    uv run python scripts/schemas.py          # write them
    uv run python scripts/schemas.py --check  # exit 1 if any is out of date
"""

import json
import sys
from pathlib import Path

from ictdesigntools.serialize import MODELS, json_schema

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = (ROOT / "src/ictdesigntools/schemas", ROOT / "docs/schemas")


def texts() -> dict[str, str]:
    """Each schema file's name and its text."""
    out = {}
    for name, (_, schema) in MODELS.items():
        out[f"{name}-{schema}.schema.json"] = json.dumps(json_schema(name), indent=2,
                                                         ensure_ascii=False) + "\n"  # fmt: skip
    return out


def main(argv: list[str]) -> int:
    stale = []
    for folder in FOLDERS:
        for file, text in texts().items():
            path = folder / file
            if path.exists() and path.read_text(encoding="utf-8") == text:
                continue
            if "--check" in argv:
                stale.append(str(path.relative_to(ROOT)))
            else:
                folder.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                print(f"wrote {path.relative_to(ROOT)}")
    if stale:
        print("Out of date (run uv run python scripts/schemas.py):", ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
