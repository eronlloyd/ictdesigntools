import pytest

from ictdesigntools.cabling.assemblies import NETBOX_CABLE_TYPES, assemblies, assembly
from ictdesigntools.cabling.catalog import (
    INDEX_HEADER,
    check,
    from_part_number,
    index,
    index_csv,
    index_html,
    kit_bom,
    media_code,
    part_number,
    performance,
    read,
    sheets,
    spec_sheet,
    wavelengths_for,
    write,
)
from ictdesigntools.draw import Group

SKUS = """
[catalog]
title = "Test catalog"
company = "Example Co."
date = "2026-12-06"

[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"

[[sku]]
part_number = "2LCU-2LCU-OS2-1.2KM-B"

[[sku]]
a = "mpo"
b = "lc"
a_polish = "apc"
b_polish = "upc"
pins = ""
a_pins = "pinned"
type = "smf-os2"
fibers = 8
length = 5
leg_length_m = 0.5

[[kit]]
name = "Link kit"
part_number = "KIT-1"
items = ["2LCU-2LCU-OS2-3M-B", "lc-adapter", "2LCU-2LCU-OS2-1.2KM-B", "lc-adapter",
         "2LCU-2LCU-OS2-3M-B"]
"""


@pytest.mark.parametrize("slug", list(assemblies()))
def test_every_generic_assembly_round_trips_through_its_part_number(slug):
    a = assembly(slug)
    b = from_part_number(part_number(a))
    assert (b.profile, b.a, b.b, b.type, b.length_m, b.polarity, b.legs) == (
        a.profile,
        a.a,
        a.b,
        a.type,
        a.length_m,
        a.polarity,
        a.legs,
    )
    assert check(a) == []


def test_media_codes_are_unique():
    codes = [media_code(t) for t in NETBOX_CABLE_TYPES]
    assert len(codes) == len(set(codes))
    assert media_code("smf-os2") == "OS2" and media_code("cat6a") == "C6A"


def test_part_numbers_name_their_fields():
    asm = from_part_number("mpo8am-8lcu-os2-5m-a-l0.5s0.1")  # any case
    assert asm.part_number == "MPO8AM-8LCU-OS2-5M-A-L0.5S0.1"
    assert asm.profile.slug == "breakout-1c8p-8c1p"
    assert (asm.a.polish, asm.a.pins, asm.legs.stagger_m) == ("apc", "pinned", 0.1)
    assert asm.name == "MPO-8/APC/pinned to 8 × LC/UPC breakout, OS2, 5 m"
    assert from_part_number("2LCU-2LCU-OS2-3M-B", name="Patch").name == "Patch"


@pytest.mark.parametrize(
    "pn",
    [
        "2LCU-2LCU-OS2-3M",
        "XX-2LCU-OS2-3M-B",
        "2LCU-2LCU-ZZ-3M-B",
        "2LCU-2LCU-OS2-3Q-B",
        "2LCU-2LCU-OS2-3M-D",
        "LC12U-LC12U-OS2-3M-B",
        "MPO8AM-8LCU-OS2-5M-A-X",
    ],
)
def test_bad_part_numbers_are_refused(pn):
    with pytest.raises(ValueError):
        from_part_number(pn)


def test_check_finds_what_the_assembly_allows():
    msgs = lambda pn: check(from_part_number(pn))  # noqa: E731
    assert msgs("2LCA-2LCA-OM4-2M-B") == [
        "End A: APC is for single-mode fiber, not mmf-om4.",
        "End B: APC is for single-mode fiber, not mmf-om4.",
    ]
    assert msgs("2LC-2LC-OS2-2M-B") == [
        "End A: a fiber end needs a polish (PC, UPC or APC).",
        "End B: a fiber end needs a polish (PC, UPC or APC).",
    ]
    assert msgs("MPO12P-MPO12PF-OM4-15M-B") == ["End A: an MPO-12 plug is pinned or unpinned."]
    assert "copper" in msgs("RJ45U-RJ45-C6A-3M-A")[0]
    assert "fiber connector" in msgs("RJ45-RJ45-OS2-3M-A")[0]
    assert "100 m" in msgs("RJ45-RJ45-C6A-120M-A")[0]


def test_read_builds_assemblies_kits_and_problems():
    cat = read(SKUS)
    assert (cat.title, cat.company, cat.date) == ("Test catalog", "Example Co.", "2026-12-06")
    assert [a.part_number for a in cat.assemblies] == [
        "2LCU-2LCU-OS2-3M-B",
        "2LCU-2LCU-OS2-1.2KM-B",
        "MPO8AM-8LCU-OS2-5M-A-L0.5",
    ]
    assert cat.problems == []
    kit = cat.kits[0]
    assert kit_bom(kit) == [("2LCU-2LCU-OS2-3M-B", "× 2"), ("LC adapter", "× 2"),
                            ("2LCU-2LCU-OS2-1.2KM-B", "× 1")]  # fmt: skip
    assert round(kit.channel.total_loss(1310), 2) == 2.71


def test_bad_rows_become_problems_and_the_rest_are_kept():
    cat = read("""
[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"
[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"
[[sku]]
part_number = "nonsense"
[[sku]]
a = "sn"
b = "sn"
type = "smf-os2"
fibers = 3
length = 1
polish = "upc"
[[sku]]
a = "lc"
[[kit]]
name = "No number"
items = ["lc-adapter"]
[[kit]]
name = "Mismatch"
part_number = "KIT-2"
items = ["2LCU-2LCU-OS2-3M-B", "sc-adapter"]
""")
    assert len(cat.assemblies) == 1  # the duplicate is kept once
    rows = [(p.row, p.sku) for p in cat.problems]
    assert rows[:3] == [(3, "nonsense"), (4, "row 4"), (5, "row 5")]
    assert "do not divide" in cat.problems[1].message
    assert "Missing field" in cat.problems[2].message
    assert any(p.sku == "No number" or p.sku == "kit 1" for p in cat.problems)
    assert any(p.sku == "KIT-2" for p in cat.problems)
    assert cat.kits == []


def test_read_csv():
    cat = read("part_number,name\n2LCU-2LCU-OS2-3M-B,Yellow cord\n"
               ",\n", format="csv")  # fmt: skip
    assert [a.name for a in cat.assemblies] == ["Yellow cord"]
    with pytest.raises(ValueError):
        read("", format="xlsx")


def test_performance_rows():
    rows = dict(performance(from_part_number("MPO8AM-8LCU-OS2-5M-A-L0.5")))
    assert rows["Return loss, end A"] == "≥ 60 dB (grade 1)"
    assert rows["Return loss, end B"] == "≥ 45 dB (grade 2)"
    assert rows["Jacket color"] == "Yellow"
    assert rows["Connector housing"] == "Green / Blue"
    assert rows["Cable attenuation"] == "1 dB/km at 1310 and 1550 nm"
    mm = dict(performance(assembly("lc-lc-duplex-om4-2m")))
    assert mm["Insertion loss, per mated pair"].startswith("≤ 1.00 dB")
    assert mm["Cable attenuation"] == "3.5 / 1.5 dB/km at 850 / 1300 nm"
    copper = dict(performance(assembly("cat6a-8p8c-3m")))
    assert list(copper) == ["Cable diameter"]


def test_sheets_are_pages_with_the_drawing_and_title_block():
    cat = read(SKUS)
    pages = sheets(cat, page="A4")
    assert len(pages) == 4 and pages[-1].title == "KIT-1"
    d = pages[0]
    assert d.view == (0, 0, 297.0, 210.0)
    texts = [it.text for it in d.items if hasattr(it, "text")]
    assert "2LCU-2LCU-OS2-3M-B" in texts and "1 of 4" in texts and "Example Co." in texts
    assert sum(isinstance(it, Group) for it in d.items) == 1  # the assembly drawing
    assert spec_sheet(assembly("cat6a-8p8c-3m")).title == "Cat 6A patch cord, 3 m"


def test_index_and_html():
    cat = read(SKUS)
    rows = index(cat)
    assert len(rows) == 4 and len(rows[0]) == len(INDEX_HEADER)
    assert index_csv(cat).splitlines()[0].startswith("Part number,Description")
    page = index_html(cat)
    assert '<a href="sheets/KIT-1.svg">KIT-1</a>' in page and "<title>Test catalog" in page


def test_write_puts_the_catalog_in_a_folder(tmp_path):
    pytest.importorskip("reportlab")
    files = write(read(SKUS), tmp_path)
    names = sorted(p.relative_to(tmp_path).as_posix() for p in files)
    assert "catalog.pdf" in names and "index.html" in names
    assert "sheets/KIT-1.svg" in names
    pdf = (tmp_path / "catalog.pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page ") >= 1
    assert write(read(SKUS), tmp_path / "plain", pdf=False)[-1].suffix == ".svg"


def test_the_example_script_builds_its_catalog(tmp_path):
    import importlib.util
    from pathlib import Path

    folder = Path(__file__).resolve().parent.parent / "examples" / "catalog"
    spec = importlib.util.spec_from_file_location("make_catalog", folder / "make_catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main([str(folder / "skus.toml"), str(tmp_path)]) == 0
    assert (tmp_path / "index.html").exists()
    assert len(list((tmp_path / "sheets").glob("*.svg"))) == 6


def test_kits_are_budgeted_at_their_fibers_wavelengths():
    cat = read("""
[[kit]]
name = "OM4 kit"
part_number = "K-MM"
items = ["2LCU-2LCU-OM4-2M-B", "lc-adapter", "2LCU-2LCU-OM4-2M-B"]
[[kit]]
name = "OS2 kit"
part_number = "K-SM"
items = ["2LCU-2LCU-OS2-2M-B", "lc-adapter", "2LCU-2LCU-OS2-2M-B"]
[[kit]]
name = "Given"
part_number = "K-GIVEN"
items = ["2LCU-2LCU-OM4-2M-B"]
wavelengths_nm = [850]
""")
    assert cat.problems == []
    assert [k.wavelengths_nm for k in cat.kits] == [(850, 1300), (1310, 1550), (850,)]
    assert wavelengths_for(cat.kits[0].channel) == (850, 1300)


def test_an_assemblys_error_names_its_part_number():
    with pytest.raises(ValueError, match=r"^MPO24UF-2MPO12UF-OM4-1M-A: legs go with a breakout"):
        from_part_number("mpo24uf-2mpo12uf-om4-1m-a")
    with pytest.raises(ValueError, match=r"^Trunk: legs go with a breakout"):
        from_part_number("MPO24UF-2MPO12UF-OM4-1M-A", name="Trunk")
