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
    assert {"adapter", "cassette", "splitter", "fusion-splice", "mechanical-splice"} == {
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


def test_cables_take_their_jacket_colour():
    from ictdesigntools.cabling.splices import jacket

    d = channel_drawing(Channel((assembly("lc-lc-duplex-os2-3m"),)))
    used = {it.style for it in d.items if isinstance(it, (Line, Polyline))}
    assert "cable-smf-os2" in used and d.styles["cable-smf-os2"].stroke == jacket("smf-os2")[1]
    assert jacket("mmf-om3")[0] == "Aqua" and jacket("cat6") is None
