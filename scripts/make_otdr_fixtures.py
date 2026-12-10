"""Write the 50 committed synthetic OTDR fixtures and their manifest.

The cases are in ``tests/otdr_synth.py``: designed links from 500 m to 12 km at 1310 and
1550 nm, clean or with one planted fault. Each is written to
``tests/data/otdr/synthetic/<name>.sor``, and ``manifest.json`` there records the design and the
fault, for the acceptance tests. Run it after changing the cases or the writer; the tests fail
when the committed files differ from what the cases give.

    uv run python scripts/make_otdr_fixtures.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ictdesigntools.optical import otdr  # noqa: E402 (after the path is set)
from tests.otdr_synth import CASES  # noqa: E402 (after the path is set)

OUT = ROOT / "tests" / "data" / "otdr" / "synthetic"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for case in CASES:
        trace = case.trace()
        otdr.write(trace, OUT / f"{case.name}.sor")
        manifest.append({
            "file": f"{case.name}.sor", "feeder_m": case.feeder_m, "spans": case.spans,
            "wavelength_nm": case.wavelength_nm, "pulse_width_ns": case.pulse_width_ns,
            "fault": case.fault or None, "fault_position_m": case.fault_position_m(),
            "seed": case.seed,
        })  # fmt: skip
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in OUT.glob("*.sor"))
    print(f"wrote {len(manifest)} fixtures, {size / 1024:.0f} KiB, to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
