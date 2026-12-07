import pytest

from ictdesigntools.copper.pinouts import (
    PinoutError,
    crossover,
    pinout,
    pinout_drawing,
    schemes,
)
from ictdesigntools.draw import Text, to_svg


def test_schemes_put_every_pair_on_its_pins():
    assert schemes() == ("T568A", "T568B")
    for s in schemes():
        pins = pinout(s)
        assert sorted(p.wire for p in pins) == sorted({p.wire for p in pins})  # 8 wires
        for a, b in ((1, 2), (3, 6), (4, 5), (7, 8)):
            assert pins[a - 1].pair == pins[b - 1].pair
            assert pins[a - 1].striped != pins[b - 1].striped
    a, b = pinout("T568A"), pinout("t568b")
    assert (a[0].label, b[0].label) == ("White/green", "White/orange")
    assert [p.pair for p in a] == [3, 3, 2, 1, 1, 2, 4, 4]
    assert [p.pair for p in b] == [2, 2, 3, 1, 1, 3, 4, 4]


def test_signals_and_poe():
    pins = pinout("T568B", signal="100base-tx", poe="alternative-a")
    assert [p.signal for p in pins] == ["Rx+", "Rx−", "Tx+", "", "", "Tx−", "", ""]
    assert [p.dc for p in pins] == ["+", "+", "−", "", "", "−", "", ""]
    four = pinout("T568B", poe="4-pair")
    assert all(p.dc for p in four)
    assert [p.dc for p in pinout(poe="alternative-b")][3:] == ["+", "+", "", "−", "−"]


def test_crossover():
    assert crossover("T568B", "T568B") == tuple(range(1, 9))
    assert crossover("T568B", "T568A") == (3, 6, 1, 4, 5, 2, 7, 8)


def test_unknown_names():
    with pytest.raises(PinoutError, match="not a wiring scheme"):
        pinout("USOC")
    with pytest.raises(PinoutError, match="not a signal"):
        pinout(signal="token-ring")
    with pytest.raises(PinoutError, match="not a PoE alternative"):
        pinout(poe="mode-c")
    with pytest.raises(PinoutError, match="at least one"):
        pinout_drawing(())


def test_drawing():
    d = pinout_drawing(signal="1000base-t", poe="4-pair")
    texts = [t.text for t in d.items if isinstance(t, Text)]
    assert {"T568A", "T568B", "PoE, 4-pair (4PPoE)", "White/green, pair 3"} <= set(texts)
    assert "DC +" in texts
    one = pinout_drawing(("T568B",), signal="")
    assert "T568A" not in [t.text for t in one.items if isinstance(t, Text)]
    assert "<svg" in to_svg(one)
