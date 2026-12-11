import math
from dataclasses import replace

import pytest

from ictdesigntools.cabling.assemblies import End, assembly
from ictdesigntools.cabling.channels import (
    Bulk,
    Channel,
    Equipment,
    Part,
    channel_drawing,
)
from ictdesigntools.draw import Dim, Line, Polyline, Text, to_svg
from ictdesigntools.draw.dxf import to_dxf
from ictdesigntools.optical.media import FiberError
from ictdesigntools.parts.joins import join, join_side, joins

LC = assembly("lc-lc-duplex-om4-2m")
TRUNK = replace(assembly("mpo12-trunk-om4-15m"), name="Trunk 45 m", length=45,
                a=End("mpo", "", "pinned"), b=End("mpo", "", "pinned"))  # fmt: skip


def structured() -> Channel:
    return Channel((
        Equipment("Leaf", "lc", ports=2),
        LC,
        Part("cassette-mpo12-lc12", panel="1DC.AD02-40"),
        TRUNK,
        Part("cassette-mpo12-lc12", panel="1DC.AG13-40"),
        LC,
        Equipment("Server", "lc", ports=2),
    ), name="Leaf to server")  # fmt: skip


def spliced() -> Channel:
    return Channel((
        Equipment("OLT", "sc", polish="apc"),
        Bulk("Pigtail", "smf-os2", 2, a=End("sc", "apc")),
        Part("fusion-splice-40"),
        Bulk("Feeder", "smf-os2", 1200, outside_plant=True),
        Part("fusion-splice-40"),
        Bulk("Pigtail", "smf-os2", 2, b=End("sc", "apc")),
        Part("plc-splitter-1x8"),
    ))  # fmt: skip


def test_join_library():
    assert {"adapter", "cassette", "splitter", "fusion-splice", "mechanical-splice", "jack"} == {
        j.kind for j in joins().values()
    }
    for j in joins().values():
        assert j.source and set(j.schematic) <= set(type(j).__dataclass_fields__)
        assert (j.splices > 0) == j.splice
    assert join("mpo-adapter-ku-ku").keying == "KU-KU"
    assert join("cassette-mpo12-lc12-u1").transition == "U1"
    with pytest.raises(ValueError):
        join("nope")
    assert join_side("lc-adapter", (0.0,), (0.0,)).items


def test_structured_channel_checks_and_budget():
    ch = structured()
    assert ch.problems() == []
    assert ch.flipped(2) and not ch.flipped(4)  # the first cassette faces its LC side left
    assert ch.length_m == pytest.approx(49.22)
    rows = {r.what: r.db for r in ch.loss(850)}
    assert rows["Mated pairs, 4 × 0.75 dB"] == 3.0
    assert rows["Fiber, 49 m"] == pytest.approx(0.049 * 3.5)


def test_spliced_channel():
    ch = spliced()
    assert ch.problems() == []
    assert ch.length_m == pytest.approx(1204.1)  # splice sleeves add no length
    rows = {r.what: r.db for r in ch.loss(1310)}
    assert rows["Splices, 2 × 0.3 dB"] == pytest.approx(0.6)
    assert rows["PLC splitter 1:8"] == 10.7
    assert rows["Fiber, 1204 m"] == pytest.approx(1.2 * 0.5 + 0.004 * 1.0)
    assert ch.total_loss(1310) == pytest.approx(sum(rows.values()))


def test_problems():
    kinds = lambda ch: [p.kind for p in ch.problems()]  # noqa: E731
    assert kinds(Channel((LC, LC))) == ["mating"]
    assert kinds(Channel((Part("lc-adapter"), Part("lc-adapter")))) == ["mating"]
    assert kinds(Channel((LC, Part("sc-adapter"), LC))) == ["connector", "connector"]
    assert kinds(Channel((Equipment("X", "lc"), LC))) == ["count"]
    assert kinds(Channel((LC, Part("fusion-splice-40"), LC))) == ["splice", "splice"]
    apc = replace(assembly("lc-lc-duplex-os2-3m"), a=End("lc", "apc"), b=End("lc", "apc"))
    upc = assembly("lc-lc-duplex-os2-3m")
    assert kinds(Channel((apc, Part("lc-adapter"), upc))) == ["polish"]
    assert Channel((LC, Part("lc-adapter"), LC)).count(1) == 2  # one adapter per plug


def test_drawing_scales_coils_and_dims():
    d = channel_drawing(structured(), wavelength_nm=850)
    texts = [it.text for it in d.items if isinstance(it, Text)]
    assert "40 m coiled" in texts  # 5 m drawn, the rest wound up
    dims = [it for it in d.items if isinstance(it, Dim)]
    assert [x.text for x in dims] == ["2 m", "45 m", "2 m", "Channel 49.22 m"]
    assert texts.count("Not to scale") == 1  # one note for the whole drawing
    assert any(t.startswith("Loss at 850 nm") for t in texts)
    every = channel_drawing(structured(), dims="all")
    assert len([it for it in every.items if isinstance(it, Dim)]) == 6  # two cassettes too
    none = channel_drawing(structured(), dims="none")
    assert [x.text for x in none.items if isinstance(x, Dim)] == ["Channel 49.22 m"]
    some = channel_drawing(structured(), dims={1})
    assert [x.text for x in some.items if isinstance(x, Dim)] == ["2 m", "Channel 49.22 m"]
    # Short runs are drawn to scale: a 2 m cord spans 40 mm of drawing at 1:50 plus its plugs.
    assert dims[0].x2 - dims[0].x1 == pytest.approx(2 * 20 + 2 * 32, abs=1)


def test_breakout_and_splice_drawings_render():
    brk = Channel((Equipment("Switch", "mpo"), assembly("mpo8-lc-breakout-os2-5m"),
                   Equipment("Servers", "lc", ports=8)))  # fmt: skip
    assert brk.problems() == []
    d = channel_drawing(brk)
    assert sum(isinstance(it, Polyline) and it.style == "leg-smf-os2" for it in d.items) == 8
    for ch in (brk, spliced()):
        d = channel_drawing(ch, wavelength_nm=1310)
        assert "<svg" in to_svg(d) and to_dxf(d)


def test_mated_pairs_can_take_an_attenuation_grade():
    ch = structured()
    rows = {r.what: r.db for r in ch.loss(850, grade="Bm")}
    assert rows["Mated pairs, grade Bm, 4 × 0.6 dB"] == pytest.approx(2.4)
    assert ch.total_loss(850, "Bm") == pytest.approx(ch.total_loss(850) - 4 * (0.75 - 0.6))
    with pytest.raises(ValueError, match="not a defined attenuation grade"):
        ch.loss(850, grade="A")


def _array_channel(cassette: str, trunk_polarity: str = "B", polish: str = "") -> Channel:
    end = End("mpo", polish, "pinned")
    trunk = replace(TRUNK, polarity=trunk_polarity, a=end, b=end)
    return Channel((LC, Part(cassette), trunk, Part(cassette), LC))


def test_polarity_through_the_channel():
    b = _array_channel("cassette-mpo12-lc12").polarity()
    assert b.method == "B" and b.descriptor() == "B / Type-B / KU-KU / M-M"
    assert b.pairs()[0] == (1, 6)  # Type-A cassettes on a Type-B link flip the ports
    u1 = _array_channel("cassette-mpo12-lc12-u1").polarity()
    assert u1.method == "U1" and all(a == z for a, z in u1.pairs())
    assert _array_channel("cassette-mpo12-lc12").problems() == []
    # A Type-A trunk between method-B cassettes lands transmit on transmit.
    kinds = [p.kind for p in _array_channel("cassette-mpo12-lc12", "A").problems()]
    assert kinds == ["polarity"]
    # APC trunks need key-up to key-down rear adapters.
    kinds = [p.kind for p in _array_channel("cassette-mpo12-lc12", polish="apc").problems()]
    assert set(kinds) == {"polish"}
    assert _array_channel("cassette-mpo12-lc12-u1", polish="apc").problems() == []
    assert structured().polarity() is not None and spliced().polarity() is None


def test_drawing_names_the_polarity_method():
    d = channel_drawing(_array_channel("cassette-mpo12-lc12-u1"))
    assert any(isinstance(t, Text) and "U1 / Type-B / KU-KD" in t.text for t in d.items)


def test_a_duplex_path_crosses_one_adapter_of_each_pair():
    cord = assembly("lc-lc-duplex-os2-3m")
    ch = Channel((
        Equipment("Switch A", "lc", ports=2), cord, Part("lc-adapter"),
        replace(cord, length=1000), Part("lc-adapter"), cord,
        Equipment("Switch B", "lc", ports=2),
    ))  # fmt: skip
    assert ch.count(2) == 2  # two adapters side by side, one per fiber
    rows = {r.what: r.db for r in ch.loss(1310)}
    assert rows["Mated pairs, 2 × 0.75 dB"] == 1.5


def test_cables_take_their_jacket_color():
    from ictdesigntools.cabling.splices import jacket

    d = channel_drawing(Channel((assembly("lc-lc-duplex-os2-3m"),)))
    used = {it.style for it in d.items if isinstance(it, (Line, Polyline))}
    assert "cable-smf-os2" in used and d.styles["cable-smf-os2"].stroke == jacket("smf-os2")[1]
    assert jacket("mmf-om3")[0] == "Aqua" and jacket("cat6") is None


# --- twisted pair ------------------------------------------------------------------------------

CU_CORD = assembly("cat6a-8p8c-3m")


def copper(horizontal="cat6a", length_m=85, outlet="cat6a-jack") -> Channel:
    return Channel((
        Equipment("Switch", "8p8c"),
        CU_CORD,
        Part("cat6a-jack", panel="AD02-01"),
        Bulk("Horizontal", horizontal, length_m),
        Part(outlet, label="Outlet"),
        CU_CORD,
        Equipment("PC", "8p8c"),
    ))  # fmt: skip


def test_a_copper_channel_mates_through_its_jacks():
    ch = copper()
    assert ch.problems() == []
    assert ch.flipped(4) and not ch.flipped(2)  # the outlet's socket faces the cord
    assert ch.copper_connections == 2
    assert [s.is_cord for s in ch.copper_spans()] == [True, False, True]


def test_copper_check_picks_channel_or_permanent_link():
    check = copper().copper_check()
    assert check.limits.link == "channel" and check.passes
    pl = Channel((Part("cat6a-jack"), Bulk("H", "cat6a", 80), Part("cat6a-jack")))
    assert pl.problems() == []
    assert pl.copper_check().limits.link == "permanent-link"
    assert pl.copper_check().connections == 2
    with pytest.raises(ValueError, match="no twisted-pair"):
        structured().copper_check()


def test_copper_problems_weakest_part_and_length():
    assert [p.message for p in copper(outlet="cat5e-jack").problems()] == [
        "Item 5 is Category 5e, below the Category 6A cable: a channel performs at its "
        "weakest part."]  # fmt: skip
    assert [p.message for p in copper(length_m=95).problems()] == [
        "Horizontal cable is 95 m; at most 90 m."]  # fmt: skip
    # Cat 6 horizontal with Cat 6A cords: the check is at the weakest cable's category
    assert copper(horizontal="cat6").copper_check().category.name == "Category 6"
    assert copper(horizontal="cat6").problems() == []  # a Category 6 channel, made well
    short = copper(horizontal="cat6").copper_check(target="Cat 6A").failures
    assert short[0] == "Category 6 is below Category 6A: a channel performs at its weakest part."


def test_bare_wire_must_be_punched_down():
    ch = Channel((Equipment("S", "8p8c"), CU_CORD, Part("rj45-coupler"), Bulk("H", "cat6a", 20)))
    loose = Channel((Equipment("S", "8p8c"), CU_CORD, Bulk("H", "cat6a", 20)))
    assert ch.problems()[0].kind == "splice" and "punch it down" in ch.problems()[0].message
    assert "Two plugs" not in loose.problems()[0].message
    assert "punch it down" in loose.problems()[0].message


def test_fiber_and_copper_do_not_mix():
    ch = Channel((Equipment("S", "lc", ports=2), LC, Part("rj45-coupler"), CU_CORD))
    assert "media" in {p.kind for p in ch.problems()}


def test_copper_loss_by_frequency_and_fiber_loss_skips_copper_parts():
    ch = copper()
    rows = ch.loss(mhz=500)
    assert [r.items for r in rows] == [(1, 5), (3,), (2, 4)]
    assert round(ch.total_loss(mhz=500), 2) == round(sum(r.db for r in rows), 2)
    assert ch.loss(1310) == []  # no fiber, and its jacks are not fiber mated pairs
    with pytest.raises(ValueError, match="no twisted-pair"):
        structured().loss(mhz=100)


def test_copper_channel_drawing():
    d = channel_drawing(copper(), mhz=500)
    texts = [t.text for t in d.items if isinstance(t, Text)]
    assert "Insertion loss at 500 MHz (TIA-568.2-D limits)" in texts
    assert "Connections, 2 × 0.45 dB" in texts
    assert "<svg" in to_svg(d)


def test_jacks_are_copper_joins():
    for slug in ("cat5e-jack", "cat6-jack", "cat6a-jack"):
        j = join(slug)
        assert (j.kind, j.a, j.b, j.connections) == ("jack", "8p8c", "wire", 1)
        assert j.category == slug.removesuffix("-jack")
        assert join_side(slug, (0.0,), (0.0,)).items


def test_drawing_puts_cables_under_equipment_on_layers():
    tree = channel_drawing(structured(), wavelength_nm=850).layer_tree()
    assert [n.name for n in tree] == ["cabling", "equipment", "notes"]
    subs = [s.name for s in tree[0].sublayers]  # annotations go with what they annotate
    assert subs == ["cabling/labels", "cabling/dimensions", "cabling/notes"]
    assert [s.name for s in tree[1].sublayers] == ["equipment/labels"]


def test_loss_by_fiber_category():
    ch = spliced()
    rows = ch.loss(1550, fiber="G.652.D")
    assert rows[0].what == "Fiber, ITU-T G.652.D, 1204 m"
    assert rows[0].db == pytest.approx(1.204 * 0.30)
    assert ch.total_loss(1550, fiber="B1.3") == pytest.approx(sum(r.db for r in rows))
    # Without a category, the ANSI/TIA-568.3 family maxima apply, outside plant included.
    assert ch.loss(1550)[0].what == "Fiber, 1204 m"
    with pytest.raises(FiberError, match="multi-mode fiber, but item 1 is single-mode"):
        ch.loss(1310, fiber="OM4")


def test_reflections_and_return_loss():
    ch = structured()
    found = ch.reflections()
    assert [(r.item, r.return_loss_db) for r in found] == [(2, 20), (2, 20), (4, 20), (4, 20)]
    assert ch.return_loss_db() == pytest.approx(20 - 10 * math.log10(4))
    pon = spliced().reflections()
    assert [r.what for r in pon] == [
        "Fusion splice, 40 mm sleeve", "Fusion splice, 40 mm sleeve",
        "PLC splitter 1:8, mated pair (APC)", "PLC splitter 1:8, mated pair (APC)",
        "PLC splitter 1:8",
    ]  # fmt: skip
    assert spliced().return_loss_db() == pytest.approx(39.91, abs=0.01)
    upc = Channel((
        Equipment("A", "lc", ports=2), assembly("lc-lc-duplex-os2-3m"), Part("lc-adapter"),
        assembly("lc-lc-duplex-os2-3m"), Equipment("B", "lc", ports=2),
    ))  # fmt: skip
    assert [(r.what, r.return_loss_db) for r in upc.reflections()] == [
        ("LC adapter, mated pair (UPC)", 40)
    ]
    with pytest.raises(ValueError, match="no fiber parts"):
        Channel((Equipment("A", "lc"), assembly("lc-lc-duplex-os2-3m"),
                 Equipment("B", "lc"))).return_loss_db()  # fmt: skip


def test_every_fiber_join_has_a_return_loss_but_mechanical_splices():
    for j in joins().values():
        fiber = j.kind in ("adapter", "cassette", "splitter") and j.slug != "rj45-coupler"
        assert bool(j.mated_return_loss_db) == fiber, j.slug
        if fiber or j.return_loss_db is not None:
            assert j.return_loss_source, j.slug
    assert join("fusion-splice-60").return_loss_db == 90
    # Unknown is None, never 0 dB (which would be total reflection).
    assert join("mechanical-splice").return_loss_db is None
    assert join("cat6a-jack").mated_return_loss(False) is None
    assert join("lc-adapter").return_loss_db is None
    assert join("sc-adapter").mated_return_loss(False, "pc") == 40
