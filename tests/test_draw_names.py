"""API consistency (#240): ``stroke`` on lines and rings, titles on every shape, and style, title
and meta on dimensions and soil, with the old names working for one minor version."""

import hashlib
import json
import warnings

import pytest

from ictdesigntools.draw import (
    Arc,
    Dim,
    Drawing,
    Earth,
    Line,
    Meta,
    Ring,
    Style,
    Text,
    standard_layers,
    to_svg,
)
from ictdesigntools.draw.store import SCHEMA, loads
from ictdesigntools.draw.store import _canonical as canonical


@pytest.mark.parametrize("make", [
    lambda **kw: Line(0, 0, 1, 1, **kw),
    lambda **kw: Ring(0, 0, 3, 2, **kw),
])  # fmt: skip
def test_the_old_color_name_still_works_and_warns(make):
    with pytest.warns(DeprecationWarning, match="color.*stroke"):
        old = make(color="#f00")
    assert old.stroke == "#f00" == make(stroke="#f00").stroke
    assert old == make(stroke="#f00")
    with pytest.warns(DeprecationWarning, match="color.*stroke"):
        assert old.color == "#f00"
    with pytest.raises(TypeError, match="both 'color' and 'stroke'"):
        make(color="#f00", stroke="#00f")


def test_the_new_name_takes_the_old_places_and_warns_of_nothing():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert Line(0, 0, 1, 1, "#f00").stroke == "#f00"  # positional, as color was
        assert Ring(0, 0, 3, 2, "#f00").stroke == "#f00"
        d = Drawing().add(Line(0, 0, 5, 0, stroke="#f00"), Ring(9, 9, 3, 2, "#0a0"))
        assert "#f00" in to_svg(d) and "#0a0" in to_svg(d)


def test_arcs_lines_and_text_have_titles_that_hover_in_svg():
    d = Drawing(view=(0, 0, 20, 20)).add(
        Arc(5, 5, 3, 0, 90, title="Bend"),
        Line(0, 0, 9, 9, title="Run"),
        Text(2, 2, "A", 2, title="Label"),
    )  # fmt: skip
    svg = to_svg(d)
    for title in ("Bend", "Run", "Label"):
        assert f"<title>{title}</title>" in svg


def test_a_dimension_takes_a_size_a_style_a_title_and_meta():
    d = Drawing(view=(0, 0, 100, 40), font=3, styles={"big": Style(stroke="#c00", color="#00c")})
    plain = Dim(0, 20, 50, 20, "50", 5)
    d.add(plain, Dim(0, 20, 50, 20, "50", 5, size=6, style="big", title="Width",
                     meta=Meta.of("w1", "dim")))  # fmt: skip
    svg = to_svg(d)
    assert 'font-size="3"' in svg and 'font-size="6"' in svg
    assert svg.count('stroke="#c00"') == 1 and 'fill="#00c"' in svg
    assert "<title>Width</title>" in svg and 'data-id="w1"' in svg
    assert plain.layer == "dimensions" and "dimensions" in standard_layers()


def test_soil_takes_a_style_a_title_and_meta_and_sits_on_the_spaces_layer():
    d = Drawing(view=(0, 0, 60, 40), styles={"clay": Style(stroke="#963", width=0.4)})
    d.add(Earth(0, 0, 50, 30, style="clay", title="Clay", meta=Meta.of("s1")))
    svg = to_svg(d)
    assert 'stroke="#963" stroke-width="0.4"' in svg and "<title>Clay</title>" in svg
    assert 'data-id="s1"' in svg and Earth(0, 0, 1, 1).layer == "spaces"


def test_a_schema_1_file_reads_with_its_old_names_and_keeps_its_hash():
    body = {
        "title": "Old",
        "items": [
            {"type": "Line", "x1": 0, "y1": 0, "x2": 5, "y2": 0, "color": "#f00"},
            {"type": "Ring", "cx": 9, "cy": 9, "r_outer": 3, "r_inner": 2, "color": "#0a0"},
            {"type": "Dim", "x1": 0, "y1": 5, "x2": 5, "y2": 5, "text": "5", "offset": 1},
            {"type": "Earth", "x": 0, "y": 0, "w": 5, "h": 5, "layer": "soil"},
            {"type": "Group", "items": [{"type": "Line", "x1": 0, "y1": 0, "x2": 1, "y2": 1,
                                         "color": "#00f"}]},
        ],
    }  # fmt: skip
    digest = "sha256:" + hashlib.sha256(canonical(body).encode()).hexdigest()
    doc = {"format": "ictdesigntools.drawing", "schema": 1, "library": "0.3.2", "hash": digest,
           "drawing": body}  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        stored = loads(json.dumps(doc))
    line, ring, dim, earth, group = stored.drawing.items
    assert (line.stroke, ring.stroke, group.items[0].stroke) == ("#f00", "#0a0", "#00f")
    assert (dim.layer, earth.layer) == ("DIM", "soil")  # where they were drawn
    assert stored.hash == digest and stored.schema == 1 and SCHEMA == 2
    doc["drawing"]["title"] = "Edited"
    with pytest.raises(Exception, match="hash"):
        loads(json.dumps(doc))
