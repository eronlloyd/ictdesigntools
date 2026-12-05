import pytest

from ictdesigntools import units


def test_exact_factors():
    assert units.in_to_mm(1) == 25.4
    assert units.ft_to_m(1) == 0.3048
    assert units.N_PER_LBF == pytest.approx(4.4482216152605, abs=1e-12)
    assert units.lb_per_ft_to_kg_per_m(1) == pytest.approx(1.48816394, abs=1e-8)
    assert units.M3_PER_YD3 == pytest.approx(0.764554857984)


@pytest.mark.parametrize(
    ("there", "back"),
    [("in_to_mm", "mm_to_in"), ("in2_to_mm2", "mm2_to_in2"), ("ft_to_m", "m_to_ft"),
     ("lb_per_ft_to_kg_per_m", "kg_per_m_to_lb_per_ft"), ("lbf_to_n", "n_to_lbf"),
     ("lb_to_kg", "kg_to_lb")],
)  # fmt: skip
def test_round_trips(there, back):
    assert getattr(units, back)(getattr(units, there)(0.23)) == pytest.approx(0.23)
