import math

import pytest

from ictdesigntools.optical.osnr import (
    Amplifier,
    OsnrError,
    Stage,
    ase_reference_dbm,
    check,
    link_osnr,
    per_channel_dbm,
)


def test_the_58_db_rule():
    assert ase_reference_dbm(1550, 12.5) == pytest.approx(-57.95, abs=0.01)
    one = link_osnr(0.0, [Stage(20, Amplifier(5))])
    assert one.osnr_db == pytest.approx(0 - 20 - 5 + 57.95, abs=0.01)


def test_identical_spans_lose_10_log_n():
    one = link_osnr(1.0, [Stage(22, Amplifier(5.5))]).osnr_db
    eight = link_osnr(1.0, [Stage(22, Amplifier(5.5))] * 8).osnr_db
    assert one - eight == pytest.approx(10 * math.log10(8))


def test_power_follows_gain_and_transmitter_osnr_adds():
    r = link_osnr(0.0, [Stage(20, Amplifier(5, gain_db=17))] * 2)
    assert [s.output_dbm for s in r.stages] == [-3.0, -6.0]
    assert r.stages[1].osnr_db < r.stages[0].osnr_db
    with_tx = link_osnr(0.0, [Stage(20, Amplifier(5))], transmitter_osnr_db=40)
    assert with_tx.osnr_db < link_osnr(0.0, [Stage(20, Amplifier(5))]).osnr_db


def test_per_channel_power_and_output_limit():
    assert per_channel_dbm(20, 100) == pytest.approx(0.0)
    amp = Amplifier(5, max_output_dbm=20, name="Line amp")
    link_osnr(0.0, [Stage(20, amp)], channels=96)
    with pytest.raises(OsnrError, match="Line amp"):
        link_osnr(1.0, [Stage(20, amp)], channels=96)


def test_check_against_400zr():
    ok = check("400zr", 1.0, [Stage(22, Amplifier(5.5))] * 2, margin_db=1)
    assert ok.passes and ok.required_db == 27
    bad = check("400zr", 1.0, [Stage(22, Amplifier(5.5))] * 6)
    assert not bad.passes
    with pytest.raises(OsnrError, match="not an amplified"):
        check("p1l1-2d2", 0.0, [Stage(20, Amplifier(5))])


def test_errors():
    with pytest.raises(OsnrError):
        Amplifier(2)
    with pytest.raises(OsnrError):
        Stage(-1, Amplifier(5))
    with pytest.raises(OsnrError):
        link_osnr(0.0, [])
    with pytest.raises(OsnrError):
        per_channel_dbm(0, 0)
