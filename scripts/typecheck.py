"""Type-check the package with mypy against a baseline that may only shrink.

The package ships ``py.typed``, so its annotations are a promise to everyone who type-checks
against it. Code written before this check has type errors; ``scripts/mypy_baseline.txt``
counts them file by file. CI runs this script and fails when a file has more errors than its
baseline (a new error), or fewer (a fixed one: lower the baseline in the same pull request, so
the count can never creep back up).

    uv run python scripts/typecheck.py            # check against the baseline
    uv run python scripts/typecheck.py --update   # rewrite the baseline after fixing errors

``--update`` refuses to raise any count: fix new errors, don't record them.
"""

import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "scripts" / "mypy_baseline.txt"
ERROR = re.compile(r"^(src/\S+?\.py):\d+: error: ", re.M)


def run_mypy() -> Counter[str]:
    """Each file's mypy error count, with the settings in pyproject.toml."""
    result = subprocess.run(
        [sys.executable, "-m", "mypy", "--no-error-summary", "--no-pretty"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )  # fmt: skip
    if result.returncode not in (0, 1) or result.stderr.strip():
        sys.exit(f"mypy did not run:\n{result.stderr or result.stdout}")
    return Counter(ERROR.findall(result.stdout))


def read_baseline() -> Counter[str]:
    counts: Counter[str] = Counter()
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            n, path = line.split()
            counts[path] = int(n)
    return counts


def write_baseline(counts: Counter[str]) -> None:
    lines = ["# mypy errors per file, written by scripts/typecheck.py --update. Only shrinks.",
             f"# Total: {sum(counts.values())}"]  # fmt: skip
    lines += [f"{n} {path}" for path, n in sorted(counts.items()) if n]
    BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    found = run_mypy()
    if not BASELINE.exists():
        write_baseline(found)
        print(f"Wrote {BASELINE.name}: {sum(found.values())} errors.")
        return 0
    base = read_baseline()
    more = {p: (base[p], n) for p, n in found.items() if n > base[p]}
    fewer = {p: (n, found[p]) for p, n in base.items() if found[p] < n}
    if more:
        print("New type errors (fix them; the baseline only shrinks):")
        for p, (was, now) in sorted(more.items()):
            print(f"  {p}: {was} -> {now}")
        print("Run `uv run mypy` to see them.")
        return 1
    if "--update" in argv:
        write_baseline(found)
        print(f"Baseline lowered to {sum(found.values())} errors.")
        return 0
    if fewer:
        print("Fewer type errors than the baseline. Lower it in this pull request with "
              "`uv run python scripts/typecheck.py --update`:")  # fmt: skip
        for p, (was, now) in sorted(fewer.items()):
            print(f"  {p}: {was} -> {now}")
        return 1
    print(f"Type check: {sum(found.values())} errors, as in the baseline.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
