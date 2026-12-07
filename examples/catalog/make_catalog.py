"""Build a cable assembly catalog from a SKU list.

    python examples/catalog/make_catalog.py [skus.toml] [output folder] [--page A4]

Reads the SKUs (TOML or CSV, by extension), reports any rows that can't be built, and writes
the catalog: index.csv, index.html, an SVG per sheet and, with reportlab installed
(``pip install ictdesigntools[pdf]``), catalog.pdf. Defaults: the skus.toml beside this
script, and a ``catalog`` folder in the current directory.
"""

import argparse
import sys
from pathlib import Path

from ictdesigntools.cabling import catalog

HERE = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("skus", nargs="?", default=HERE / "skus.toml", type=Path)
    parser.add_argument("out", nargs="?", default=Path("catalog"), type=Path)
    parser.add_argument("--page", choices=sorted(catalog.PAGES), default="Letter")
    args = parser.parse_args(argv)

    fmt = "csv" if args.skus.suffix.lower() == ".csv" else "toml"
    cat = catalog.read(args.skus.read_text(encoding="utf-8"), format=fmt)
    for p in cat.problems:
        print(f"{args.skus.name}, row {p.row} ({p.sku}): {p.message}", file=sys.stderr)
    files = catalog.write(cat, args.out, page=args.page)
    print(f"Assemblies: {len(cat.assemblies)}, kits: {len(cat.kits)}, problems: "
          f"{len(cat.problems)}. {len(files)} files written to {args.out}/")  # fmt: skip
    return 1 if cat.problems else 0


if __name__ == "__main__":
    sys.exit(main())
