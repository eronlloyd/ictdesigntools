import math

import pytest

from ictdesigntools.cabling.cables import CableLine, FillError
from ictdesigntools.pathways import conduit
from ictdesigntools.pathways.pull import (
    Run,
    Section,
    correction_factor,
    pull,
    tensions,
)
from ictdesigntools.units import ft_to_m, lbf_to_n

G = 9.80665
FT = ft_to_m(1)


def cat6(count, **kwargs):
    return [CableLine.of("cat6", count, **kwargs)]


class TestRun:
    def test_totals(self):
        run = Run((Section.straight(30), Section.bend(90), Section.up(3), Section.down(1.5)), 0.5)
        assert (run.length_m, run.bends_deg, run.friction) == (34.5, 90, 0.5)
        assert Run((Section.straight(1),)).friction == 0.35

    @pytest.mark.parametrize(
        "make",
        [lambda: Section("sideways", 1), lambda: Section.straight(0), lambda: Section.up(-5),
         lambda: Section.straight(2000), lambda: Section.bend(181), lambda: Section.bend(math.nan),
         lambda: Run(()), lambda: Run((Section.straight(1),), 2),
         lambda: Run((Section.straight(1),), 0), lambda: Run((Section.straight(1),) * 21)],
    )  # fmt: skip
    def test_invalid(self, make):
        with pytest.raises(FillError):
            make()


class TestTension:
    def test_straight_bend_and_vertical(self):
        sections = [Section.straight(100), Section.bend(90), Section.up(10), Section.down(200)]
        steps = tensions(sections, weight_kg_per_m=1.0, friction=0.5, w=1.0)
        assert steps[0].tension_n == pytest.approx(50 * G)
        assert steps[1].tension_n == pytest.approx(50 * G * math.exp(0.5 * math.pi / 2))
        assert steps[2].tension_n == pytest.approx(steps[1].tension_n + 10 * G)
        assert steps[3].tension_n == 0  # never below zero

    def test_pulling_toward_the_bends_is_worse(self):
        run = Run((Section.straight(30), Section.bend(90), Section.bend(90)))  # bends at end B
        p = pull("x", cat6(10), 50, run)
        assert p.forward_tension_n > p.backward_tension_n
        assert not p.best_is_forward and p.direction.startswith("feed at B")
        assert p.tension_n == p.backward_tension_n

    def test_up_becomes_down_in_reverse(self):
        p = pull("x", cat6(1), 25, Run((Section.up(100 * FT),)))
        assert p.forward_tension_n == pytest.approx(lbf_to_n(2.6))
        assert p.backward_tension_n == 0

    def test_allowable_derated_for_more_than_three(self):
        run = Run((Section.straight(3),))
        three, many = pull("x", cat6(3), 25, run), pull("x", cat6(4), 25, run)
        assert (three.allowable_n, three.derated) == (pytest.approx(lbf_to_n(75)), False)
        assert (many.allowable_n, many.derated) == (pytest.approx(lbf_to_n(80)), True)

    def test_custom_cables_need_weight_and_limit(self):
        run = Run((Section.straight(3),))
        p = pull("x", cat6(2) + [CableLine.custom(10, 1)], 25, run)
        assert not p.computed and p.pct is None and p.passes is None
        p = pull("x", cat6(2) + [CableLine.custom(10, 1, weight_kg_per_m=0.15)], 25, run)
        assert p.computed and p.allowable_n is None and p.passes is None
        p = pull("x", cat6(2) + [CableLine.custom(10, 1, weight_kg_per_m=0.15,
                                                  max_tension_n=450)], 25, run)  # fmt: skip
        assert p.passes is True

    def test_three_equal_cables_cradled_and_jam(self):
        w, jam = correction_factor([CableLine.custom(12.7, 3)], 38.1)
        assert w == pytest.approx(1 + 4 / 3 * (0.5 / 1.0) ** 2) and jam == pytest.approx(3.0)
        assert correction_factor(cat6(4), 38.1) == (1.0, None)
        p = pull("x", [CableLine.custom(12.7, 3, weight_kg_per_m=0.3)], 38.1,
                 Run((Section.straight(3),)))  # fmt: skip
        assert p.jam_risk


class TestConduit:
    RUN = Run((Section.straight(ft_to_m(100)), Section.bend(90), Section.straight(ft_to_m(50)),
               Section.bend(90), Section.straight(ft_to_m(20))))  # fmt: skip

    def test_same_tension_as_the_imperial_calculation(self):
        result = conduit.calculate("emt", 53, cat6(24), run=self.RUN)
        (p,) = result.pull.pulls
        assert p.weight_kg_per_m == pytest.approx(0.624 * 1.48816394)
        assert p.tension_n == pytest.approx(lbf_to_n(53.9), abs=lbf_to_n(0.05))
        assert result.pull.passes and result.pull.within_nec_bends
        assert not result.pull.within_bicsi  # 170 ft between pull points

    def test_each_subduct_is_its_own_pull(self):
        hdpe = conduit.SubductSpec.preset("hdpe-1")
        subducts = [conduit.Subduct(hdpe, cat6(4)), conduit.Subduct(hdpe, []),
                    conduit.Subduct(hdpe, [CableLine.of("rg6", 2)])]  # fmt: skip
        result = conduit.calculate("pvc40", 103, [], subducts, self.RUN)
        assert [p.label for p in result.pull.pulls] == ["Subduct 1", "Subduct 3"]
