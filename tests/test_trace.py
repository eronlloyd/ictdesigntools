import dataclasses
import json
from pathlib import Path

import pytest

from ictdesigntools.cabling import trace
from ictdesigntools.cabling.trace import Connection, Placement, RackEntry, Trace
from ictdesigntools.spaces.racks import PortTemplate

ROW = Path(__file__).parent / "data" / "trace-row.json"


@pytest.fixture
def doc() -> Trace:
    return trace.load(ROW)


def rules(doc: Trace) -> list[str]:
    return [p.rule for p in doc.problems()]


def test_the_sample_record_is_clean(doc):
    assert doc.problems() == []
    assert [r.id for r in doc.racks] == ["1DC.AD02", "1DC.AD03"]
    assert doc.device_types["leaf-8"].front_ports[0].names()[:2] == ["Eth1", "Eth2"]


def test_round_trip(doc, tmp_path):
    assert trace.loads(trace.dumps(doc)) == doc
    path = tmp_path / "row.trace.json"
    trace.save(doc, path)
    assert trace.load(path) == doc


def test_json_round_trip_is_byte_stable():
    text = ROW.read_text(encoding="utf-8")
    assert trace.dumps(trace.loads(text)) == text


def test_json_is_plain_data_without_defaults(doc):
    data = json.loads(trace.dumps(doc))
    assert data["trace"] == "1.0"
    assert "gutters" not in data  # the default
    assert data["connections"][1] == {
        "a": ["LEAF-1 front Eth1"],
        "b": ["PP-A front 1", "PP-A front 2"],
        "assembly": "lc-lc-duplex-om4-2m",
        "plane": "storage",
    }


def test_identifiers_follow_tia_606_for_panels_and_names_for_equipment(doc):
    assert doc.identifier("PP-A rear MPO 1") == "1DC.AD02-42:MPO1"
    assert doc.identifier("PP-B front 7") == "1DC.AD03-42:07"
    assert doc.identifier("LEAF-1 front Eth1") == "LEAF-1 Eth1"
    assert [doc.kind(i) for i in range(3)] == ["cable", "cord", "cord"]
    assert doc.label(0) == "AD02-42:MPO1 / AD03-42:MPO1"
    assert doc.label(1) == "LEAF-1 Eth1 \\ AD02-42:01"


def test_schedule(doc):
    rows = doc.schedule()
    assert list(rows[0]) == list(trace.SCHEDULE_COLUMNS)
    assert rows[0]["media"] == "multimode"
    assert rows[0]["polarity"] == "Method B"
    assert rows[1]["polarity"] == "Type-B"
    assert rows[0]["length_m"] == 15
    lines = doc.schedule_csv().splitlines()
    assert lines[0] == ",".join(trace.SCHEDULE_COLUMNS)
    assert len(lines) == 4


def test_path_counts_mated_pairs_and_crosses_the_pair(doc):
    hops = doc.path("LEAF-1 front Eth1")
    assert [str(h) for h in hops] == [
        "LEAF-1 Eth1.1", "1DC.AD02-42:02 (1C)", "1DC.AD02-42:MPO1.2",
        "1DC.AD03-42:MPO1.11 (2C)", "1DC.AD03-42:11", "SRV-1 P1.2 (2C)",
    ]  # fmt: skip
    assert hops[-1].mated == 2
    # The interface's receive lane comes back from the server's transmit lane (rule E-7).
    back = doc.path("LEAF-1 front Eth1", 2)[-1]
    assert (back.identifier, back.position) == ("SRV-1 P1", 1)


def test_an_uncrossed_duplex_channel_breaks_p2(doc):
    # A straight trunk between two A-to-B cords: transmit lands on transmit.
    doc.connections[0] = dataclasses.replace(doc.connections[0], assembly="", type="mmf-om4")
    doc.connections[2] = dataclasses.replace(doc.connections[2], b=("PP-B front 1", "PP-B front 2"))
    assert rules(doc) == ["P-2"]
    assert doc.problems()[0].message == (
        "LEAF-1 Eth1.1 and LEAF-1 Eth1.2 land on SRV-1 P1.1 and SRV-1 P1.2: transmit does not "
        "meet receive."
    )


def test_a_duplex_check_still_reads_two_simplex_ports(doc):
    # Equipment modeled a port per fiber (the draft-1 way) is checked by the port pair.
    doc.device_types["server-2"] = dataclasses.replace(
        doc.device_types["server-2"], front_ports=(PortTemplate("lc", 2, "P{n}"),)
    )
    doc.connections[2] = dataclasses.replace(
        doc.connections[2], a=("SRV-1 front P1", "SRV-1 front P2")
    )
    assert doc.problems() == []
    doc.connections[2] = dataclasses.replace(
        doc.connections[2], b=("PP-B front 12", "PP-B front 11")
    )
    assert rules(doc) == ["P-2"]


def test_record_level_problems(doc):
    doc.admin_class = 3
    doc.gutters = "sideways"
    doc.version = "0.9"
    assert rules(doc) == ["R-7", "C-5", "ID-2", "ID-2"]  # two racks without a building


@pytest.mark.parametrize(("change", "rule"), [
    ({"plane": "front-end"}, "R-4"),
    ({"status": "removed"}, "R-5"),
    ({"polarity": "D"}, "P-1"),
    ({"length_m": -2.0}, "R-6"),
    ({"assembly": "no-such-cord"}, "R-2"),
    ({"type": "fiber"}, "R-2"),
    ({"a": ("LEAF-1 Eth1",)}, "R-2"),
])  # fmt: skip
def test_connection_problems(doc, change, rule):
    doc.connections[1] = dataclasses.replace(doc.connections[1], **change)
    assert rule in rules(doc)


def test_rack_problems(doc):
    doc.racks.append(RackEntry("AD-4", "generic-cabinet-42u-600x1070"))
    assert rules(doc) == ["ID-3"]
    doc.racks[-1] = RackEntry("AD04", "no-such-rack", (Placement("PP-A", "no-such-device"),))
    assert rules(doc) == ["R-3", "ID-5", "R-3"]


def test_devices_that_overlap_break_r3(doc):
    devices = (*doc.racks[0].devices, Placement("PP-C", "fiber-enclosure-1u", 42))
    doc.racks[0] = dataclasses.replace(doc.racks[0], devices=devices)
    assert rules(doc) == ["R-3"]


def test_plant_problems_carry_their_rules(doc):
    doc.connections.append(Connection(("PP-A front 1",), ("PP-B front 1",)))
    doc.connections.append(Connection(("PP-A front 99",), ("PP-B front 2",)))
    assert rules(doc) == ["R-2", "R-2"]
    doc.connections[-2:] = [Connection(("PP-A rear MPO 2",), ("PP-B front 3",),
                                       "lc-lc-duplex-om4-2m")]  # fmt: skip
    assert set(rules(doc)) == {"P-4"}


def test_loading_refuses_what_is_not_a_record():
    with pytest.raises(ValueError, match="version"):
        trace.loads('{"title": "x"}')
    with pytest.raises(ValueError, match="Unknown keys"):
        trace.loads('{"trace": "1.0", "shade": "red"}')
    with pytest.raises(ValueError):  # TOML and other text is not a record
        trace.loads('trace = "1.0"')
    with pytest.raises(ValueError, match="not a port"):
        trace.port("PP-A MPO 1")


def test_schema_describes_the_json_form(doc):
    s = trace.schema()
    data = doc.to_dict()
    assert set(data) <= set(s["properties"])
    assert set(s["required"]) <= set(data)
    for table in ("racks", "connections", "planes"):
        allowed = set(s["properties"][table]["items"]["properties"])
        for row in data[table]:
            assert set(row) <= allowed
    connection = s["properties"]["connections"]["items"]["properties"]
    assert set(connection) == {f.name for f in dataclasses.fields(Connection)}
    assert json.loads(json.dumps(s)) == s


def test_the_published_schema_is_up_to_date():
    published = Path(__file__).parents[1] / "docs" / "standards" / "trace-1.0.schema.json"
    assert json.loads(published.read_text()) == trace.schema(), (
        "Run: uv run python -c 'from ictdesigntools.cabling import trace; import json; "
        "print(json.dumps(trace.schema(), indent=2))' > docs/standards/trace-1.0.schema.json"
    )


def test_plane_colors_keep_their_own_and_fill_in_the_rest(doc):
    doc.planes.append(trace.Plane("front-end"))
    assert doc.plane_colors() == {"storage": "#009E73", "front-end": "#0072B2"}


def test_path_drawing(doc):
    d = doc.path_drawing("LEAF-1 front Eth1")
    assert d.title == "Path trace: LEAF-1 Eth1 to SRV-1 P1 (NTS)"
    assert d.desc == "6 hops, 2 mated pairs."
    texts = [it.text for it in d.items if hasattr(it, "text")]
    assert "AD02-42:MPO1 / AD03-42:MPO1" in texts
    assert "mpo12-trunk-om4-15m · multimode · Method B · 15 m" in texts
    assert "2 mated pairs" in texts
    lines = [it for it in d.items if getattr(it, "layer", "") == "cabling" and hasattr(it, "x1")]
    assert len(lines) == 3
    assert {it.stroke for it in lines} == {"#009E73"} and all(it.dash for it in lines)
