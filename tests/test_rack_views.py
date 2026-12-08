import pytest

from ictdesigntools.draw import Arc, Dim, Group, Rect, to_svg
from ictdesigntools.spaces.clearances import clearance, working_space
from ictdesigntools.spaces.rack_views import (
    device_depth,
    frame,
    rack_face,
    rack_plan,
    rack_side,
    rack_views,
)
from ictdesigntools.spaces.racks import Device, DeviceType, Rack, RackType, device_type, rack_type

CAB = "generic-cabinet-42u-600x1070"


def cabinet(*devices):
    return Rack(rack_type(CAB), list(devices), name="A01")


def styled(d, style):
    out = []

    def visit(items):
        for it in items:
            if isinstance(it, Group):
                visit(it.items)
            elif getattr(it, "style", "") == style:
                out.append(it)

    visit(d.items)
    return out


class TestFrame:
    def test_cabinet_sizes_from_the_rack_type(self):
        f = frame(rack_type(CAB))
        assert (f.width, f.depth, f.height) == (600, 1070, 2000)
        assert (f.front_rail, f.rear_rail) == (160, 910)
        assert f.doors and f.posts == 4
        assert f.base + 42 * 44.45 <= f.height

    def test_two_post_frame_has_one_rail_plane(self):
        f = frame(rack_type("generic-2-post-45u"))
        assert f.posts == 2 and not f.doors and f.front_rail == f.rear_rail

    def test_typical_sizes_fill_what_is_missing(self):
        f = frame(RackType("Frame", 42, form_factor="4-post-frame", mounting_depth_mm=750))
        assert (f.width, f.depth) == (600, 850)

    def test_device_depth(self):
        f = frame(rack_type(CAB))
        assert device_depth(Device(device_type("server-2u"), 10), f) == 750
        assert device_depth(Device(DeviceType("Box", is_full_depth=False), 10), f) == 300
        assert device_depth(Device(DeviceType("Deep"), 10), f) == 750  # the mounting depth


class TestViews:
    def test_plan_draws_clearance_zones_doors_and_devices(self):
        d = rack_plan(cabinet(Device(device_type("server-2u"), 10)),
                      clearance("tia-569-equipment-room"))  # fmt: skip
        zones = styled(d, "clearance")
        assert len(zones) == 2  # front and rear
        assert {z.h for z in zones} == {900, 600}
        assert len([a for a in d.items if isinstance(a, Arc)]) == 2  # front and rear door
        assert len(styled(d, "hidden")) == 1
        assert any(isinstance(it, Dim) and it.text == "1070" for it in d.items)
        assert to_svg(d).startswith("<svg")

    def test_working_space_has_its_own_look(self):
        d = rack_plan(cabinet(), working_space(277, 2))
        (zone,) = styled(d, "working-space")
        assert zone.h == 1000 and zone.w == 762

    def test_wide_cabinet_has_two_door_leaves(self):
        d = rack_plan(Rack(rack_type("generic-cabinet-45u-800x1200")))
        assert len([a for a in d.items if isinstance(a, Arc)]) == 4

    @pytest.mark.parametrize("side", ["left", "right"])
    def test_side_puts_front_on_the_correct_side(self, side):
        rack = cabinet(Device(device_type("switch-48-1u"), 40))
        d = rack_side(rack, side, clearance("tia-569-equipment-room"))
        (dev,) = styled(d, "device-side")
        front_x = frame(rack.rack_type).depth - 160 if side == "left" else 160
        # the switch reaches back 450 mm from the front rail
        assert dev.w == pytest.approx(450)
        assert (
            (dev.x + dev.w == pytest.approx(front_x))
            if side == "left"
            else dev.x == pytest.approx(front_x)
        )

    def test_side_rejects_other_sides(self):
        with pytest.raises(ValueError):
            rack_side(cabinet(), "top")

    def test_face_puts_the_elevation_in_the_outline(self):
        d = rack_face(cabinet(Device(device_type("server-2u"), 10)))
        (group,) = [it for it in d.items if isinstance(it, Group)]
        assert any(isinstance(it, Rect) and it.style == "role-server" for it in group.items)

    def test_sheet_has_five_views(self):
        d = rack_views(cabinet(Device(device_type("server-2u"), 10)),
                       clearance("tia-569-rack-access"))  # fmt: skip
        names = [it.title for it in d.items if isinstance(it, Group)]
        assert names == ["PLAN", "LEFT SIDE", "FRONT", "RIGHT SIDE", "REAR"]
        svg = to_svg(d)
        assert "FRONT CLEARANCE" in svg and "Clearance: Rack open on both sides" in svg

    def test_two_post_frame_draws(self):
        rack = Rack(rack_type("generic-2-post-45u"), [Device(device_type("patch-panel-24-1u"), 40)])
        assert to_svg(rack_views(rack)).startswith("<svg")


def test_views_are_on_standard_layers():
    d = rack_views(cabinet(Device(device_type("server-2u"), 10)),
                   clearance("tia-569-equipment-room"))  # fmt: skip
    tree = d.layer_tree()
    assert [n.name for n in tree] == ["spaces", "equipment", "notes"]
    names = {s.name for n in tree for s in n.walk()}
    assert {"spaces/clearances/labels", "spaces/clearances/dimensions", "equipment/labels",
            "equipment/dimensions"} <= names  # fmt: skip
