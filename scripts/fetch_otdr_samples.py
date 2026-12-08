"""Download the public .sor samples that data/sor.toml lists, for the optical.otdr tests.

Each ``[[sample]]`` row of the table names a file from OTDRFile's test data (Apache-2.0) and
its SHA-256. This script fetches each one at the commit the table cites, checks its hash, and
saves it to ``tests/data/otdr/public/``, which git ignores. The tests that read them skip when
the folder is empty.

    uv run python scripts/fetch_otdr_samples.py
"""

import hashlib
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLE = ROOT / "src" / "ictdesigntools" / "data" / "sor.toml"
OUT = ROOT / "tests" / "data" / "otdr" / "public"
BASE = ("https://raw.githubusercontent.com/BaldrAI/OTDRFile/"
        "2509557362942beee2365f7e705b6a1cd41fa197/BaldrAI.OpenOTDR.OTDRFileTests/TestData/"
        "SORFiles/")  # fmt: skip


def main() -> int:
    samples = tomllib.loads(TABLE.read_text(encoding="utf-8")).get("sample", [])
    OUT.mkdir(parents=True, exist_ok=True)
    failed = 0
    for row in samples:
        path = OUT / row["file"]
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]:
            print(f"have {row['file']}")
            continue
        with urllib.request.urlopen(BASE + urllib.request.quote(row["file"])) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            print(f"SHA-256 mismatch for {row['file']}; not saved", file=sys.stderr)
            failed += 1
            continue
        path.write_bytes(data)
        print(f"saved {row['file']} ({len(data)} bytes)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
