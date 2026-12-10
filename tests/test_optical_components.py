import pytest

from ictdesigntools.optical import components
from ictdesigntools.optical.components import ComponentError, grade, return_loss_grade, splitter


def test_grades_order_and_modes():
    single = [g.grade for g in components.grades("single")]
    assert single == ["B", "C", "D"]
    assert all(g.mean_db < g.max_db for g in components.grades())
    assert grade("b") is grade("B")
    with pytest.raises(ComponentError, match="not a defined attenuation grade"):
        grade("A")  # under study


def test_return_loss_grades():
    assert [return_loss_grade(g).min_db for g in "1234"] == [60, 45, 35, 26]
    assert return_loss_grade(1).unmated_min_db == 55
    assert return_loss_grade("2m").reflectance_db == -20
    with pytest.raises(ComponentError):
        return_loss_grade("5")


def test_splitter_limits_follow_g671():
    s = splitter(8)
    assert (s.min_il_db, s.max_il_db) == (8.1, 11.4)
    assert s.uniformity_db == pytest.approx(3.0)
    assert s.reflectance_db == -40 and s.directivity_db == 50
    # Every split's limits bracket the ideal even split.
    for s in components.splitters():
        assert s.min_il_db <= s.ideal_loss_db + 0.1 < s.max_il_db
    assert splitter(32, inputs=2).max_il_db == 18.9
    with pytest.raises(ComponentError, match="1x64"):
        splitter(64)


def test_combined_return_loss_adds_powers():
    assert components.combined_return_loss_db([40]) == pytest.approx(40)
    assert components.combined_return_loss_db([40, 40]) == pytest.approx(40 - 3.0103, abs=1e-3)
    with pytest.raises(ComponentError):
        components.combined_return_loss_db([])


def test_loss_allowances_have_distinct_names_and_one_source():
    from ictdesigntools.cabling import channels
    from ictdesigntools.optical import budget, interfaces

    assert components.loss_allowance("tia-568-3-max") == (0.75, 0.3)
    assert components.loss_allowance("planning") == (0.5, 0.1)
    assert (components.TIA_568_3_MAX_CONNECTION_DB, components.TIA_568_3_MAX_SPLICE_DB) == (
        0.75, 0.3)  # fmt: skip
    assert (components.PLANNING_CONNECTION_DB, components.PLANNING_SPLICE_DB) == (0.5, 0.1)
    # the old names stay, for one release, as aliases of the new ones
    assert (channels.CONNECTION_LOSS_DB, channels.SPLICE_LOSS_DB) == (0.75, 0.3)
    assert (interfaces.CONNECTION_LOSS_DB, interfaces.SPLICE_LOSS_DB) == (0.5, 0.1)
    assert (budget.CONNECTOR_LOSS, budget.SPLICE_LOSS) == (0.5, 0.1)
    with pytest.raises(ComponentError, match="not a loss allowance"):
        components.loss_allowance("typical")
