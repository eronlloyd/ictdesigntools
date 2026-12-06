import pytest

from ictdesigntools.identifiers import (
    Cable,
    Panel,
    Port,
    Rack,
    Space,
    check_class,
    grid_rack,
    panel_of,
    panel_unit,
)
from ictdesigntools.spaces.racks import Device, RackType, device_type, rack_type


@pytest.mark.parametrize("text", [
    "1DC.AD02-35:01",
    "AD02-35:01",
    "B2-1DC.AD02-35:01",
    "C1-B2-1DC.AD02-35:01",
    "1DC.AD02-35_A:01-24",
    "3TR.07-12:A1",
])  # fmt: skip
def test_port_round_trip(text):
    assert str(Port.parse(text)) == text


@pytest.mark.parametrize("text", [
    "AD07-15:01 / AG13-07:A1",
    "AD07-37:01 \\ AD07-07:A1",
    "1DC.AD02-35:01-12 / 1DC.AG13-07:01-12",
])  # fmt: skip
def test_cable_round_trip(text):
    assert str(Cable.parse(text)) == text


def test_cable_parse_without_spaces_and_cord_flag():
    c = Cable.parse("AD07-37:01\\AD07-07:A1")
    assert c.cord and str(c) == "AD07-37:01 \\ AD07-07:A1"
    assert not Cable.parse("AD07-15:01/AG13-07:A1").cord


def test_fields():
    p = Port.parse("C1-B2-1DC.AD02-35_A:01-24")
    assert p.panel.rack.space == Space("1DC", "B2", "C1")
    assert (p.panel.rack.x, p.panel.rack.y, p.panel.unit, p.panel.sub) == ("AD", "02", "35", "A")
    assert (p.port, p.last) == ("01", "24")


def test_flipped_and_short():
    c = Cable.parse("1DC.AD02-35:01 / 1DC.AG13-07:A1")
    assert str(c.flipped()) == "1DC.AG13-07:A1 / 1DC.AD02-35:01"
    assert str(c.short()) == "AD02-35:01 / AG13-07:A1"


@pytest.mark.parametrize("text", [
    "1dc.AD02-35:01",  # lower case
    "1DC.AD02-35",  # no port
    "1DC.AD-35:01",  # no grid row
    "1DC.AD02-3I:01",  # I in a mixed panel unit
    "1DC.AD02-35:0 1",
    "1DC.AD02—35:01",  # an em dash, not ASCII
    "A-B-C-1DC.AD02-35:01",
])  # fmt: skip
def test_bad_ports(text):
    with pytest.raises(ValueError):
        Port.parse(text)


def test_bad_cables():
    for text in (
        "AD02-35:01",
        "AD02-35:01 / AG13-07:A1 / AG13-07:A2",
        "AD02-35:01 / AG13-07:A1 \\ X",
    ):
        with pytest.raises(ValueError):
            Cable.parse(text)


def test_campus_needs_building():
    with pytest.raises(ValueError):
        Space("1DC", campus="C1")


def test_panel_unit():
    assert panel_unit(35, 1) == "35"
    assert panel_unit(10, 2) == "11"
    assert panel_unit(10.5, 1) == "11"
    assert panel_unit(10, 0.5) == "10"
    assert panel_unit(5, 1, starting_unit=3) == "03"
    assert panel_unit(7, 1, digits=3) == "007"
    assert panel_unit(1, 2, desc_units=True) == "01"
    with pytest.raises(ValueError):
        panel_unit(1, 1, starting_unit=2)


def test_panel_of():
    rt = rack_type("generic-cabinet-42u-600x1070")
    pp = Device(device_type("patch-panel-24-1u"), 42)
    assert str(panel_of(grid_rack("AD", 2), pp, rt)) == "AD02-42"
    down = RackType("Top-down", 42, desc_units=True)
    assert (
        str(panel_of(Rack("AD", "02"), Device(device_type("patch-panel-24-1u"), 1), down))
        == "AD02-01"
    )
    with pytest.raises(ValueError):
        panel_of(Rack("AD", "02"), Device(device_type("patch-panel-24-1u"), None), rt)


def test_check_class():
    assert check_class(2, Space("1DC")) == []
    assert len(check_class(3, Space("1DC"))) == 1
    assert len(check_class(4, Space("1DC", "B2"))) == 1
    assert check_class(4, Space("1DC", "B2", "C1")) == []
    with pytest.raises(ValueError):
        check_class(5, Space("1DC"))


def test_panel_short_and_strings():
    assert str(Panel(Rack("AD", "02", Space("1DC")), "35").short()) == "AD02-35"
    assert str(Rack.parse("1DC.AD02")) == "1DC.AD02"
