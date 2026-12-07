# Generate a cable assembly catalogue

This guide turns a list of SKUs into a catalogue: a spec sheet per assembly, a sheet per
channel kit, an index, and one PDF. It builds on the [tutorial](../intro/tutorial01.md) and
uses [`cabling.catalogue`](../reference/cabling/catalogue.md). PDF output needs reportlab:
`pip install ictdesigntools[pdf]`. The
[cable assemblies](../blog/posts/2026-12-07-cable-assemblies.md) post on the blog explains the
assemblies a catalog is made of.

Each code block is run as a test, so the output shown here is what you'll see.

## Read a part number

Every assembly has a part number that encodes its fields, and parses back:

```pycon
>>> from ictdesigntools.cabling import catalogue
>>> cord = catalogue.from_part_number("2LCU-2LCU-OS2-3M-B")
>>> cord.name
'LC/UPC–LC/UPC duplex cord, OS2, 3 m'
>>> cord.profile.slug, cord.type, cord.polarity
('trunk-2c1p', 'smf-os2', 'B')
```

Read it left to right: end A is two LC plugs (`2LC`) with a UPC polish (`U`), end B the same,
on OS2 fiber, 3 m long, TIA-568 polarity type B. A multi-fiber plug adds its positions and
pins, and a breakout adds its legs:

```pycon
>>> fanout = catalogue.from_part_number("MPO8AM-8LCU-OS2-5M-A-L0.5")
>>> fanout.name
'MPO-8/APC/pinned to 8 × LC/UPC breakout, OS2, 5 m'
>>> fanout.legs.leg_length_m
0.5
```

`A` is APC, `M` is pinned (male) and `F` unpinned (female); `L0.5` is half-metre legs.

## List the SKUs

A catalogue is TOML (or CSV) with a row per SKU. A row is a part number, or the fields that
make one, and the part number is worked out for you:

```pycon
>>> skus = """
... [catalogue]
... title = "Single-mode assemblies"
... company = "Example Cabling Co."
... date = "2026-12-06"
...
... [[sku]]
... part_number = "2LCU-2LCU-OS2-3M-B"
...
... [[sku]]
... part_number = "2LCU-2LCU-OS2-1.2KM-B"
... name = "Permanent link, OS2, 1.2 km"
...
... [[sku]]
... a = "mpo"
... a_polish = "apc"
... a_pins = "pinned"
... b = "lc"
... b_polish = "upc"
... type = "smf-os2"
... fibers = 8
... length = 5
... leg_length_m = 0.5
... """
>>> cat = catalogue.read(skus)
>>> [a.part_number for a in cat.assemblies]
['2LCU-2LCU-OS2-3M-B', '2LCU-2LCU-OS2-1.2KM-B', 'MPO8AM-8LCU-OS2-5M-A-L0.5']
>>> cat.problems
[]
```

## Catch impossible SKUs

A row that can't be built is reported with its row number and left out, never guessed. An APC
end on multimode fiber, or an MPO without pins:

```pycon
>>> bad = catalogue.read("""
... [[sku]]
... part_number = "2LCA-2LCU-OM4-2M-B"
... [[sku]]
... part_number = "MPO12P-MPO12PF-OM4-15M-B"
... """)
>>> for p in bad.problems:
...     print(p.row, p.sku, p.message)
1 2LCA-2LCU-OM4-2M-B End A: APC is for single-mode fiber, not mmf-om4.
2 MPO12P-MPO12PF-OM4-15M-B End A: an MPO-12 plug is pinned or unpinned.
>>> bad.assemblies
[]
```

## Draw a spec sheet

`spec_sheet()` draws a landscape page: the assembly at the left, its specification and
performance at the right, and a title block. Performance comes from the standards the library
carries: connector grades (IEC 61753-1), cabled attenuation (TIA-568.3), and the TIA-598 jacket
and TIA-568 housing colours:

```pycon
>>> for row in catalogue.performance(fanout):
...     print(*row, sep=": ")
Insertion loss, per mated pair: ≤ 0.50 dB, mean ≤ 0.25 dB (grade C)
Return loss, end A: ≥ 60 dB (grade 1)
Return loss, end B: ≥ 45 dB (grade 2)
Cable attenuation: 1 dB/km at 1310 and 1550 nm
Jacket colour: Yellow
Connector housing: Green / Blue
>>> sheet = catalogue.spec_sheet(cat.assemblies[2], cat, sheet="3 of 4")
>>> sheet.view
(0, 0, 279.4, 215.9)
```

![A spec sheet for an MPO-8 breakout](images/spec-sheet.svg)

The sheet is a drawing like any other, in millimetres: `svg_file()` writes it as SVG, and
`draw.pdf.pdf_pages()` as a PDF page at 1:1.

## Add a channel kit

A kit is a channel sold under one part number. List its items in order, by part number or join
slug, and the sheet adds its parts list and loss budget:

```pycon
>>> cat = catalogue.read(
...     """
... [[kit]]
... name = "Building 1 to building 2, OS2"
... part_number = "KIT-OS2-1200M"
... items = ["2LCU-2LCU-OS2-3M-B", "lc-adapter", "2LCU-2LCU-OS2-1.2KM-B",
...          "lc-adapter", "2LCU-2LCU-OS2-3M-B"]
... """,
...     catalogue=cat,
... )
>>> kit = cat.kits[0]
>>> catalogue.kit_bom(kit)
[('2LCU-2LCU-OS2-3M-B', '× 2'), ('LC adapter', '× 2'), ('2LCU-2LCU-OS2-1.2KM-B', '× 1')]
>>> round(kit.channel.total_loss(1310), 2)
2.71
```

## Write the catalogue

`write()` puts everything in a folder: an index as CSV and HTML, an SVG per sheet, and the
whole catalogue as one PDF:

```pycon
>>> import tempfile
>>> from pathlib import Path
>>> folder = Path(tempfile.mkdtemp())
>>> files = catalogue.write(cat, folder)
>>> sorted(p.relative_to(folder).as_posix() for p in files)  # doctest: +NORMALIZE_WHITESPACE
['catalogue.pdf', 'index.csv', 'index.html', 'sheets/2LCU-2LCU-OS2-1.2KM-B.svg',
 'sheets/2LCU-2LCU-OS2-3M-B.svg', 'sheets/KIT-OS2-1200M.svg',
 'sheets/MPO8AM-8LCU-OS2-5M-A-L0.5.svg']
>>> print(catalogue.index_csv(cat).splitlines()[1])
2LCU-2LCU-OS2-3M-B,"LC/UPC–LC/UPC duplex cord, OS2, 3 m",smf-os2,trunk-2c1p,2 × LC/UPC,2 × LC/UPC,3 m,B
```

Sheets are numbered through the catalogue, so the PDF reads as one document. Change a row and
run it again, and every sheet, the index and the PDF change with it.

The whole flow, as a script you can run on your own SKU list, is
[`examples/catalogue/make_catalogue.py`](https://github.com/eronlloyd/ictdesigntools/tree/main/examples/catalogue),
with an example `skus.toml`:

```console
$ python examples/catalogue/make_catalogue.py skus.toml catalogue --page A4
Assemblies: 5, kits: 1, problems: 0. 9 files written to catalogue/
```
