import pytest

from ictdesigntools.cabling.cables import (
    FillError,
    build_spec,
    merge_lines,
    parse_cables,
    rows_from_lines,
)


class TestParse:
    def test_presets_and_custom(self):
        lines = parse_cables("cat6:12/cat6a:4/0.28:3")
        assert [(line.token, line.count) for line in lines] == [
            ("cat6", 12),
            ("cat6a", 4),
            ("0.28", 3),
        ]
        assert lines[0].od == 0.23
        assert lines[2].od == 0.28

    def test_build_spec_skips_blank_rows(self):
        rows = [
            {"cable": "cat6", "od": "", "count": "4"},
            {"cable": "cat6a", "od": "", "count": ""},
            {"cable": "custom", "od": "0.28", "count": "2"},
        ]
        assert build_spec(rows) == "cat6:4/0.28:2"

    def test_custom_row_needs_od(self):
        with pytest.raises(FillError):
            build_spec([{"cable": "custom", "od": "", "count": "2"}])

    @pytest.mark.parametrize(
        "spec",
        ["", "/", "cat6", "cat6:0", "cat6:-1", "cat6:x", "cat6:1001", "bogus:2", "9:2", "0.01:2",
         "nan:2", "inf:2"],
    )  # fmt: skip
    def test_invalid(self, spec):
        with pytest.raises(FillError):
            parse_cables(spec)

    def test_too_many_lines(self):
        with pytest.raises(FillError):
            parse_cables("/".join(["cat6:1"] * 21))


def test_rows_round_trip():
    lines = parse_cables("cat6:3/0.28:2:t=40/cat6a:4:w=0.05")
    rows = rows_from_lines(lines)
    assert rows == [
        {"cable": "cat6", "od": "", "count": "3", "weight": "", "tension": ""},
        {"cable": "custom", "od": "0.28", "count": "2", "weight": "", "tension": "40"},
        {"cable": "cat6a", "od": "", "count": "4", "weight": "0.05", "tension": ""},
    ]
    assert build_spec(rows) == "cat6:3/0.28:2:t=40/cat6a:4:w=0.05"


def test_weights_default_and_override():
    preset, custom, heavy, custom_heavy = parse_cables("cat6:10/0.28:2/cat6:5:w=0.04/0.5:1:w=0.2")
    assert (preset.weight, preset.weight_set) == (0.026, False)
    assert preset.weight_total == pytest.approx(0.26)
    assert custom.weight is None and custom.weight_total is None
    assert (heavy.weight, heavy.weight_set, heavy.spec) == (0.04, True, "cat6:5:w=0.04")
    assert custom_heavy.weight == 0.2


@pytest.mark.parametrize(
    "spec",
    ["cat6:1:w=0", "cat6:1:w=-1", "cat6:1:w=9", "cat6:1:x=1", "cat6:1:w=abc", "cat6:1:w=nan"],
)
def test_bad_weights_rejected(spec):
    with pytest.raises(FillError):
        parse_cables(spec)


def test_overridden_weights_stay_separate_when_merged():
    merged, _ = merge_lines([parse_cables("cat6:2/cat6:3:w=0.05"), parse_cables("cat6:4")])
    assert [(line.count, line.weight) for line in merged] == [(6, 0.026), (3, 0.05)]


def test_pulling_limits_default_and_override():
    preset, custom, both = parse_cables("cat6:2/0.4:1/rg6:3:t=80:w=0.04")
    assert (preset.max_tension, preset.tension_set) == (25, False)
    assert custom.max_tension is None
    assert (both.max_tension, both.weight) == (80, 0.04)
    assert both.spec == "rg6:3:w=0.04:t=80"
    assert both.label == "RG-6 coax, 0.04 lb/ft, 80 lbf max pull"


@pytest.mark.parametrize("spec", ["cat6:1:t=0", "cat6:1:t=x", "cat6:1:t=99999", "cat6:1:t=inf"])
def test_bad_pulling_limits_rejected(spec):
    with pytest.raises(FillError):
        parse_cables(spec)
