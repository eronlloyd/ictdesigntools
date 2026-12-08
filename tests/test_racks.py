import pytest

from ictdesigntools.draw import Use, to_svg
from ictdesigntools.spaces.racks import (
    Device,
    DeviceType,
    Rack,
    RackType,
    check,
    device_type,
    device_types,
    elevation,
    rack_type,
    rack_types,
    roles,
)

CAB = "generic-cabinet-42u-600x1070"


def rack(*devices, **kw):
    return Rack(rack_type(CAB), list(devices), **kw)


class TestCatalog:
    def test_every_row_loads_with_netbox_fields(self):
        assert rack_types() and device_types() and roles()
        for rt in rack_types().values():
            assert rt.source and rt.u_height > 0 and rt.width == 19
        for dt in device_types().values():
            assert dt.source and dt.role is not None
            assert dt.airflow in (None, "passive", "front-to-rear")

    def test_inches_and_pounds_are_converted(self, monkeypatch):
        from ictdesigntools.data import value
        from ictdesigntools.spaces.racks import WEIGHT_KG

        assert value({"max_weight_lb": 1000}, "max_weight", WEIGHT_KG) == pytest.approx(453.59237)

    def test_unknown_slug(self):
        with pytest.raises(ValueError, match="Unknown device type"):
            device_type("nope")


class TestCheck:
    def test_space_and_utilization(self):
        r = rack(
            Device(device_type("patch-panel-24-1u"), 42),
            Device(device_type("cable-manager-1u"), 41),
            Device(device_type("blank-2u"), 30),  # excluded from utilization
            Device(device_type("server-2u"), 10),
        )
        report = check(r)
        assert report.passes and not report.problems
        assert report.u_used == 4
        assert report.utilization_pct == pytest.approx(400 / 42)
        assert report.largest_free["front"] == 18  # U12 to U29
        assert report.largest_free["rear"] == 31  # U12 to U42: the panels are front only

    def test_overlap_on_one_face(self):
        r = rack(Device(device_type("server-2u"), 10), Device(device_type("switch-48-1u"), 11))
        (p,) = check(r).problems
        assert p.kind == "overlap" and p.devices == (0, 1)
        assert not check(r).passes

    def test_full_depth_blocks_the_rear(self):
        r = rack(
            Device(device_type("server-1u"), 20),
            Device(device_type("pdu-1u"), 20, face="rear"),
        )
        (p,) = check(r).problems
        assert p.kind == "depth" and "full-depth" in p.message

    def test_half_depth_devices_share_a_unit(self):
        r = rack(
            Device(device_type("patch-panel-24-1u"), 20),
            Device(device_type("pdu-1u"), 20, face="rear"),
        )
        assert check(r).passes

    def test_off_the_rails(self):
        r = rack(Device(device_type("server-2u"), 42), Device(device_type("server-1u"), 0))
        assert [p.kind for p in check(r).problems] == ["range", "range"]

    def test_half_units(self):
        half = DeviceType("Half-U bracket", u_height=0.5, is_full_depth=False)
        r = rack(Device(half, 10), Device(half, 10.5), Device(half, 10.5))
        report = check(r)
        assert [p.kind for p in report.problems] == ["overlap"]
        assert report.u_used == 1.0
        with pytest.raises(ValueError, match="half unit"):
            Device(half, 10.25)

    def test_weight_and_power(self):
        servers = [Device(device_type("server-2u"), u) for u in range(1, 41, 2)]
        report = check(rack(*servers, power_budget_w=5000))
        assert report.weight_kg == pytest.approx(20 * 27)
        assert report.allocated_w == 20 * 650 and report.maximum_w == 20 * 1400
        assert [p.kind for p in report.problems] == ["power"]
        heavy = check(Rack(rack_type("generic-wall-cabinet-12u"),
                           [Device(device_type("ups-2u"), 1), Device(device_type("ups-2u"), 3),
                            Device(device_type("ups-2u"), 5)]))  # fmt: skip
        assert [p.kind for p in heavy.problems] == ["weight"]

    def test_unracked_devices_count_for_weight_and_power(self):
        zero_u = DeviceType("Vertical PDU", u_height=0, weight_kg=8, maximum_draw=20)
        report = check(rack(Device(zero_u, None)))
        assert report.weight_kg == 8 and report.allocated_w == 20 and report.u_used == 0

    def test_airflow_against_the_rest_is_a_warning(self):
        r = rack(
            Device(device_type("switch-48-1u"), 40),
            Device(device_type("switch-48-1u"), 39),
            Device(device_type("switch-48-1u"), 38, face="rear"),  # blows rear to front
        )
        report = check(r)
        (p,) = report.problems
        assert p.kind == "airflow" and p.devices == (2,)
        assert report.passes  # a warning, not a failure

    def test_rack_type_validation(self):
        with pytest.raises(ValueError, match="rail width"):
            RackType("Odd", 42, width=20)
        with pytest.raises(ValueError, match="form factor"):
            RackType("Odd", 42, form_factor="shelf")


class TestElevation:
    def test_front_and_rear_with_devices(self):
        r = rack(
            Device(device_type("patch-panel-24-1u"), 42, name="PP-A"),
            Device(device_type("server-2u"), 20, name="Host 1"),
            Device(device_type("pdu-1u"), 1, face="rear"),
        )
        d = elevation(r)
        svg = to_svg(d, classes=True, interactive=True)
        assert svg.count('data-id="device-1"') == 2  # full depth: on both faces
        assert svg.count('data-id="device-0"') == 1
        assert "Behind: Host 1" in svg and ">Front<" in svg and ">Rear<" in svg
        assert 'class="d-role-patching"' in svg and 'class="d-behind"' in svg
        _x, _y, _w, h = d.view
        assert h == pytest.approx(42 * 44.45 + 24 + 6)  # title above, margin below

    def test_problems_are_outlined(self):
        r = rack(Device(device_type("server-2u"), 10), Device(device_type("switch-48-1u"), 11))
        svg = to_svg(elevation(r), classes=True)
        assert svg.count('class="d-problem"') == 3  # the switch, and the server front and rear

    def test_unit_numbers_run_both_ways(self):
        up = elevation(rack(), faces=("front",))
        down = elevation(Rack(RackType("Top-down", 4, desc_units=True)), faces=("front",))
        ys = {t.text: t.y for t in up.items if getattr(t, "style", "") == "unit-label"}
        assert ys["42"] < ys["1"]
        ys = {t.text: t.y for t in down.items if getattr(t, "style", "") == "unit-label"}
        assert ys["1"] < ys["4"]

    def test_long_labels_shrink_or_truncate(self):
        long = "A very long device name " * 20
        d = elevation(rack(Device(device_type("blank-1u"), 5, name=long)), faces=("front",))
        (label,) = [t for t in d.items if getattr(t, "style", "").endswith("-label")
                    and t.text.startswith("A very")]  # fmt: skip
        assert label.text.endswith("…") and label.size >= 4.0

    def test_pdf_and_dxf(self):
        from ictdesigntools.draw.dxf import to_dxf
        from ictdesigntools.draw.pdf import pdf_file

        d = elevation(rack(Device(device_type("server-2u"), 20)))
        assert pdf_file(d).startswith(b"%PDF") and b"ENTITIES" in to_dxf(d)


def test_elevation_layers():
    r = rack(Device(device_type("patch-panel-24-1u"), 42, name="PP-A"),
             Device(device_type("server-2u"), 20, name="Host 1"))  # fmt: skip
    tree = elevation(r, ports=True).layer_tree()
    assert [n.name for n in tree] == ["equipment", "notes"]  # notes: the face titles
    assert [s.name for s in tree[0].sublayers] == ["equipment/ports", "equipment/labels"]
    assert all(isinstance(it, Use) for it in tree[0].sublayers[0].items)
