"""The OTDR field table (data/sor.toml) keeps its clean-room promises.

Every row names its source and status; a confirmed row has evidence; evidence names samples the
file lists; and types, units and versions come from the small vocabulary the reader understands.
"""

import re

import pytest

from ictdesigntools.data import load, rows

TABLE = load("sor")
STATUSES = {"confirmed", "provisional", "disputed"}
SAMPLES = {row["id"] for row in TABLE["sample"]}
CHECKS = {row["id"] for row in TABLE["check"]}
BLOCKS = {row["name"] for row in TABLE["block"]}
TYPE = re.compile(r"^(?:[ui](?:8|16|32|64)|f32|f64)(?:\[\d*\])?$|^str(?::\d+)?$|^bytes:\d+$")
UNITS = {"byte", "s", "ps", "ns", "nm", "dB", "dB/km", "distance_units"}
ROWS = ["block", "field", "group", "event_kind", "quirk", "formula", "format_version"]


@pytest.mark.parametrize("table", [*ROWS, "source", "sample", "check"])
def test_every_row_cites_a_source(table):
    assert rows("sor", table)


@pytest.mark.parametrize("table", ROWS)
def test_every_row_has_a_status_and_confirmed_rows_have_evidence(table):
    for row in rows("sor", table):
        assert row["status"] in STATUSES, row
        if row["status"] == "confirmed":
            assert row.get("evidence"), row


def test_evidence_names_listed_samples_and_checks():
    found = [e for t in ROWS for row in TABLE[t] for e in row.get("evidence", [])]
    found += TABLE["layout"]["evidence"] + TABLE["checksum"]["evidence"]
    for item in found:
        sample, _, check = item.partition(": ")
        pattern = re.compile("^" + re.escape(sample).replace(r"\*", ".*") + "$")
        assert any(pattern.match(s) for s in SAMPLES), item
        assert check.split(" (")[0] in CHECKS, item


def test_fields_belong_to_known_blocks_and_use_the_vocabulary():
    for row in TABLE["field"]:
        assert row["block"] in BLOCKS, row
        assert TYPE.match(row["type"]), row
        assert row.get("unit", "byte") in UNITS, row
        assert set(row["versions"]) <= {1, 2}, row
        assert set(row["verified_versions"]) <= set(row["versions"]), row
        if row["type"].endswith("[]"):
            names = {r["name"] for r in TABLE["field"] if r["block"] == row["block"]}
            assert row["count"] in names, row


def test_quirks_named_by_fields_exist():
    quirks = {row["name"] for row in TABLE["quirk"]}
    for row in TABLE["field"]:
        assert set(row.get("quirks", [])) <= quirks, row


def test_every_sample_is_pinned_by_hash():
    for row in TABLE["sample"]:
        assert re.fullmatch(r"[0-9a-f]{64}", row["sha256"]), row
