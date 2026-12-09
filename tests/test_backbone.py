"""Backbone cabling: distance limits, pathway fill, diversity and the riser drawn from it."""

import pytest

from ictdesigntools.schematic.models import from_backbone
from ictdesigntools.schematic.telecom import Link
from ictdesigntools.spaces.backbone import (
    BackboneCable,
    BackboneSpace,
    BuildingBackbone,
    RiserPathway,
    check,
    max_length_m,
    media_family,
)


def tower(diverse=False) -> BuildingBackbone:
    b = BuildingBackbone("T", diverse=diverse)
    b.spaces += [BackboneSpace("ER", 1, kind="entrance-room"), BackboneSpace("TR-2", 2),
                 BackboneSpace("TR-3", 3)]  # fmt: skip
    b.pathways += [RiserPathway("A", "emt", 103), RiserPathway("B", "emt", 103)]
    for f in (2, 3):
        b.cables += [
            BackboneCable(f"BB-{f}A", "ER", f"TR-{f}", "smf-os2", 24, 20, ("A",), 10.5, path="A"),
            BackboneCable(f"BB-{f}B", "ER", f"TR-{f}", "smf-os2", 24, 30, ("B",), 10.5, path="B"),
        ]  # fmt: skip
    return b


def kinds(b):
    return [p.kind for p in check(b).problems]


def test_families_and_limits():
    assert [media_family(m) for m in ("smf-os2", "mmf-om3", "cat6a", "rg-6")] == [
        "smf", "mmf", "copper", ""]  # fmt: skip
    assert media_family("cat3", voice=True) == "copper-voice"
    assert [max_length_m(f) for f in ("smf", "mmf", "copper-voice", "copper", "")] == [
        3000, 2000, 800, 90, None]  # fmt: skip


def test_a_sound_tower():
    r = check(tower(diverse=True))
    assert r.problems == ()
    assert set(r.fills) == {"A", "B"} and all(f.passes for f in r.fills.values())


def test_lengths():
    b = tower()
    b.cables.append(BackboneCable("V", "ER", "TR-3", "cat3", 100, 850, voice=True))
    b.cables.append(BackboneCable("D", "ER", "TR-3", "cat6a", 4, 91))
    b.cables.append(BackboneCable("C", "ER", "TR-3", "rg-6", 1, 5000))
    assert [p.concerns for p in check(b).problems] == ["V", "D"]


def test_fill_and_pathways():
    b = tower()
    b.pathways.append(RiserPathway("S", "emt", 27))
    b.cables += [BackboneCable(f"V{i}", "ER", "TR-2", "cat3", 25, 10, ("S",), 13.0)
                 for i in range(3)]  # fmt: skip
    b.cables.append(BackboneCable("X", "ER", "TR-2", "smf-os2", 12, 10, ("nowhere",)))
    r = check(b)
    assert {p.concerns: p.kind for p in r.problems} == {"X": "pathway", "S": "fill"}
    assert r.fills["S"].fill_pct > r.fills["S"].limit_pct
    b.cables.append(BackboneCable("Y", "ER", "TR-9", "smf-os2", 12, 10))
    with pytest.raises(KeyError, match="TR-9"):
        check(b)


def test_connection_and_diversity():
    b = tower(diverse=True)
    b.spaces.append(BackboneSpace("TR-4", 4))
    assert check(b).about("TR-4")[0].kind == "connect"
    b.cables.append(BackboneCable("BB-4A", "ER", "TR-4", "smf-os2", 24, 30, ("A",), path="A"))
    assert check(b).about("TR-4")[0].message.endswith("one path; diverse backbones need two.")
    b.cables.append(BackboneCable("BB-4B", "ER", "TR-4", "smf-os2", 24, 30, ("A",), path="B"))
    assert "share A" in check(b).about("TR-4")[0].message
    b.cables[-1].pathways = ("B",)
    assert check(b).problems == ()
    # Without diverse=True one path is enough.
    b = tower()
    b.cables = [c for c in b.cables if c.path == "A"]
    assert check(b).problems == ()
    # A building needs its main cross-connect.
    b.spaces[0].kind = "telecommunications-room"
    assert "connect" in kinds(b)
    b.spaces[0].main = True
    assert b.main_space is b.spaces[0] and "connect" not in kinds(b)


def test_riser():
    b = tower(diverse=True)
    b.cables[-1].pathways = ("A",)  # BB-3B up the A riser
    d = from_backbone(b)
    links = [e for e in d.elements if isinstance(e, Link)]
    assert len(links) == 3 * len(b.cables)  # across, up and across again
    assert {e.id for e in links if e.id} == {c.name for c in b.cables}
    assert {e.id for e in d.elements if e.kind == "patch-panel"} == {"xc-ER", "xc-TR-2",
                                                                       "xc-TR-3"}  # fmt: skip
    flags = [e.text for e in d.elements if e.layer_name == "checks"]
    assert any("TR-3's paths share A" in t for t in flags)
    texts = [getattr(e, "text", "") for e in d.elements]
    assert "MC" in texts and "BB-3B" in texts and "path B" in texts
