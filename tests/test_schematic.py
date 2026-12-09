import itertools
import xml.etree.ElementTree as ET

import pytest

import ictdesigntools.schematic as sch
from ictdesigntools.cabling.assemblies import assembly
from ictdesigntools.cabling.channels import Channel, Equipment, Part
from ictdesigntools.copper.poe import Port, budget
from ictdesigntools.copper.poe import Switch as PoeSwitch
from ictdesigntools.draw import Group, Text
from ictdesigntools.draw.shapes import Circle
from ictdesigntools.schematic import (
    UPS,
    Arrow,
    Battery,
    Box,
    Breaker,
    Cabinet,
    Carrier,
    Disconnect,
    Dot,
    Element2Term,
    Fuse,
    Gap,
    Generator,
    Ground,
    Label,
    Line,
    Link,
    Outlet,
    Panelboard,
    PatchPanel,
    RackPDU,
    Room,
    Schematic,
    SchematicError,
    SpliceClosure,
    Switch,
    TransferSwitch,
    Transformer,
    Utility,
)
from ictdesigntools.schematic.models import from_channel, from_poe, from_rack_power
from ictdesigntools.schematic.telecom import Route
from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type


def close(p, q):
    return p == pytest.approx(q, abs=1e-6)  # anchors are rounded to a micrometer


# --- chaining and direction ----------------------------------------------------------------


def test_elements_chain_from_where_the_last_one_ended():
    d = Schematic(unit_mm=10)
    a = d.add(Line())
    b = d.add(Line())
    assert a.start == (0.0, 0.0) and a.end == (10.0, 0.0)
    assert b.start == a.end and b.end == (20.0, 0.0)
    assert d.here == (20.0, 0.0)


@pytest.mark.parametrize(
    ("method", "end"),
    [("right", (10, 0)), ("up", (0, -10)), ("left", (-10, 0)), ("down", (0, 10))],
)
def test_directions_are_as_on_the_page(method, end):
    d = Schematic()
    line = d.add(getattr(Line(), method)())
    assert close(line.end, end)


def test_theta_is_counter_clockwise_from_right():
    d = Schematic()
    line = d.add(Line().theta(45).length(10))
    assert close(line.end, (7.0710678, -7.0710678))


def test_direction_carries_on_to_the_next_element():
    d = Schematic()
    d += Line().down()
    line = d.add(Line())
    assert close(line.end, (0, 20))


def test_at_starts_elsewhere_and_offsets():
    d = Schematic()
    line = d.add(Line().at((5, 5), dx_mm=1, dy_mm=-1))
    assert line.start == (6.0, 4.0)


def test_length():
    d = Schematic()
    assert d.add(Line().length(25)).end == (25.0, 0.0)
    with pytest.raises(SchematicError, match="positive"):
        Line().length(0)


def test_to_reaches_any_point():
    d = Schematic()
    line = d.add(Line().to((3, 4)))
    assert close(line.end, (3, 4))
    assert d.theta == pytest.approx(360 - 53.130102, abs=1e-6)


def test_tox_and_toy_keep_the_direction():
    d = Schematic()
    d.move_to((2, 2))
    assert close(d.add(Line().right().tox(30)).end, (30, 2))
    assert close(d.add(Line().down().toy((0, 12))).end, (30, 12))


def test_tox_behind_turns_the_element_around():
    d = Schematic()
    line = d.add(Line().right().tox(-15))
    assert close(line.end, (-15, 0)) and d.theta == 180


def test_tox_across_its_direction_is_refused():
    with pytest.raises(SchematicError, match="turn the element"):
        Schematic().add(Line().up().tox(5))


def test_to_its_own_start_is_refused():
    with pytest.raises(SchematicError, match="start point"):
        Schematic().add(Line().to((0, 0)))


def test_anchor_puts_a_named_point_at_the_start():
    d = Schematic()
    line = d.add(Line().right().length(10).anchor("end").at((50, 0)))
    assert line.start == (40.0, 0.0) and line.end == (50.0, 0.0)


def test_drop_and_hold_choose_where_the_chain_goes_on():
    d = Schematic()
    box = d.add(Box("A").down().drop("east"))
    assert d.here == box.east
    d.add(Line().hold())
    assert d.here == box.east


def test_push_and_pop():
    d = Schematic()
    d += Line()
    d.push()
    d += Line().up()
    assert d.theta == 90
    d.pop()
    assert d.here == (10.0, 0.0) and d.theta == 0
    with pytest.raises(SchematicError, match="push"):
        d.pop()


def test_move():
    d = Schematic()
    d.move(3, 4)
    assert d.here == (3.0, 4.0)


# --- blocks ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "entered", "left"),
    [
        ("right", "west", "east"),
        ("left", "east", "west"),
        ("down", "north", "south"),
        ("up", "south", "north"),
    ],  # fmt: skip
)
def test_a_box_is_entered_and_left_by_its_direction(method, entered, left):
    d = Schematic()
    d.move_to((100, 100))
    box = d.add(getattr(Box("Switch"), method)())
    assert box.anchors[entered] == (100.0, 100.0)
    assert d.here == box.anchors[left]


def test_a_box_fits_its_text_to_half_a_millimeter():
    d = Schematic(unit_mm=10, font_mm=2.5)
    box = d.add(Box("A rather long name"))
    w = box.east[0] - box.west[0]
    assert w * 2 == int(w * 2) and w > 10
    tall = d.add(Box("one\ntwo\nthree"))
    assert tall.south[1] - tall.north[1] == pytest.approx(2.5 * 3.4 + 4)


def test_a_box_keeps_a_given_size_and_its_text_upright():
    d = Schematic()
    box = d.add(Box("TR-1", w_mm=30, h_mm=20).theta(30))
    assert box.se[0] - box.nw[0] == 30 and box.se[1] - box.nw[1] == 20
    assert box.placed.group.transform.b == 0  # not turned


def test_boxes_have_no_reach():
    with pytest.raises(SchematicError, match="two-terminal"):
        Schematic().add(Box("A").tox(20))


def test_dots_and_labels_do_not_move_the_chain():
    d = Schematic()
    d += Line()
    dot = d.add(Dot())
    d.add(Label("note").at((50, 50)))
    assert dot.center == (10.0, 0.0) and d.here == (10.0, 0.0)


def test_an_open_dot_is_a_terminal():
    d = Schematic()
    dot = d.add(Dot(open=True))
    assert dot.placed.group.items[0].style == "terminal"


def test_label_alignment_is_checked():
    with pytest.raises(SchematicError, match="align"):
        Label("x", align="left")


def test_a_gap_draws_nothing_but_moves_on():
    d = Schematic()
    gap = d.add(Gap().label("spare"))
    assert gap.placed.group.items == () and d.here == (10.0, 0.0)
    assert [t.text for t in gap.placed.labels] == ["spare"]


def test_an_arrow_points_at_its_end_or_both():
    d = Schematic()
    assert d.add(Arrow()).placed.group.items[0].arrow == "end"
    assert d.add(Arrow(double=True)).placed.group.items[0].arrow == "both"


# --- anchors and errors ----------------------------------------------------------------------


def test_anchors_are_read_once_placed():
    line = Line()
    with pytest.raises(SchematicError, match="not placed"):
        _ = line.end
    Schematic().add(line)
    with pytest.raises(AttributeError, match="no anchor 'north'"):
        _ = line.north


def test_an_unknown_anchor_is_named_in_the_error():
    with pytest.raises(SchematicError, match=r"no anchor 'top'.*north"):
        Schematic().add(Box("A").anchor("top"))
    with pytest.raises(SchematicError, match="no anchor"):
        Schematic().add(Line().drop("middle"))


def test_an_element_is_placed_once():
    d = Schematic()
    line = d.add(Line())
    with pytest.raises(SchematicError, match="already placed"):
        d.add(line)


def test_ids_are_unique():
    d = Schematic()
    d += Box("A", id="a")
    with pytest.raises(SchematicError, match="id 'a'"):
        d += Box("B", id="a")


def test_bad_sizes_and_places_are_refused():
    with pytest.raises(SchematicError):
        Schematic(unit_mm=0)
    with pytest.raises(SchematicError, match="label place"):
        Line().label("x", "above")


# --- labels ------------------------------------------------------------------------------------


def _labels(el):
    return [(t.text, t.x, t.y, t.anchor) for t in el.placed.labels]


def test_labels_go_above_lines_across_and_beside_lines_down():
    d = Schematic(font_mm=2.5)
    across = d.add(Line().right().label("A"))
    down = d.add(Line().down().label("B"))
    (_, x, y, _), = _labels(across)  # fmt: skip
    assert x == 5 and y < 0
    (_, x, y, anchor), = _labels(down)  # fmt: skip
    assert x > 10 and anchor == "start"


@pytest.mark.parametrize("loc", ["top", "bottom", "left", "right", "center"])
def test_labels_go_where_they_are_told_whatever_the_direction(loc):
    d = Schematic()
    box = d.add(Box("X", w_mm=20, h_mm=10).theta(77).label("L", loc))
    (_, x, y, anchor), = [lab for lab in _labels(box) if lab[0] == "L"]  # fmt: skip
    x0, y0 = box.nw
    x1, y1 = box.se
    where = {
        "top": y < y0,
        "bottom": y > y1,
        "left": x < x0 and anchor == "end",
        "right": x > x1 and anchor == "start",
        "center": x0 < x < x1 and y0 < y < y1,
    }
    assert where[loc]


def test_labels_at_one_place_stack_outward_and_lines_split():
    d = Schematic()
    line = d.add(Line().label("first").label("second\nthird"))
    ys = {text: y for text, _, y, _ in _labels(line)}
    assert ys["second"] < ys["third"] < ys["first"] < 0


def test_label_offset_moves_it_out():
    d = Schematic()
    near = d.add(Line().label("a"))
    far = d.add(Line().label("a", ofst_mm=3))
    assert far.placed.labels[0].y == pytest.approx(near.placed.labels[0].y - 3)


def test_constructor_label():
    d = Schematic()
    assert [t.text for t in d.add(Line("400 A")).placed.labels] == ["400 A"]


# --- layers, styles and meta -----------------------------------------------------------------


def test_elements_go_on_standard_layers_with_labels_on_sublayers():
    d = Schematic()
    box = d.add(Box("UPS", layer="power").label("80 kVA"))
    line = d.add(Line().label("feed"))
    cab = d.add(Box("A01"))
    assert box.placed.group.layer == "power"
    assert {t.layer for t in box.placed.labels} == {"power/labels"}
    assert line.placed.group.layer == "cabling" and cab.placed.group.layer == "equipment"
    names = [n.name for n in d.drawing().layer_tree()]
    assert names == ["equipment", "power", "cabling"]


def test_a_layer_can_be_set_by_chaining():
    d = Schematic()
    assert d.add(Line().layer("power")).placed.group.layer == "power"


def test_a_free_label_is_on_its_own_layer():
    d = Schematic()
    note = d.add(Label("Note"))
    assert note.placed.labels[0].layer == "labels"


def test_meta_carries_id_kind_and_data():
    d = Schematic()
    box = d.add(Box("UPS-A", id="ups-a", kva=80))
    meta = box.placed.group.meta
    assert (meta.id, meta.kind, dict(meta.data)) == ("ups-a", "box", {"kva": "80"})
    assert not d.add(Line()).placed.group.meta


def test_styles_override_the_defaults():
    from ictdesigntools.draw import Style

    d = Schematic(styles={"box": Style(fill="#eef")})
    s = d.drawing().styles["box"]
    assert s.fill == "#eef" and s.stroke is not None
    assert d.drawing().styles["wire"].stroke


def test_the_drawing_is_framed_with_the_margin():
    d = Schematic(margin_mm=5)
    d += Line().length(40)
    x, _, w, _ = d.drawing().view
    assert (x, w) == (-5.0, 50.0)


# --- custom elements ---------------------------------------------------------------------------


class ToyBreaker(Element2Term):
    """A test symbol: a circle in the middle of the line."""

    kind = "breaker"
    default_layer = "power"
    symbol_mm = 4.0

    def symbol(self, ctx):
        return [Circle(0, 0, 2, style="terminal")]

    def symbol_anchors(self, ctx):
        return {"top": (0.0, -2.0)}


def test_a_two_terminal_symbol_gets_leads_and_its_own_anchors():
    d = Schematic()
    brk = d.add(ToyBreaker().down().length(20))
    items = brk.placed.group.items
    assert [type(i).__name__ for i in items] == ["Line", "Line", "Group"]
    assert (items[0].x2, items[1].x1) == (8.0, 12.0)
    assert close(brk.top, (2.0, 10.0))  # the symbol's top, turned with it
    assert brk.placed.group.layer == "power"


# --- outputs -----------------------------------------------------------------------------------


def _sample() -> Schematic:
    d = Schematic("Sample")
    d += (ups := Box("UPS-A", layer="power", id="ups")).down()
    d += Line(layer="power").label("225 A")
    d += Box("PDU-A01")
    d += Arrow().right().at(ups.east).length(20).label("monitoring")
    return d


def test_svg_has_inkscape_layers_and_parses():
    s = _sample()
    root = ET.fromstring(s.svg_file())
    ink = "{http://www.inkscape.org/namespaces/inkscape}"
    labels = [g.get(ink + "label") for g in root.iter() if g.get(ink + "groupmode") == "layer"]
    assert labels[:2] == ["Equipment", "Labels"] and "Power" in labels and "Cabling" in labels
    assert 'data-id="ups"' in s.to_svg(interactive=True)


def test_svg_file_is_standalone():
    data = _sample().svg_file()
    assert data.startswith(b"<?xml") and b'width="' in data


def test_pdf_has_optional_content():
    pytest.importorskip("reportlab")
    s = _sample()
    for pdf in (s.pdf_file(), s.pdf_page()):
        assert pdf.startswith(b"%PDF") and b"/OCProperties" in pdf


def test_dxf_has_the_layers():
    ezdxf = pytest.importorskip("ezdxf")
    import io

    doc = ezdxf.read(io.StringIO(_sample().to_dxf().decode()))
    names = {layer.dxf.name for layer in doc.layers}
    assert {"power", "power-labels", "equipment", "cabling"} <= names


def test_save_by_extension(tmp_path):
    s = _sample()
    assert s.save(tmp_path / "a.svg").read_bytes().startswith(b"<?xml")
    with pytest.raises(SchematicError, match=r"\.png"):
        s.save(tmp_path / "a.png")


def test_the_context_manager_returns_the_schematic():
    with Schematic() as d:
        d += Line()
    assert isinstance(d, Schematic) and len(d.elements) == 1


def test_drawing_items_are_groups_and_texts():
    items = _sample().drawing().items
    assert all(isinstance(i, (Group, Text)) for i in items)


# --- telecom symbols -----------------------------------------------------------------------------


def test_a_room_is_a_tinted_frame_under_everything_that_does_not_move_the_chain():
    d = Schematic()
    room = d.add(Room("TR-2", 40, 30, kind="telecommunications-room").at((0, 0)).anchor("nw"))
    assert d.here == (0.0, 0.0)
    rect = room.placed.group.items[0]
    assert rect.style == "room" and rect.fill == "#dbe9f8"
    texts = [t.text for t in room.placed.labels]
    assert texts == ["TR-2", "Telecommunications room"]
    d += Box("SW")
    assert d.drawing().layer_tree()[0].name == "spaces"


def test_a_room_kind_must_be_a_space_kind():
    with pytest.raises(SchematicError, match="space kind"):
        Room("X", 10, 10, kind="closet")


@pytest.mark.parametrize(("media", "shape"), [("fiber", "Circle"), ("copper", "Rect"),
                                              ("mpo", "Rect")])  # fmt: skip
def test_a_patch_panel_draws_its_ports(media, shape):
    d = Schematic()
    pp = d.add(PatchPanel("FP-01", ports=12, media=media))
    ports = [s for s in pp.placed.group.items if getattr(s, "style", "") == "port"]
    assert len(ports) == 12 and {type(p).__name__ for p in ports} == {shape}
    assert dict(pp.placed.group.meta.data) == {"ports": "12", "media": media}


def test_a_big_patch_panel_draws_24_ports_and_says_how_many():
    d = Schematic()
    pp = d.add(PatchPanel("FP-02", ports=48))
    ports = [s for s in pp.placed.group.items if getattr(s, "style", "") == "port"]
    assert len(ports) == 24 and pp.placed.labels[0].text == "FP-02 (48)"


def test_patch_panel_inputs_are_checked():
    with pytest.raises(SchematicError, match="media"):
        PatchPanel("X", media="coax")
    with pytest.raises(SchematicError, match="port"):
        PatchPanel("X", ports=0)


def test_a_switch_has_its_arrows_and_data():
    d = Schematic()
    sw = d.add(Switch("SW-1", ports=48, uplinks=4))
    arrows = [s for s in sw.placed.group.items if getattr(s, "arrow", "")]
    assert len(arrows) == 2
    assert dict(sw.placed.group.meta.data) == {"ports": "48", "uplinks": "4"}


def test_carrier_splice_closure_outlet_and_cabinet_are_blocks():
    d = Schematic()
    for el in (Carrier("Carrier A"), SpliceClosure("SC-01"), Outlet("WA-001"), Cabinet("A01")):
        d += el.down()
        assert el.anchors["north"][1] < el.anchors["south"][1]
    closure = d.elements[1].placed.group.items[0]
    assert closure.rx == closure.h / 2  # a capsule
    assert d.elements[3].placed.group.layer == "equipment"


@pytest.mark.parametrize(
    ("media", "color"), [("smf-os2", "#f2c500"), ("mmf-om4", "#00b5ad"), ("mmf-om5", "#8dc63f")]
)
def test_fiber_links_are_drawn_in_their_jacket_color_around_a_dark_core(media, color):
    d = Schematic()
    link = d.add(Link(media))
    jacket, core = link.placed.group.items[:2]
    assert jacket.stroke == color and jacket.style == "jacket" and core.style == "wire"
    assert dict(link.placed.group.meta.data) == {"media": media}


def test_copper_coax_and_unknown_links():
    d = Schematic()
    assert d.add(Link("cat6a")).placed.group.items[0].style == "wire"
    coax = d.add(Link("rg-6")).placed.group.items[0]
    assert coax.style == "coax" and coax.dash
    assert d.add(Link()).placed.group.items[0].style == "wire"


def test_a_link_with_several_cables_has_a_slash_and_count():
    d = Schematic()
    link = d.add(Link("smf-os2", count=4).down())
    assert any(type(s).__name__ == "Polyline" for s in link.placed.group.items)
    assert [t.text for t in link.placed.labels] == ["4"]
    assert dict(link.placed.group.meta.data)["count"] == "4"
    with pytest.raises(SchematicError, match="count"):
        Link(count=0)


# --- power symbols -------------------------------------------------------------------------------


def _kinds(el):
    return [type(s).__name__ for s in el.placed.group.items]


def test_a_breaker_is_an_arc_over_a_gap_and_can_be_drawout():
    d = Schematic()
    brk = d.add(Breaker().down())
    symbol = brk.placed.group.items[2]
    assert [type(s).__name__ for s in symbol.items] == ["Arc"]
    out = d.add(Breaker(drawout=True))
    assert len(out.placed.group.items[2].items) == 5


def test_two_terminal_power_symbols_turn_with_the_chain():
    d = Schematic()
    for el in (Fuse(), Disconnect(), Disconnect(closed=True), Transformer(), Battery()):
        d += el.down()
        assert el.end[1] - el.start[1] == 10 and el.placed.group.layer == "power"
    t = d.elements[3]
    assert t.primary[1] < t.secondary[1]  # the windings follow the direction


def test_labels_clear_a_symbol_on_a_vertical_line():
    d = Schematic()
    t = d.add(Transformer().down().length(16).label("T-1"))
    (label,) = t.placed.labels
    assert label.x > t.start[0] + Transformer.r_mm  # beside the windings, not on them


def test_sources_are_upright_circles():
    d = Schematic()
    u = d.add(Utility("Utility").down())
    g = d.add(Generator().at((40, 0)))
    assert u.south == (0.0, 9.0) and _kinds(u) == ["Circle", "Polyline"]
    assert _kinds(g) == ["Circle", "Text"] and g.placed.group.items[1].text == "G"


def test_a_transfer_switch_names_its_sources_and_load():
    d = Schematic()
    ats = d.add(TransferSwitch().down())
    assert (ats.normal, ats.alternate, ats.load) == (ats.north, ats.west, ats.south)
    right = d.add(TransferSwitch(alternate="east"))
    assert right.alternate == right.east
    with pytest.raises(SchematicError, match="alternate"):
        TransferSwitch(alternate="north")


def test_a_ups_is_a_rectifier_and_an_inverter():
    d = Schematic(unit_mm=10)
    ups = d.add(UPS("UPS-A").down())
    assert ups.east[0] - ups.west[0] == 20 and ups.south[1] - ups.north[1] == 10
    assert [t.text for t in ups.placed.group.items if isinstance(t, Text)] == ["~", "=", "=", "~"]
    assert ups.placed.labels[0].text == "UPS-A"
    battery = d.add(UPS(battery=True).right().at((50, 50)))
    assert battery.battery[1] > battery.south[1]


def test_a_panelboard_has_taps_along_its_bus():
    d = Schematic(unit_mm=10)
    pp = d.add(Panelboard("PP-2A", taps=4).down())
    xs = [pp.anchors[f"tap{i}"][0] for i in range(1, 5)]
    assert xs == sorted(xs) and pp.tap1[1] == pp.south[1]
    assert pp.east[0] - pp.west[0] >= 80
    with pytest.raises(SchematicError, match="tap"):
        Panelboard("X", taps=0)


def test_a_rack_pdu_draws_its_outlets():
    d = Schematic()
    pdu = d.add(RackPDU("PDU-A01-A", outlets=8))
    assert sum(getattr(s, "style", "") == "outlet" for s in pdu.placed.group.items) == 8


def test_ground_hangs_below_whatever_the_direction():
    d = Schematic()
    d += Line().left()
    gnd = d.add(Ground())
    assert d.here == gnd.start
    bottom = max(s.y2 for s in gnd.placed.group.items)
    assert bottom > 0 and all(s.y1 >= 0 for s in gnd.placed.group.items)


# --- routes and diagrams from the models ---------------------------------------------------------


def test_a_route_goes_around_blocks_and_leaves_square_to_their_sides():
    from ictdesigntools.draw.route import _crosses

    d = Schematic()
    a = d.add(Box("A").right())
    b = d.add(Box("B").at((40, 20)))
    wall = d.add(Box("wall", w_mm=10, h_mm=30).at((20, 5)))
    r = d.route(a.south, b.north, "smf-os2", label="OS2")
    pts = r.points
    assert pts[0] == a.south and pts[-1] == b.north
    assert pts[1][0] == a.south[0] and pts[-2][0] == b.north[0]  # straight out and in
    box = (wall.nw[0], wall.nw[1], wall.se[0] - wall.nw[0], wall.se[1] - wall.nw[1])
    assert not any(_crosses(p, q, box) for p, q in itertools.pairwise(pts))
    assert d.here == b.north and [t.text for t in r.placed.labels] == ["OS2"]
    assert r.placed.group.items[0].style == "jacket"


def test_routes_run_through_rooms_and_report_no_way_through():
    d = Schematic()
    d += Room("TR", 100, 100).anchor("nw").at((-50, -50))
    a = d.add(Box("A"))
    assert d.route(a.east, (30, 0)).points[-1] == (30.0, 0.0)
    with pytest.raises(SchematicError, match="No route"):
        d.route(a.center, (60, 0))


def test_a_route_needs_two_points():
    with pytest.raises(SchematicError, match="two points"):
        Route([(0, 0)])


def _rack():
    r = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A03", power_budget_w=1000)
    r.devices += [Device(device_type("pdu-1u"), None, name="PDU-X"),
                  Device(device_type("server-1u"), 10, name="srv-low"),
                  Device(device_type("server-2u"), 30, name="srv-high")]  # fmt: skip
    return r


def test_rack_power_feeds_every_load_from_each_bus_top_first():
    d = from_rack_power(_rack())
    boxes = [e for e in d.elements if type(e) is Box]
    assert [b.id for b in boxes] == ["srv-high", "srv-low"]
    assert boxes[0].north[1] < boxes[1].north[1]
    pdus = [e for e in d.elements if isinstance(e, RackPDU)]
    assert [p.text for p in pdus] == ["PDU-X", "PDU-A03-B"]
    assert sum(isinstance(e, Dot) for e in d.elements) == 4  # two loads, two buses


def test_rack_power_writes_the_checks_problems_in_red():
    d = from_rack_power(_rack())
    flags = [e for e in d.elements if isinstance(e, Label) and e.style == "check"]
    assert flags and "over the power budget" in flags[0].text
    assert flags[0].placed.labels[0].layer == "checks"
    assert "checks" in [n.name for n in d.drawing().layer_tree()]


def test_rack_power_with_one_feed_and_bad_feeds():
    d = from_rack_power(_rack(), feeds=("A",))
    assert sum(isinstance(e, RackPDU) for e in d.elements) == 1
    with pytest.raises(SchematicError, match="one feed or two"):
        from_rack_power(_rack(), feeds=())


def test_poe_draws_each_device_with_its_home_run_and_flags():
    ports = [Port(f"AP-{i}", pd_class=6) for i in range(5)]
    ports.append(Port("CAM-9", draw_w=12, length_m=95, cord_m=10, awg=26))
    r = budget(PoeSwitch("SW-1", budget_w=200), ports)
    d = from_poe(r, columns=3)
    pds = [e for e in d.elements if type(e) is Box]
    assert len(pds) == 6 and pds[3].north[1] > pds[0].south[1]  # a second row
    assert sum(isinstance(e, Link) for e in d.elements) == 3  # the first row, straight down
    assert sum(isinstance(e, Route) for e in d.elements) == 3
    flagged = " ".join(e.text for e in d.elements if isinstance(e, Label) and e.style == "check")
    assert "Denied" in flagged and "ohm" in flagged
    with pytest.raises(SchematicError, match="columns"):
        from_poe(r, columns=0)


def test_a_channel_is_drawn_left_to_right_with_its_loss():
    cord = assembly("lc-lc-duplex-os2-3m")
    ch = Channel((Equipment("SW-A", "lc", 2), cord, Part("lc-adapter", panel="1MC.AA01"), cord,
                  Equipment("SW-B", "lc", 2)), name="A to B")  # fmt: skip
    d = from_channel(ch)
    kinds = [type(e).__name__ for e in d.elements]
    assert kinds[:5] == ["Switch", "Link", "PatchPanel", "Link", "Switch"]
    xs = [e.anchors["center"][0] for e in d.elements[:5]]
    assert xs == sorted(xs)
    link = d.elements[1]
    assert dict(link.placed.group.meta.data)["part"] == "cord"
    assert [t.text for t in link.placed.labels] == [cord.name]  # its length is in its name
    assert any(isinstance(e, Label) and e.text.startswith("Loss at 1310 nm") for e in d.elements)


def test_a_channel_flags_its_problems():
    cord = assembly("lc-lc-duplex-os2-3m")
    ch = Channel((Equipment("SW-A", "sc", 2), cord, Equipment("SW-B", "lc", 2)))
    d = from_channel(ch)
    assert any(isinstance(e, Label) and e.style == "check" for e in d.elements)


# --- legend and notes (#161, M6) --------------------------------------------------------------


def _legend_schematic():
    from ictdesigntools.schematic import Breaker, Dot, Link, Panelboard, Room, Switch

    d = Schematic()
    d += Breaker().down().length(12)
    d += Breaker(drawout=True).length(12)
    d += Breaker().length(12)
    d += (pp := Panelboard("PP-1", taps=2))
    d += Link("smf-os2").right().at((40, 0)).length(20)
    d += Switch("SW-1")
    d += Dot()
    d += Room("MDA", 30, 20, kind="mda").anchor("nw").at((38, -10))
    d.route(pp.tap2, (80, 60), "cat6a")
    return d


def test_legend_entries_once_each_in_order():
    from ictdesigntools.schematic.legend import legend_entries

    texts = [t for t, _ in legend_entries(_legend_schematic().elements)]
    assert texts == [
        "Circuit breaker", "Circuit breaker, draw-out", "Panelboard or switchboard",
        "Singlemode fiber, OS2", "Network switch", "Junction", "Main distribution area",
        "Category 6A copper",
    ]  # fmt: skip


def test_legend_is_framed_right_of_the_drawing_on_notes():
    from ictdesigntools.schematic.legend import Frame

    d = _legend_schematic()
    right = d.bounds()[2]
    n = len(d.elements)
    frame = d.legend()
    assert isinstance(frame, Frame)
    assert frame.nw[0] == pytest.approx(right + 10)
    added = d.elements[n:]
    assert added[0] is frame  # under what it frames
    assert {e.layer_name for e in added} == {"notes"}
    texts = [e.text for e in added if isinstance(e, sch.Label)]
    assert texts[0] == "Legend" and "Network switch" in texts
    x0, y0, x1, y1 = frame.nw + frame.se
    assert sch.Schematic().bounds() is None
    # Everything added sits inside the frame.
    inner = sch.Schematic()
    inner.elements = added[1:]
    ix0, iy0, ix1, iy1 = inner.bounds()
    assert x0 <= ix0 and y0 <= iy0 and ix1 <= x1 and iy1 <= y1


def test_legend_leaves_the_pen_and_its_own_samples_alone():
    d = _legend_schematic()
    here, theta = d.here, d.theta
    first = d.legend()
    assert (d.here, d.theta) == (here, theta)
    second = d.legend(at=(0, 200))
    rows = [e.text for e in d.elements if isinstance(e, sch.Label) and e.text != "Legend"]
    assert len(rows) == 2 * 8
    assert second.nw == (0, 200) and first is not second


def test_legend_needs_a_symbol():
    d = Schematic()
    d += sch.Line().right()
    with pytest.raises(sch.SchematicError, match="legend"):
        d.legend()


def test_notes_go_under_the_legend_numbered_and_wrapped():
    d = _legend_schematic()
    legend = d.legend()
    notes = d.notes(["Short.", "A longer note " * 8], width_mm=60)
    assert notes.nw == (legend.sw[0], legend.sw[1] + 6)
    texts = [e.text for e in d.elements if isinstance(e, sch.Label)]
    i = texts.index("General notes")
    assert texts[i + 1 : i + 4] == ["1.", "Short.", "2."]
    assert len(texts) - i - 4 > 1  # the long note wrapped onto several lines
    assert notes.se[0] - notes.sw[0] == pytest.approx(60)
    with pytest.raises(sch.SchematicError):
        d.notes([])


def test_legend_is_written_to_every_output():
    d = _legend_schematic()
    d.legend()
    d.notes(["One note."])
    svg = d.to_svg()
    assert "Network switch" in svg and "General notes" in svg
    assert [n.name for n in d.drawing().layer_tree()][-1] == "notes"


def test_media_name():
    from ictdesigntools.schematic.telecom import media_name

    assert media_name("smf") == "Singlemode fiber"
    assert media_name("coaxial") == "Coax"
    assert media_name("power") == "Cable, power"


# --- ratings and device numbers (#161, M6) -----------------------------------------------------


def _label_texts(el):
    return [t.text for t in el.placed.labels]


@pytest.mark.parametrize(
    ("make", "expected"),
    [
        (lambda: sch.Breaker(trip_a=600, frame_a=800, poles=3, aic_ka=65),
         "600AT/800AF 3P\n65 kAIC"),
        (lambda: sch.Breaker(trip_a=20.0), "20AT"),
        (lambda: sch.Fuse(amps_a=200, aic_ka=200), "200 A\n200 kAIC"),
        (lambda: sch.Disconnect(amps_a=400, poles=3), "400 A 3P"),
        (lambda: sch.Transformer(kva=300, primary=480, secondary="208Y/120", z_pct=5.75),
         "300 kVA\n480–208Y/120 V\nZ 5.75%"),
        (lambda: sch.Battery(minutes=10), "10 min"),
        (lambda: sch.Utility(volts="13.2 kV", fault_ka=25), "13.2 kV\n25 kA available"),
        (lambda: sch.Generator(kw=1500, volts="480Y/277 V"), "1500 kW, 480Y/277 V"),
        (lambda: sch.TransferSwitch(amps_a=1200, poles=4), "1200 A 4P"),
        (lambda: sch.UPS(kva=500, kw=450, redundancy="N+1"), "500 kVA / 450 kW, N+1"),
        (lambda: sch.Feeder(conductors="4#4/0, 1#4 G", conduit='2" C', length_m=45),
         '4#4/0, 1#4 G\n2" C, 45 m'),
        (lambda: sch.Breaker(), ""),
    ],
)  # fmt: skip
def test_rating_text(make, expected):
    assert make().rating_text() == expected


def test_ratings_are_drawn_after_labels_and_kept_in_meta():
    d = Schematic()
    d += (b := sch.Breaker("MB", trip_a=600, frame_a=800, poles=3)).down()
    assert _label_texts(b) == ["MB", "600AT/800AF 3P"]
    assert dict(b.placed.group.meta.data)["trip_a"] == "600"
    right = b.placed.labels[1]
    assert right.anchor == "start" and right.x > b.start[0]


def test_panelboard_and_pdu_ratings_go_inside():
    pp = sch.Panelboard("RPP-A", taps=2, volts="208Y/120 V", bus_a=400, sccr_ka=22)
    assert pp.text == "RPP-A\n208Y/120 V, 400 A bus, 22 kA SCCR"
    assert pp.rating_text() == ""
    assert sch.RackPDU("PDU-1", volts="208 V", amps_a=30).text == "PDU-1\n208 V, 30 A"


def test_device_number_goes_opposite_the_label():
    d = Schematic()
    d += (v := sch.Breaker("MB", device="52")).down()
    d += (h := sch.Breaker("CB", device="52").right())
    (name, num), (hname, hnum) = v.placed.labels, h.placed.labels
    assert num.text == "52" and num.anchor == "end" and num.x < v.start[0] < name.x
    assert hnum.y > h.start[1] > hname.y  # below a horizontal breaker, its label above
    assert dict(v.placed.group.meta.data)["device"] == "52"


def test_device_numbers_are_checked():
    from ictdesigntools.schematic.power import device_functions

    assert device_functions("52-1") == [("52-1", "AC circuit breaker")]
    assert device_functions("87G / 86") == [("87G", "Differential protective relay"),
                                            ("86", "Lockout relay")]  # fmt: skip
    for bad in ("9999", "fifty", "52x"):
        with pytest.raises(sch.SchematicError, match="device number"):
            sch.Breaker(device=bad)


def test_legend_lists_device_numbers():
    d = Schematic()
    d += sch.Breaker(device="52").down()
    d += sch.Disconnect(device="89")
    d += sch.Breaker(device="50/51")
    d.legend()
    texts = [e.text for e in d.elements if isinstance(e, sch.Label)]
    i = texts.index("Device numbers (IEEE C37.2)")
    assert texts[i + 1 :] == ["50", "Instantaneous overcurrent relay", "51",
                              "AC time overcurrent relay", "52", "AC circuit breaker", "89",
                              "Line switch"]  # fmt: skip


def test_a_legend_of_device_numbers_alone():
    d = Schematic()
    d += sch.Line(device="52").right()
    frame = d.legend()
    assert frame.placed is not None


# --- TIA-606 identifiers, demarc and TIA-607 bonding (#161, M6) ---------------------------------


def test_ident_is_parsed_kept_and_shown():
    from ictdesigntools.identifiers import Rack, Space

    cab = sch.Cabinet(ident="1DC.AD02")
    assert cab.ident == Rack("AD", "02", Space("1DC")) and cab.text == "1DC.AD02"
    assert cab.data["ident"] == "1DC.AD02"
    named = sch.PatchPanel("FP-01", ident="AD02-35", media="fiber")
    assert named.text == "FP-01" and str(named.ident) == "AD02-35"
    assert sch.Room("", 10, 10, kind="mda", ident=Space("1MDA")).text == "1MDA"
    link = sch.Link("smf-os2", ident="AD02-35:01 / AG13-07:A1")
    assert link.data["ident"] == "AD02-35:01 / AG13-07:A1"


def test_ident_errors():
    with pytest.raises(sch.SchematicError, match="takes no TIA-606"):
        sch.Switch("SW", ident="1DC")
    with pytest.raises(sch.SchematicError, match="not a rack"):
        sch.Cabinet(ident="1DC-")
    with pytest.raises(sch.SchematicError, match="text"):
        sch.Cabinet(ident=42)


def test_check_identifiers():
    d = Schematic()
    d += sch.Cabinet("A01", ident="1DC.AD01").right()
    d += sch.Link("cat6a").length(20)
    d += sch.Cabinet("A02", ident="1DC.AD01")
    d += sch.PatchPanel("PP-1", ident="2-1DC.AD03-40").right().at((0, 40))
    d += sch.Room("TR", 30, 20, kind="telecommunications-room").anchor("nw").at((-5, 30))
    d += sch.Room("Office", 30, 20).anchor("nw").at((60, 30))  # no TIA kind: no identifier
    problems = d.check_identifiers()
    assert problems == [
        "The link 'cat6a' has no TIA-606 identifier.",
        "Two elements are identified 1DC.AD01.",
        "The room 'TR' has no TIA-606 identifier.",
    ]
    assert d.check_identifiers(3)[3:] == ["Class 3 names the building: 1DC has none."]
    n = len(d.elements)
    d.check_identifiers(flag=True)
    flags = d.elements[n:]
    assert len(flags) == 3 and {e.layer_name for e in flags} == {"checks"}
    assert d.check_identifiers() == problems  # its own flags are not checked again


def test_demarc_busbar_and_bond():
    d = Schematic()
    d += (dm := sch.Demarc()).right()
    assert dm.text == "DEMARC" and len(dm.placed.group.items) == 2
    d += (bar := sch.Busbar(role="PBB", taps=2)).right().at((0, 30))
    assert [t.text for t in bar.placed.labels] == ["PBB"]
    assert bar.tap1 == (6.0, bar.south[1]) and bar.tap2 == (18.0, bar.south[1])
    d += (bond := sch.Bond("TBC", size="#3/0 AWG")).down().at(bar.tap1).length(10)
    assert [t.text for t in bond.placed.labels] == ["TBC #3/0 AWG"]
    assert (
        bond.layer_name == "power/bonding"
        and dict(bond.placed.group.meta.data)["conductor"] == "TBC"
    )
    with pytest.raises(sch.SchematicError):
        sch.Busbar(role="TMGB")
    with pytest.raises(sch.SchematicError):
        sch.Bond("GE")
    d.legend()
    texts = [e.text for e in d.elements if isinstance(e, sch.Label)]
    assert {"Demarcation point", "Primary bonding busbar (PBB)",
            "Telecommunications bonding conductor (TBC)"} <= set(texts)  # fmt: skip


# --- line weights and NCS layer names (#161, M6) ------------------------------------------------


def _styles(el):
    from ictdesigntools.draw.drawing import walk

    g = el.placed.group
    return [getattr(it, "style", "") for it, _, _ in walk(g.items, g.transform)]


def test_main_draws_the_line_heavy_and_leaves_the_symbol():
    d = Schematic()
    d += (b := sch.Breaker().right().main())
    d += (plain := sch.Breaker())
    assert _styles(b).count("main") == 2 and "wire" in _styles(b)  # leads heavy, arc not
    assert "main" not in _styles(plain)
    assert d.styles["main"].width == 0.7
    r = d.route(b.start, (b.start[0], 30), main=True)
    assert _styles(r) == ["main"]
    assert 'stroke-width="0.7"' in d.to_svg()


def test_line_widths_are_iso_128():
    assert Schematic(stroke_mm=0.25, main_mm=0.5).styles["main"].width == 0.5
    with pytest.raises(sch.SchematicError, match="ISO 128"):
        Schematic(stroke_mm=0.3)
    with pytest.raises(sch.SchematicError, match="main_mm"):
        Schematic(main_mm=0.8)


def test_ncs_layer_names():
    assert sch.ncs_layer("equipment") == "T-DIAG-EQPM"
    assert sch.ncs_layer("power/bonding/labels") == "T-DIAG-GRND-IDEN"
    assert sch.ncs_layer("spaces/clearances") is None
    for name in sch.NCS_LAYERS.values():
        parts = name.split("-")
        assert 1 <= len(parts[0]) <= 2 and all(len(p) == 4 for p in parts[1:])


def test_dxf_with_ncs_layers(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    d = Schematic()
    d += sch.Breaker("CB").down()
    d += sch.Switch("SW")
    d += sch.Busbar(role="PBB").right().at((40, 0))
    path = d.save(tmp_path / "s.dxf", ncs=True)
    names = {layer.dxf.name for layer in ezdxf.readfile(path).layers}
    assert {"E-DIAG", "E-DIAG-IDEN", "T-DIAG-EQPM", "T-DIAG-EQPM-IDEN", "T-DIAG-GRND",
            "T-DIAG-GRND-IDEN"} <= names  # fmt: skip
    plain = {layer.dxf.name for layer in ezdxf.readfile(d.save(tmp_path / "p.dxf")).layers}
    assert "power" in plain and "E-DIAG" not in plain


def _shapes(el):
    """Every shape of a placed element, groups flattened, in local coordinates."""
    out, todo = [], [el.placed.group]
    while todo:
        s = todo.pop()
        out.append(s)
        todo += getattr(s, "items", ())
    return out


def test_iec_symbols():
    import ictdesigntools.schematic as sch
    from ictdesigntools.draw.shapes import Arc, Circle
    from ictdesigntools.draw.shapes import Line as LineShape

    assert sch.SYMBOL_LOOKS == ("ieee", "iec")
    with pytest.raises(sch.SchematicError, match="symbol look"):
        sch.Schematic(symbols="din")
    drawn = {}
    for look in sch.SYMBOL_LOOKS:
        d = sch.Schematic(symbols=look)
        d += (b := sch.Breaker().right())
        d += (q := sch.Disconnect().right())
        d += (f := sch.Fuse().right())
        d.legend()
        drawn[look] = d, b, q, f

    def count(el, kind):
        return sum(isinstance(s, kind) for s in _shapes(el))

    (_, b1, q1, f1), (d2, b2, q2, f2) = drawn["ieee"], drawn["iec"]
    assert d2.ctx.symbols == "iec"
    # IEEE's breaker is an arc; IEC's a blade with a cross on its fixed contact.
    assert count(b1, Arc) == 1 and count(b2, Arc) == 0
    assert count(b2, LineShape) == count(b1, LineShape) + 3
    # IEEE's disconnect has terminal circles; IEC's disconnector a bar instead.
    assert count(q1, Circle) == 2 and count(q2, Circle) == 0
    assert count(q2, LineShape) == count(q1, LineShape) + 1
    # What the two standards share is drawn the same.
    assert [type(s) for s in _shapes(f1)] == [type(s) for s in _shapes(f2)]
    # The legend's samples are drawn in the schematic's look.
    samples = [e for e in d2.elements if e.kind == "breaker"]
    assert len(samples) == 2 and all(count(e, Arc) == 0 for e in samples)


def test_iec_drawout_width():
    from ictdesigntools.schematic import Breaker, Schematic

    for look, width in (("ieee", 8.0), ("iec", 10.0)):
        assert Breaker(drawout=True).symbol_width(Schematic(symbols=look).ctx) == width
