import math

import pytest

from ictdesigntools.optical.filters import (
    Filter,
    FilterError,
    cascade_loss_db,
    cascade_passband_ghz,
    check_passband,
    crosstalk_db,
    wwdm,
)


def test_one_filter_keeps_its_own_passband():
    f = Filter("wss", 6, passband_ghz=40, order=2)
    assert cascade_passband_ghz([f]) == pytest.approx(40)
    assert f.loss_at_db(20) == pytest.approx(10 * math.log10(2))
    assert f.loss_at_db(0) == 0


def test_cascade_narrows_by_n_to_the_minus_one_over_2_order():
    for order in (1, 2, 4):
        f = Filter("wss", 6, passband_ghz=50, order=order)
        assert cascade_passband_ghz([f] * 6) == pytest.approx(50 * 6 ** (-1 / (2 * order)))


def test_cascade_skips_filters_without_a_shape():
    shaped = Filter("wss", 6, passband_ghz=40)
    assert cascade_passband_ghz([Filter("mux", 4), shaped]) == pytest.approx(40)
    with pytest.raises(FilterError):
        cascade_passband_ghz([Filter("mux", 4)])


def test_loss_and_passband_check():
    chain = [
        Filter("mux", 5.0),
        *[Filter("wss", 6.0, passband_ghz=75, order=3)] * 6,
        Filter("demux", 5.5),
    ]
    assert cascade_loss_db(chain) == pytest.approx(46.5)
    narrowed = check_passband(chain, 64 * 1.1)  # 64 GBd with 10 % roll-off
    assert narrowed.passband_ghz == pytest.approx(75 * 6 ** (-1 / 6))
    assert not narrowed.passes and narrowed.margin_ghz < 0
    assert check_passband(chain[:3], 60).passes


def test_crosstalk():
    d = Filter("demux", 4, adjacent_isolation_db=25)
    assert crosstalk_db(d, 3) == pytest.approx(-25 + 10 * math.log10(2))
    assert crosstalk_db(d, 1) == -math.inf
    with pytest.raises(FilterError):
        crosstalk_db(Filter("demux", 4), 8)


def test_wwdm_limits():
    w = wwdm(4)
    assert w.insertion_loss_db == 3.0
    assert w.pdl_db == pytest.approx(0.3)
    assert w.reflectance_db == -40
    with pytest.raises(FilterError):
        wwdm(1)


def test_validation():
    with pytest.raises(FilterError):
        Filter("splitter", 3)
    with pytest.raises(FilterError):
        Filter("mux", -1)
    with pytest.raises(FilterError):
        Filter("wss", 5, passband_ghz=0)
    with pytest.raises(FilterError):
        Filter("wss", 5, order=0.5)
