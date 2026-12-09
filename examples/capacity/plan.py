"""A building's capacity plan, read from one file and given to each discipline.

Reads revision A and B of the example plan beside this script, works out the loads at phase 1
and at full build, and writes ``capacity.md`` to the folder given (default ``out``): each
discipline's figures with the parameters behind them, the problems found, the assumptions
still open by owner, and what changed from revision A to B.

    python examples/capacity/plan.py [out]
"""

import sys
from pathlib import Path

from ictdesigntools.spaces.capacity import DISCIPLINES, CapacityPlan, diff, register, report, view

HERE = Path(__file__).resolve().parent


def section(plan: CapacityPlan, phase: int | None) -> list[str]:
    r = report(plan, phase)
    title = f"phase {phase}" if phase else "full build"
    out = [f"## Revision {plan.revision}, {title}", ""]
    for discipline in DISCIPLINES:
        lines = view(r, discipline)
        if not lines:
            continue
        out += [f"### {discipline.capitalize()}", "", "| Figure | Value | From |", "|---|---|---|"]
        for line in lines:
            value = str(line).split(": ", 1)[1]
            out.append(f"| {line.quantity} | {value} | {', '.join(line.basis)} |")
        out.append("")
    out += ["### Problems", ""]
    out += [f"- **{p.severity}** ({p.kind}): {p.message}" for p in r.problems] or ["- None."]
    return [*out, ""]


def main(argv: list[str]) -> None:
    out = Path(argv[1] if len(argv) > 1 else "out")
    out.mkdir(parents=True, exist_ok=True)
    a = CapacityPlan.load(HERE / "dc1-rev-a.toml")
    b = CapacityPlan.load(HERE / "dc1-rev-b.toml")

    text = [f"# Capacity plan: {b.name}", ""]
    text += section(a, None)
    text += section(b, 1)
    text += section(b, None)
    text += ["## Open assumptions, revision B", ""]
    for owner in DISCIPLINES:
        open_ = register(b, owner, "assumed")
        if open_:
            text.append(f"- **{owner}**: " + ", ".join(f"`{path}` = {p}" for path, p in open_))
    text += ["", "## Changes from revision A to B", ""]
    text += [f"- {c} ({c.owner})" for c in diff(a, b)]

    path = out / "capacity.md"
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main(sys.argv)
