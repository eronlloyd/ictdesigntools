import doctest
from itertools import pairwise
from pathlib import Path

import pytest

from ictdesigntools.cabling import racksheet, trace
from ictdesigntools.cabling.racksheet import Flag, over_equipment, rack_sheet, turns
from ictdesigntools.draw import Polygon, Polyline, Text, to_svg
from ictdesigntools.draw.sheets import View

ROW = Path(__file__).parent / "data" / "trace-row.json"

BUSY = {
    "trace": "1.0", "admin_class": 1,
    "planes": [{"name": "frontend"}, {"name": "storage"}, {"name": "oob"}],
    "device_types": {
        "leaf": {"model": "Leaf", "role": "network",
                 "front_ports": [{"type": "lc", "count": 16, "name": "Eth{n}", "positions": 2}]},
        "mgmt": {"model": "Management switch", "role": "network",
                 "front_ports": [{"type": "8p8c", "count": 24}]},
        "srv": {"model": "Server", "u_height": 2, "role": "server",
                "front_ports": [{"type": "lc", "count": 2, "name": "P{n}", "positions": 2},
                                {"type": "8p8c", "count": 1, "name": "BMC"}]},
        "pp12": {"model": "LC panel", "front_ports": [{"type": "lc", "count": 12}],
                 "rear_ports": [{"type": "mpo", "count": 1, "positions": 12,
                                 "name": "MPO {n}"}]},
    },
    "racks": [
        {"id": "AD02", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
            {"name": "PP-A", "device_type": "pp12", "position": 42},
            {"name": "LEAF-1", "device_type": "leaf", "position": 40},
            {"name": "MGMT-1", "device_type": "mgmt", "position": 38},
            {"name": "CU-PP", "device_type": "patch-panel-24-1u", "position": 36},
            {"name": "SRV-1", "device_type": "srv", "position": 30}]},
        {"id": "AD03", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
            {"name": "PP-B", "device_type": "pp12", "position": 42},
            {"name": "SRV-2", "device_type": "srv", "position": 30},
            {"name": "SRV-3", "device_type": "srv", "position": 26}]},
        {"id": "AD04", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
            {"name": "PP-C", "device_type": "pp12", "position": 42}]},
    ],
    "connections": [
        {"a": ["PP-A rear MPO 1"], "b": ["PP-B rear MPO 1"], "assembly": "mpo12-trunk-om4-15m",
         "plane": "storage", "polarity": "B"},
        {"a": ["LEAF-1 front Eth1"], "b": ["PP-A front 1", "PP-A front 2"],
         "assembly": "lc-lc-duplex-om4-2m", "plane": "storage"},
        {"a": ["SRV-2 front P1"], "b": ["PP-B front 1", "PP-B front 2"],
         "assembly": "lc-lc-duplex-om4-2m", "plane": "storage"},
        {"a": ["SRV-1 front P1"], "b": ["LEAF-1 front Eth2"], "assembly": "lc-lc-duplex-os2-3m",
         "plane": "frontend"},
        {"a": ["SRV-2 front P2"], "b": ["LEAF-1 front Eth3"], "assembly": "lc-lc-duplex-os2-3m",
         "plane": "frontend"},
        {"a": ["SRV-3 front P2"], "b": ["LEAF-1 front Eth4"], "assembly": "lc-lc-duplex-os2-3m",
         "plane": "frontend"},
        {"a": ["SRV-1 front BMC"], "b": ["MGMT-1 front 1"], "assembly": "cat6a-8p8c-3m",
         "plane": "oob"},
        {"a": ["SRV-2 front BMC"], "b": ["MGMT-1 front 2"], "assembly": "cat6a-8p8c-3m",
         "plane": "oob"},
        {"a": ["SRV-3 front BMC"], "b": ["MGMT-1 front 3"], "assembly": "cat6a-8p8c-3m",
         "plane": "oob"},
        {"a": ["LEAF-1 front Eth6"], "b": ["PP-C front 5", "PP-C front 6"],
         "assembly": "lc-lc-duplex-om4-2m", "plane": "storage", "status": "planned"},
        {"a": ["LEAF-1 front Eth5"], "b": ["PP-C front 3", "PP-C front 4"],
         "assembly": "lc-lc-duplex-om4-2m", "plane": "storage"},
        {"a": ["MGMT-1 front 24"], "b": ["CU-PP rear 1"], "type": "cat6a", "plane": "oob"},
    ],
}  # fmt: skip


@pytest.fixture
def busy() -> trace.Trace:
    return trace.Trace.from_dict(BUSY)


def test_module_examples():
    assert doctest.testmod(racksheet).failed == 0


def test_the_sample_row(tmp_path):
    doc = trace.load(ROW)
    sheet = rack_sheet(doc)
    assert sheet.problems == []
    assert set(sheet.routes) == {0, 1, 2}
    assert turns(sheet.routes[0]) == 4  # the trunk, rear to rear between racks
    assert turns(sheet.routes[1]) == 2 and turns(sheet.routes[2]) == 2
    assert [r["id"] for r in sheet.rows] == [r["id"] for r in doc.schedule()]
    assert sheet.schedule_csv() == doc.schedule_csv()


def test_routes_keep_to_their_budget_and_off_equipment(busy):
    sheet = rack_sheet(busy, ["AD02", "AD03"], scale="1:5")
    assert sheet.problems == []
    kinds = {i: "row" if turns(p) > 2 else "rack" for i, p in sheet.routes.items()}
    assert kinds[0] == kinds[4] == kinds[5] == "row"  # between racks: 4 turns
    assert kinds[1] == kinds[3] == "rack"
    assert all(turns(p) <= 4 for p in sheet.routes.values())


def test_tracks_are_pitch_apart(busy):
    sheet = rack_sheet(busy, ["AD02", "AD03"], scale="1:5")
    pitch = 1.5 * 5
    verticals = {}
    for i, pts in sheet.routes.items():
        for (x1, y1), (x2, y2) in pairwise(pts):
            if x1 == x2:
                verticals.setdefault(round(x1, 6), []).append((min(y1, y2), max(y1, y2), i))
    xs = sorted(verticals)
    # No two connections share a track where they overlap (G-2).
    for runs in verticals.values():
        for a in runs:
            for b in runs:
                if a[2] != b[2]:
                    assert a[1] <= b[0] or b[1] <= a[0]
    gaps = [b - a for a, b in pairwise(xs)]
    assert min(gaps) >= pitch - 1e-6


def test_flags_name_both_ends(busy):
    sheet = rack_sheet(busy, ["AD02", "AD03"], scale="1:5")
    assert Flag(10, "LEAF-1 Eth5", "AD04-42:03", "LEAF-1 Eth5 \\ AD04-42:03") in sheet.flags
    # front to rear in one rack: a flag at each end, each naming the other (F-2)
    ends = {(f.at, f.to) for f in sheet.flags if f.connection == 11}
    assert ends == {("MGMT-1 24", "AD02-36:01"), ("AD02-36:01", "MGMT-1 24")}
    texts = {t.text for t in sheet.drawing.items if isinstance(t, Text)}
    assert "to AD04-42:03" in texts


def test_encoding(busy):
    sheet = rack_sheet(busy, ["AD02", "AD03"], scale="1:5")
    d = sheet.drawing
    colors = busy.plane_colors()
    styles = {it.meta.data and dict(it.meta.data).get("connection"): d.styles[it.style]
              for it in d.items if isinstance(it, Polyline) and it.meta}  # fmt: skip
    assert styles["0"].stroke == colors["storage"]  # K-1
    assert styles["0"].linetype == "DASHED"  # K-3: multimode
    assert styles["3"].linetype is None and not styles["3"].dash  # single-mode
    assert styles["6"].dash  # copper
    assert styles["0"].width > styles["1"].width  # K-4: the trunk is an array
    badges = [t.text for t in d.items if isinstance(t, Text) and "jacket" in t.text]
    assert any("aqua jacket" in b for b in badges)  # K-2: physical colors as text


def test_text_prints_at_least_2_5_mm(busy):
    sheet = rack_sheet(busy, ["AD02", "AD03"], scale="1:10")
    assert min(t.size for t in sheet.drawing.items if isinstance(t, Text)) / 10 >= 2.5 - 1e-9


def test_lane_overflow_is_reported(busy):
    sheet = rack_sheet(busy, ["AD02", "AD03"], scale="1:10")
    assert {p.rule for p in sheet.problems} == {"G-2"}
    assert any("MGMT-1" in p.message for p in sheet.problems)
    assert "MGMT-1" in sheet.details  # 24 ports across 1U at 1:10 (V-2)


def test_crossings_cased_or_broken(busy):
    cased = rack_sheet(busy, ["AD02", "AD03"], scale="1:5")
    broken = rack_sheet(busy, ["AD02", "AD03"], scale="1:5", crossings="break")
    white = [it for it in cased.drawing.items if getattr(it, "stroke", None) == "#ffffff"]
    assert white  # G-4: casings
    pieces = [it for it in broken.drawing.items if isinstance(it, Polyline)]
    whole = [it for it in cased.drawing.items if isinstance(it, Polyline)]
    assert len(pieces) > len(whole)
    assert not [it for it in broken.drawing.items if getattr(it, "stroke", None) == "#ffffff"]


def test_plane_gutters_and_underfloor_bus(busy):
    busy.gutters = "plane"
    sheet = rack_sheet(busy, ["AD02", "AD03"], scale="1:5", bus="bottom")
    assert sheet.problems == []
    notes = " ".join(t.text for t in sheet.drawing.items if isinstance(t, Text))
    assert "Gutters by plane" in notes and "underfloor" in notes
    trunk = sheet.routes[0]
    assert max(y for _, y in trunk) > 42 * 44.45  # under the racks


def test_checks():
    assert turns([(0, 0), (10, 0), (10, 10), (20, 10)]) == 2
    assert turns([(0, 0), (10, 0), (12, 2), (12, 10)]) == 1  # a chamfer is one turn
    assert over_equipment([(0, 5), (30, 5)], [(10, 0, 10, 10), (40, 0, 5, 5)]) == [0]


def test_outputs_and_a_sheet_view(busy):
    sheet = rack_sheet(busy, ["AD02"], faces=("front",), scale="1:10")
    svg = to_svg(sheet.drawing, interactive=True)
    assert 'data-kind="cable"' in svg and 'data-kind="flag"' in svg
    items, s, _ = View(sheet.drawing, (0, 0, 400, 300), scale=sheet.scale).place("metric", {})
    assert s.label == "1:10"
    assert any(isinstance(it, Polygon) for it in items)
    table = sheet.table()
    assert table.rows and table.columns[0].heading == "ID"


def test_a_short_rack_id_must_name_one_rack(busy):
    busy.racks[0] = trace.RackEntry("1DC.AD02", busy.racks[0].rack_type, busy.racks[0].devices)
    busy.racks[1] = trace.RackEntry("2DC.AD02", busy.racks[1].rack_type, busy.racks[1].devices)
    with pytest.raises(KeyError, match=r"1DC\.AD02, 2DC\.AD02"):
        rack_sheet(busy, "AD02")
    assert rack_sheet(busy, "2DC.AD02", scale="1:5").rows


def test_bad_arguments(busy):
    with pytest.raises(KeyError):
        rack_sheet(busy, "ZZ99")
    with pytest.raises(ValueError):
        rack_sheet(busy, scale="NTS")
    with pytest.raises(ValueError):
        rack_sheet(busy, bus="side")
    with pytest.raises(ValueError):
        rack_sheet(busy, crossings="hop")
