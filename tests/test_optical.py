import pytest

from ictdesigntools.transmission import optical
from ictdesigntools.transmission.optical import (
    OpticalError,
    calculate_loss,
    calculate_power,
    parse_loss,
    parse_power,
)


class TestLossBudget:
    def run(self, spec, wl="1550"):
        return calculate_loss(parse_loss(wl, spec))

    def test_adds_up_the_path_elements(self):
        r = self.run("length:10/conn:4:0.5/splice:6:0.1/splitter:1x32/other:1/margin:3")
        assert r.nominal == pytest.approx(0.28 * 10 + 4 * 0.5 + 6 * 0.1 + 17.4 + 1)
        assert r.total == pytest.approx(r.nominal + 3)
        assert [i.key for i in r.items] == ["fibre", "connectors", "splices", "splitter", "other"]

    def test_defaults_and_coefficient_by_wavelength(self):
        assert self.run("length:10", "1310").items[0].loss == pytest.approx(4.0)
        r = self.run("length:10/atten:0.2/conn:2")
        assert r.items[0].loss == pytest.approx(2.0)
        assert r.items[1].loss == pytest.approx(1.0)
        assert r.margin == 3

    def test_budget_check(self):
        ok = self.run("length:10/conn:2/budget:20")
        assert ok.passes and ok.remaining == pytest.approx(20 - ok.total)
        bad = self.run("length:50/budget:10")
        assert not bad.passes and bad.used_pct > 100
        assert self.run("length:10").passes

    def test_spec_round_trip(self):
        spec = "length:12.5/atten:0.3/conn:4:0.4/splice:6/splitter:1x8/other:2/margin:2/budget:25"
        assert parse_loss("1490", spec).spec == spec

    @pytest.mark.parametrize(
        "wl, spec, message",
        [
            ("1500", "length:1", "supported wavelength"),
            ("1550", "length:-1", "between"),
            ("1550", "length:abc", "not a valid"),
            ("1550", "length:1/length:2", "more than once"),
            ("1550", "color:1", "not a loss budget setting"),
            ("1550", "length:1/conn:1:2:3", "conn:count"),
            ("1550", "length:1/splitter:1x3", "not a supported splitter"),
        ],
    )
    def test_rejects_bad_input(self, wl, spec, message):
        with pytest.raises(OpticalError, match=message):
            calculate_loss(parse_loss(wl, spec))

    def test_needs_something_to_add_up(self):
        with pytest.raises(OpticalError, match="at least one"):
            self.run("length:0/margin:3")


class TestPowerBudget:
    def test_gpon_b_plus_budget(self):
        r = calculate_power(parse_power("gpon-b-plus", "atten:20"))
        assert r.max_attenuation == pytest.approx(1.5 + 28)
        assert r.min_attenuation == pytest.approx(5 + 8)
        assert r.rx_min == pytest.approx(-18.5) and r.rx_max == pytest.approx(-15)
        assert r.sensitivity_margin == pytest.approx(9.5)
        assert r.overload_headroom == pytest.approx(7)
        assert r.passes

    def test_penalty_and_margin_reduce_the_budget(self):
        r = calculate_power(parse_power("gpon-c-plus", "penalty:1/margin:3"))
        assert r.max_attenuation == pytest.approx(3 + 32 - 1 - 3)
        assert r.preset.spec_range == (17, 32)

    def test_too_much_attenuation_fails(self):
        r = calculate_power(parse_power("gpon-b-plus", "atten:30"))
        assert r.too_lossy and (not r.passes) and ("exceeds" in r.problem)

    def test_too_little_attenuation_overloads(self):
        r = calculate_power(parse_power("gpon-b-plus", "atten:5"))
        assert r.overloaded and (not r.passes) and ("overloaded" in r.problem)

    def test_margin_is_required_above_sensitivity(self):
        assert calculate_power(parse_power("gpon-b-plus", "margin:3/atten:26")).passes
        assert not calculate_power(parse_power("gpon-b-plus", "margin:3/atten:27")).passes

    def test_best_case_attenuation_drives_overload(self):
        r = calculate_power(parse_power("gpon-b-plus", "atten:20/attenmin:10"))
        assert r.rx_max == pytest.approx(-5) and r.overloaded

    def test_no_usable_range(self):
        r = calculate_power(parse_power("custom", "pmin:-10/pmax:5/sens:-12/ovl:-3"))
        assert not r.range_valid and (not r.passes) and ("no usable" in r.problem)

    def test_spec_round_trip(self):
        spec = "pmin:1.5/pmax:5/sens:-28/ovl:-8/penalty:0/margin:0/atten:20/attenmin:18"
        assert parse_power("gpon-b-plus", spec).spec == spec

    @pytest.mark.parametrize(
        "preset, spec, message",
        [
            ("nope", "", "equipment preset"),
            ("custom", "pmin:9/pmax:1", "cannot exceed"),
            ("custom", "sens:-5/ovl:-10", "higher than receiver sensitivity"),
            ("custom", "atten:5/attenmin:6", "cannot exceed"),
            ("custom", "volume:1", "not a power budget setting"),
            ("custom", "margin:x", "not a valid"),
        ],
    )
    def test_rejects_bad_input(self, preset, spec, message):
        with pytest.raises(OpticalError, match=message):
            parse_power(preset, spec)

    def test_transceiver_presets(self):
        wanted = {
            "1000base-lx": 1310,
            "1000base-bx10-d": 1490,
            "10gbase-er": 1550,
            "10gbase-zr": 1550,
        }
        for slug, nm in wanted.items():
            preset = optical.POWER_PRESETS[slug]
            assert f"{nm} nm" in preset.label
            inp = optical.PowerInput.make(slug)
            assert inp.pmin <= inp.pmax and inp.sens < inp.ovl
        groups = {p.family for p in optical.POWER_PRESETS.values()}
        assert len(groups) == 3
