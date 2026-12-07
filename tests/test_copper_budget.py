import pytest

from ictdesigntools.copper.budget import (
    BudgetError,
    Gain,
    Loss,
    Run,
    Split,
    chain_loss,
    downstream,
    upstream,
)
from ictdesigntools.copper.components import splitter
from ictdesigntools.copper.media import cable

CHAIN = [Run("rg6-ccs", 30), Split(2), Run("rg6-ccs", 15), Split(4), Run("rg6-ccs", 20),
         Loss("wall plate and connectors", 1.0)]  # fmt: skip


def test_chain_loss_adds_each_part():
    lvl = chain_loss(CHAIN, 1000, 20)
    expected = (cable("rg6-ccs").insertion_loss_db(1000, 65) + splitter(2).insertion_loss_db(1000)
                + splitter(4).insertion_loss_db(1000) + 1.0)  # fmt: skip
    assert lvl.loss_db == pytest.approx(expected, abs=0.02)
    assert lvl.level_dbmv == pytest.approx(20 - lvl.loss_db, abs=0.01)
    assert [label for label, _ in lvl.steps][1] == "2-way splitter (CommScope Signal Vision SV-2G)"


def test_downstream_window_and_tilt():
    d = downstream(10, CHAIN)
    assert [v.mhz for v in d.levels] == [54, 1000]
    assert d.tilt_db > 10
    assert not d.passes
    assert downstream(12, CHAIN).passes
    assert not downstream(30, CHAIN).passes  # too hot at the bottom of the band
    tilted = downstream(10, CHAIN, source_tilt_db=d.tilt_db)
    assert tilted.tilt_db == pytest.approx(0, abs=0.01)
    assert len(downstream(10, CHAIN, mhz=(54, 300, 600, 1000)).levels) == 4


def test_an_amplifier_and_a_port_choice():
    amp = downstream(0, [Gain("drop amplifier", 15), *CHAIN])
    assert amp.levels[0].level_dbmv == pytest.approx(downstream(15, CHAIN).levels[0].level_dbmv)
    best = chain_loss([Split(3, port=1)], 600).loss_db
    worst = chain_loss([Split(3)], 600).loss_db
    assert (best, worst) == (3.9, 7.8)


def test_upstream_transmit():
    u = upstream(15, CHAIN)
    assert u.transmit_dbmv == pytest.approx(15 + chain_loss(CHAIN, 40).loss_db, abs=0.01)
    assert u.passes and u.headroom_db > 0
    hot = upstream(45, CHAIN)
    assert not hot.passes
    assert hot.failures[0].startswith("The modem must send")
    with pytest.raises(BudgetError, match="upstream is 5 to 42 MHz"):
        upstream(15, CHAIN, mhz=60)


def test_inputs():
    with pytest.raises(BudgetError, match="not coaxial"):
        Run("Cat 6", 10)
    with pytest.raises(BudgetError, match="negative"):
        Run("rg6-ccs", -1)
    with pytest.raises(BudgetError, match="not a splitter"):
        Split(5)
    with pytest.raises(BudgetError, match="use Gain"):
        Loss("x", -1)
    with pytest.raises(BudgetError, match="5 to 1000 MHz"):
        downstream(10, CHAIN, mhz=(54, 1200))
    with pytest.raises(BudgetError, match="no RF levels"):
        downstream(10, CHAIN, device="hd-sdi")
    with pytest.raises(BudgetError, match="not a known"):
        downstream(10, CHAIN, device="docsis-9")
    with pytest.raises(BudgetError, match="at least one"):
        downstream(10, CHAIN, mhz=())
