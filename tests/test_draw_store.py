"""Storing drawings: a lossless, canonical round trip, revisions, hashes, schemas and SVG."""

import json

import pytest

from ictdesigntools.draw import (
    Component,
    Dim,
    Drawing,
    Earth,
    Group,
    Hatch,
    Layer,
    Line,
    Meta,
    Polygon,
    Rect,
    Ring,
    Style,
    Text,
    Use,
    rotate,
    to_svg,
    translate,
)
from ictdesigntools.draw.diff import compare
from ictdesigntools.draw.store import (
    SCHEMA,
    Revision,
    StoreError,
    content_hash,
    dumps,
    from_dict,
    load,
    loads,
    save,
    svg_with_model,
    to_dict,
)


def sample() -> Drawing:
    port = Component("port", (Rect(0, 0, 4, 4, stroke="#000"), Text(2, 2, "1", 1.5)), "A port")
    panel = Component("panel", (Use(port, translate(2, 2)), Use(port, translate(8, 2))))
    d = Drawing(view=(0, 0, 200, 100), title="Sample", units="mm", stroke=0.25,
                layers={"equipment": Layer(5, label="Equipment"),
                        "cabling": Layer(3, visible=False, locked=True)},
                styles={"tray": Style(fill="#eee", stroke="#333", opacity=0.5, layer="pathways",
                                      hatch=Hatch("ANSI31", 2.0, outline=True))})  # fmt: skip
    return d.add(
        Group(
            (
                Use(panel, title="Panel 1", meta=Meta.of("p1", "panel", rack="R1")),
                Rect(0, 0, 20, 8, rx=1, style="tray"),
            ),
            rotate(90, 10, 4),
            layer="equipment",
            meta=Meta.of("rack-1", "rack"),
        ),  # fmt: skip
        Line(0, 50, 100, 50, stroke="#00f", dash=True, arrow="both", layer="cabling"),
        Polygon(((0, 0), (10, 0), (5, 8.66)), fill="#f00"),
        Ring(50, 50, 10, 8, "#fa0", edge="#000", cad_color=True),
        Dim(0, 90, 100, 90, "100", 5),
        Earth(0, 60, 40, 20, holes=((5, 65, 10, 10),)),
        Text(100, 10, "Ünïcode · 1/3 ×", 3.5, anchor="start", rotate=12.5),
    )


class TestRoundTrip:
    def test_every_kind_of_content_comes_back_the_same(self):
        d = sample()
        back = loads(dumps(d)).drawing
        assert to_dict(back) == to_dict(d)
        assert back.items[1:] == d.items[1:]  # the rotated group differs only by float noise
        assert back.layers == d.layers and list(back.layers) == list(d.layers)
        assert back.styles == d.styles
        assert (back.view, back.title, back.stroke) == (d.view, d.title, d.stroke)
        assert to_svg(back) == to_svg(d)
        assert not compare(d, back)

    def test_components_are_written_once_and_placed_by_name(self):
        data = to_dict(sample())
        assert [c["name"] for c in data["components"]] == ["port", "panel"]
        assert data["items"][0]["items"][0]["component"] == "panel"

    def test_defaults_are_left_out(self):
        assert to_dict(Drawing().add(Rect(0, 0, 1, 1))) == {
            "items": [{"type": "Rect", "h": 1, "w": 1, "x": 0, "y": 0}],
            "view": [0, 0, 100, 100]}  # fmt: skip

    def test_the_same_drawing_gives_the_same_bytes_and_hash(self):
        assert dumps(sample()) == dumps(sample())
        assert content_hash(sample()) == content_hash(sample())
        other = sample().add(Line(0, 0, 1, 1))
        assert content_hash(other) != content_hash(sample())

    def test_numbers_are_rounded_to_a_millionth(self):
        d = Drawing().add(Line(0.1 + 0.2, 0, 1 / 3, -0.0))
        (line,) = to_dict(d)["items"]
        assert (line["x1"], line["x2"], line["y2"]) == (0.3, 0.333333, 0)
        assert content_hash(d) == content_hash(Drawing().add(Line(0.3, 0, 0.3333333, 0)))

    def test_from_dict_reads_to_dict(self):
        d = sample()
        assert to_dict(from_dict(to_dict(d))) == to_dict(d)


class TestFiles:
    def test_header_and_revision(self):
        rev = Revision("B", issued="2026-12-09", by="EL", note="Row D", parent="sha256:abc")
        doc = json.loads(dumps(sample(), rev))
        assert (doc["format"], doc["schema"]) == ("ictdesigntools.drawing", SCHEMA)
        assert doc["hash"] == content_hash(sample())
        assert doc["revision"] == {"name": "B", "issued": "2026-12-09", "by": "EL",
                                   "note": "Row D", "parent": "sha256:abc"}  # fmt: skip
        stored = loads(dumps(sample(), rev))
        assert stored.revision == rev and stored.library and stored.hash == doc["hash"]

    def test_save_and_load_json_and_svg(self, tmp_path):
        for name in ("rev-a.json", "rev-a.svg"):
            path = save(sample(), tmp_path / name, Revision("A"))
            stored = load(path)
            assert stored.revision.name == "A" and to_dict(stored.drawing) == to_dict(sample())
        svg = (tmp_path / "rev-a.svg").read_text()
        assert svg.startswith("<?xml") and 'id="ictdesigntools-model"' in svg

    def test_compare_reads_stored_files(self, tmp_path):
        old = save(sample(), tmp_path / "a.json")
        new = sample().add(Rect(150, 50, 10, 10, title="New"))
        save(new, tmp_path / "b.svg")
        diff = compare(old, str(tmp_path / "b.svg"))
        assert [c.label for c in diff.changes] == ["New"]
        assert compare(load(old), load(tmp_path / "b.svg")).changes == diff.changes

    def test_a_model_with_cdata_ends_in_its_text_survives_an_svg(self):
        d = Drawing().add(Text(0, 0, "a ]]> b", 2))
        assert loads(svg_with_model(d).decode()).drawing.items == d.items

    def test_errors(self, tmp_path):
        with pytest.raises(StoreError, match="Not a stored drawing"):
            loads("{}")
        with pytest.raises(StoreError, match="Not a stored drawing"):
            loads("not json")
        doc = json.loads(dumps(sample()))
        doc["drawing"]["title"] = "Edited"
        with pytest.raises(StoreError, match="hash"):
            loads(json.dumps(doc))
        doc = json.loads(dumps(sample()))
        doc["schema"], doc["library"] = SCHEMA + 1, "9.0"
        with pytest.raises(
            StoreError, match=rf"schema {SCHEMA + 1}, written by ictdesigntools 9\.0"
        ):
            loads(json.dumps(doc))
        doc = json.loads(dumps(Drawing().add(Line(0, 0, 1, 1))))
        doc["drawing"]["items"][0]["type"], doc["hash"] = "Hologram", ""
        with pytest.raises(StoreError, match="Unknown type 'Hologram'"):
            loads(json.dumps(doc))
        with pytest.raises(StoreError, match="doesn't carry"):
            loads("<svg></svg>")
        with pytest.raises(StoreError, match="Can't store"):
            dumps(Drawing().add(object()))


class TestChangeLog:
    def test_the_log_is_plain_data_naming_both_revisions(self):
        old, new = sample(), sample().add(Rect(150, 50, 10, 10, title="New"))
        log = compare(old, new).log()
        assert (log["old"], log["new"]) == (content_hash(old), content_hash(new))
        assert log["totals"] == {"added": 1, "removed": 0, "changed": 0, "moved": 0}
        assert log["changes"][0]["areas"] == [[150, 50, 160, 60]]
        json.dumps(log)  # serializable

    def test_a_move_is_logged_with_how_it_moved(self):
        old = Drawing().add(Rect(0, 0, 10, 4, stroke="#000", title="R1"))
        new = Drawing().add(Rect(100, 0, 10, 4, stroke="#000", title="R1"))
        (entry,) = compare(old, new).log()["changes"]
        assert entry["motion"] == {"dx": 100, "dy": 0, "rotate_deg": 0.0, "scale": 1.0,
                                   "description": "100 mm right"}  # fmt: skip
