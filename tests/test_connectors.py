import io
import itertools

import pytest

from ictdesigntools.cabling.connectors import (
    OPENING_MM,
    connector,
    connector_component,
    connectors,
    panel_drawing,
    panel_layout,
    patch_panel,
)
from ictdesigntools.draw import RACK_UNIT_MM, RACK_WIDTH_MM, Use, to_svg
from ictdesigntools.spaces.racks import Device, Rack, device_type, elevation, rack_type


class TestFootprints:
    def test_every_connector_has_a_netbox_type_and_a_source(self):
        found = connectors()
        assert {"8p8c", "lc", "sc", "sn", "mpo", "mmc", "f"} <= set(found)
        for c in found.values():
            assert c.netbox_type and c.source and c.width_mm > 0 and c.height_mm > 0
        # A NetBox port is one connector: each LC is a port, two to a duplex adapter.
        lc = connector("lc")
        assert (lc.positions, lc.per_adapter) == (1, 2)
        assert connector("mpo").positions == 12 and connector("sn").positions == 2

    def test_footprint_by_netbox_type(self):
        from ictdesigntools.cabling.connectors import connector_for

        assert connector_for("lc").slug == "lc" and connector_for("110-punch") is None
        assert connector_for("other") is None  # ambiguous: name the footprint
        assert connector_for("other", "mmc").slug == "mmc"

    def test_unknown_connector(self):
        with pytest.raises(ValueError, match="Unknown connector"):
            connector("rj11")

    def test_one_component_per_connector(self):
        assert connector_component("lc") is connector_component("lc")
        assert connector_component("f").items[0].r == pytest.approx(9.53 / 2)


class TestLayout:
    def test_24_and_48_ports_from_one_function(self):
        one = panel_layout(24, "8p8c", 1)
        two = panel_layout(48, "8p8c", 2)
        assert len({p.y for p in one}) == 1 and len({p.y for p in two}) == 2
        assert [p.n for p in two] == list(range(1, 49))
        # Port 25 starts the second row, under port 1.
        assert two[24].x == pytest.approx(two[0].x) and two[24].y > two[0].y

    def test_ports_stay_in_the_opening_without_overlapping(self):
        for ports, slug, u in ((24, "8p8c", 1), (48, "lc", 1), (96, "lc", 4), (24, "f", 1)):
            places = panel_layout(ports, slug, u)
            w = connector(slug).width_mm
            left = (RACK_WIDTH_MM - OPENING_MM) / 2
            assert min(p.x for p in places) - w / 2 >= left
            assert max(p.x for p in places) + w / 2 <= left + OPENING_MM
            assert all(0 < p.y < u * RACK_UNIT_MM for p in places)
            row = sorted((p for p in places if p.y == places[0].y), key=lambda p: p.x)
            assert all(b.x - a.x >= w for a, b in itertools.pairwise(row))

    def test_rows_of_whole_groups(self):
        places = panel_layout(96, "mpo", 4)
        assert len({p.y for p in places}) == 4  # 4 × 24 rather than 3 × 32

    def test_ports_share_adapters(self):
        places = panel_layout(48, "lc", 1)
        assert len({p.adapter for p in places}) == 24
        one, two = places[0], places[1]
        assert one.adapter == two.adapter and one.x == two.x and one.y < two.y
        assert one.ay == two.ay and one.y < one.ay < two.y
        mmc = panel_layout(96, "mmc", 1)
        assert len({p.adapter for p in mmc}) == 48

    def test_too_many_ports(self):
        with pytest.raises(ValueError, match="do not fit"):
            panel_layout(72, "8p8c", 1)
        with pytest.raises(ValueError):
            panel_layout(0, "8p8c", 1)


class TestPanels:
    def test_same_parameters_same_component(self):
        assert patch_panel(24, "8p8c") is patch_panel(24, "8p8c")
        assert patch_panel(24, "8p8c") is not patch_panel(48, "8p8c", 2)
        uses = [i for i in patch_panel(48, "8p8c", 2).items if isinstance(i, Use)]
        assert len(uses) == 48 and {u.component.name for u in uses} == {"connector-8p8c"}
        lc = [i.component.name for i in patch_panel(48, "lc").items if isinstance(i, Use)]
        assert lc.count("adapter-lc") == 24 and lc.count("connector-lc") == 48

    def test_svg_writes_each_component_once(self):
        svg = to_svg(panel_drawing(48, "8p8c", 2))
        assert svg.count('id="c-connector-8p8c"') == 1 and svg.count("<use") == 49

    def test_dxf_blocks(self):
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesigntools.draw.dxf import to_dxf

        doc = ezdxf.read(io.StringIO(to_dxf(panel_drawing(24, "lc")).decode()))
        names = {b.name for b in doc.blocks}
        assert any("connector-lc" in n for n in names)


def rack_with_ports():
    return Rack(rack_type("generic-cabinet-42u-600x1070"), [
        Device(device_type("patch-panel-24-1u"), 42, name="PP-A"),
        Device(device_type("fiber-enclosure-1u"), 40, name="FE-1"),
        Device(device_type("server-2u"), 20),
    ])  # fmt: skip


class TestElevationPorts:
    def test_device_types_carry_netbox_port_templates(self):
        dt = device_type("patch-panel-24-1u")
        assert [(t.type, t.count) for t in dt.front_ports] == [("8p8c", 24)]
        assert [(t.type, t.count) for t in dt.rear_ports] == [("110-punch", 24)]
        assert dt.front_ports[0].names()[:2] == ["1", "2"]

    def test_front_ports_map_to_rear_positions_as_netbox_does(self):
        from ictdesigntools.spaces.racks import DeviceType, PortMapping, PortTemplate

        fe = device_type("fiber-enclosure-1u")
        maps = fe.port_mappings
        assert len(maps) == 48
        assert maps[0] == PortMapping("1", 1, "MPO 1", 1)
        assert maps[12] == PortMapping("13", 1, "MPO 2", 1)
        # Duplex SN front ports carry two positions each onto one MPO-24.
        sn = DeviceType("SN cassette", front_ports=(PortTemplate("sn", 12, positions=2),),
                        rear_ports=(PortTemplate("mpo", 1, "MPO", positions=24),))  # fmt: skip
        got = [(m.front_port, m.front_position, m.rear_position) for m in sn.port_mappings]
        assert got[:3] == [
            ("1", 1, 1), ("1", 2, 2), ("2", 1, 3)]  # fmt: skip
        with pytest.raises(ValueError, match="do not match"):
            DeviceType("Bad", front_ports=(PortTemplate("lc", 24),),
                       rear_ports=(PortTemplate("mpo", 1, positions=12),))  # fmt: skip

    def test_mmc_ports_by_footprint(self):
        from ictdesigntools.spaces.racks import DeviceType, PortTemplate

        dt = DeviceType("MMC panel", front_ports=(
            PortTemplate("other", 48, connector="mmc", positions=16),))  # fmt: skip
        rack = Rack(rack_type("generic-cabinet-42u-600x1070"), [Device(dt, 10, name="MMC-1")])
        svg = to_svg(elevation(rack, ports=True))
        assert svg.count('data-kind="port"') == 48 and 'data-positions="16"' in svg

    def test_ports_off_by_default(self):
        assert 'data-kind="port"' not in to_svg(elevation(rack_with_ports()))

    def test_each_port_has_a_meta_id(self):
        svg = to_svg(elevation(rack_with_ports(), ports=True))
        assert svg.count('data-kind="port"') == 24 + 48
        assert 'data-id="device-0-front-port-24"' in svg
        assert 'data-id="device-1-front-port-48"' in svg and 'data-type="lc"' in svg
        # A copper panel's 110 punch-downs have no footprint, and it is not full depth.
        assert "rear-port" not in svg

    def test_pdf_and_dxf(self):
        d = elevation(rack_with_ports(), ports=True)
        pytest.importorskip("reportlab")
        from ictdesigntools.draw.pdf import to_reportlab

        assert to_reportlab(d, 500, 700) is not None
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesigntools.draw.dxf import to_dxf

        doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
        assert len(doc.modelspace().query("INSERT")) == 24 + 48 + 24  # ports and LC adapters
