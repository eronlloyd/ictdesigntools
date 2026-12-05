import math

import pytest

from ictdesigntools.cabling.cables import FillError, parse_cables
from ictdesigntools.pathways import conduit
from ictdesigntools.pathways.pull import (
    Run,
    Section,
    correction_factor,
    parse_run,
    pull,
    run_segment,
    tensions,
)

RUN = "run:s100:b90:s50:b90:s20"


class TestParse:
    def test_round_trip(self):
        run = parse_run(["f0.5", "s100", "b90", "u10", "d5"])
        assert run.friction == 0.5 and run.friction_set
        assert [s.token for s in run.sections] == ["s100", "b90", "u10", "d5"]
        assert run.segment == "run:f0.5:s100:b90:u10:d5"
        assert (run.length, run.bends) == (115, 90)

    def test_default_friction_is_left_out_of_the_url(self):
        run = parse_run(["s100"])
        assert run.friction == 0.35 and run.segment == "run:s100"

    @pytest.mark.parametrize(
        "parts",
        [[], ["x10"], ["s0"], ["s-5"], ["s9999"], ["b181"], ["bnan"], ["f2", "s1"], ["f0", "s1"],
         ["s1"] * 21],
    )  # fmt: skip
    def test_invalid(self, parts):
        with pytest.raises(FillError):
            parse_run(parts)

    def test_form_segment_skips_blank_rows(self):
        assert run_segment("", ["s", "b", "s"], ["100", "", "20"]) == "run:s100:s20"
        assert run_segment("0.5", ["s"], ["10"]) == "run:f0.5:s10"
        assert run_segment("0.5", ["s"], [""]) == ""


class TestTension:
    def test_straight_bend_and_vertical(self):
        steps = tensions([Section("s", 100), Section("b", 90), Section("u", 10), Section("d", 200)],
                         weight=1.0, friction=0.5, w=1.0)  # fmt: skip
        assert steps[0].tension == pytest.approx(50)
        assert steps[1].tension == pytest.approx(50 * math.exp(0.5 * math.pi / 2))
        assert steps[2].tension == pytest.approx(steps[1].tension + 10)
        assert steps[3].tension == 0  # never below zero

    def test_pulling_toward_the_bends_is_worse(self):
        run = parse_run(["s100", "b90", "b90"])  # bends at end B
        p = pull("x", parse_cables("cat6:10"), 2.0, run)
        assert p.forward_tension > p.backward_tension
        assert not p.best_is_forward and p.direction.startswith("feed at B")
        assert p.tension == p.backward_tension

    def test_up_becomes_down_in_reverse(self):
        run = parse_run(["u100"])
        p = pull("x", parse_cables("cat6:1"), 1.0, run)
        assert p.forward_tension == pytest.approx(2.6) and p.backward_tension == 0

    def test_allowable_derated_for_more_than_three(self):
        run = parse_run(["s10"])
        three = pull("x", parse_cables("cat6:3"), 1.0, run)
        many = pull("x", parse_cables("cat6:4"), 1.0, run)
        assert (three.allowable, three.derated) == (75, False)
        assert (many.allowable, many.derated) == (80, True)

    def test_custom_cables_need_weight_and_limit(self):
        run = parse_run(["s10"])
        p = pull("x", parse_cables("cat6:2/0.4:1"), 1.0, run)
        assert not p.computed and p.pct is None and p.passes is None
        p = pull("x", parse_cables("cat6:2/0.4:1:w=0.1"), 1.0, run)
        assert p.computed and p.allowable is None and p.passes is None
        p = pull("x", parse_cables("cat6:2/0.4:1:w=0.1:t=100"), 1.0, run)
        assert p.passes is True

    def test_three_equal_cables_cradled_and_jam(self):
        w, jam = correction_factor(parse_cables("0.5:3"), 1.5)
        assert w == pytest.approx(1 + 4 / 3 * (0.5 / 1.0) ** 2) and jam == 3.0
        assert correction_factor(parse_cables("cat6:4"), 1.5) == (1.0, None)
        p = pull("x", parse_cables("0.5:3:w=0.2"), 1.5, parse_run(["s10"]))
        assert p.jam_risk


class TestConduit:
    def test_run_in_spec_and_result(self):
        inp = conduit.parse_input(f"{RUN}/cat6:24")
        assert inp.spec == f"{RUN}/cat6:24"
        result = conduit.calculate("emt", "2", inp.loose, inp.subducts, inp.run)
        (p,) = result.pull.pulls
        assert p.weight == pytest.approx(0.624)
        assert p.tension == pytest.approx(53.9, abs=0.05)
        assert result.pull.passes and result.pull.within_nec_bends

    def test_each_subduct_is_its_own_pull(self):
        inp = conduit.parse_input(
            f"{RUN}/subduct:hdpe-1/cat6:4/subduct:hdpe-1/subduct:hdpe-1/rg6:2"
        )
        result = conduit.calculate("pvc40", "4", inp.loose, inp.subducts, inp.run)
        assert [p.label for p in result.pull.pulls] == ["Subduct 1", "Subduct 3"]


def test_run_dataclass_defaults():
    assert Run((Section("s", 1),)).segment == "run:s1"
