import pytest

from ictdesigntools.copper.interfaces import (
    InterfaceError,
    assess,
    interface,
    interfaces,
    sdi_reach_m,
)
from ictdesigntools.copper.transmission import Span


def test_families_and_names():
    assert len(interfaces()) == sum(len(interfaces(f)) for f in ("base-t", "docsis", "sdi"))
    assert interface("10GBASE-T") is interface("10gbase-t")
    assert interface("DOCSIS 3.0 cable modem") is interface("docsis-3.0")
    assert interface("2.5GBASE-T").nyquist_mhz == 100
    with pytest.raises(InterfaceError, match="not a known"):
        interface("100GBASE-T")
    with pytest.raises(InterfaceError, match="not a family"):
        interfaces("hdmi")


def test_base_t_reach_by_category():
    full = [Span("Cat 6A", 90), Span("Cat 6A", 10, cord_awg=24)]
    for name in ("1000BASE-T", "2.5GBASE-T", "5GBASE-T", "10GBASE-T"):
        a = assess(name, full)
        assert a.passes, (name, a.failures)
        assert a.reach_m == 100
    cat6 = [Span("Cat 6", 90), Span("Cat 6", 10, cord_awg=24)]
    a = assess("10GBASE-T", cat6)
    assert a.reach_m == 55 and a.failures == ("length: 100 m against 55",)
    a = assess("5GBASE-T", [Span("Cat 5e", 90)])
    assert a.failures == ("5GBASE-T needs at least Category 6; the link is Category 5e.",)


def test_base_t_includes_the_channel_check():
    hot = [Span("Cat 6A", 90, temperature_c=50), Span("Cat 6A", 10, cord_awg=24)]
    a = assess("10GBASE-T", hot)
    assert not a.passes
    assert a.failures[0].startswith("Channel: Insertion loss")


def test_cat8_has_no_channel_limits_yet_but_is_still_assessed():
    a = assess("40GBASE-T", [Span("Cat 8", 24), Span("Cat 8", 6, cord_awg=24)])
    assert a.reach_m == 30
    assert a.problems[0].startswith("Channel limits not checked")


def test_sdi_reach():
    assert interface("12G-SDI").half_clock_mhz == 5940
    assert interface("sd-sdi").half_clock_mhz == 135
    # 40 dB at 5940 MHz, where the 1694A loses between its 4500 and 6000 MHz values
    assert 40 / 17.7 * 30.48 < sdi_reach_m("12g-sdi", "rg6-bc") < 40 / 14.5 * 30.48
    assert sdi_reach_m("sd-sdi", "rg6-bc") > sdi_reach_m("hd-sdi", "rg6-bc")
    assert sdi_reach_m("hd-sdi", "rg6-bc") > sdi_reach_m("hd-sdi", "rg59-bc")
    a = assess("3g-sdi", coax="rg6-bc", length_m=50)
    assert a.passes and a.results[0].what == "loss at 1485 MHz"
    with pytest.raises(InterfaceError, match="5 to 1000 MHz"):
        sdi_reach_m("12g-sdi", "rg6-ccs")
    with pytest.raises(InterfaceError, match="not coaxial"):
        sdi_reach_m("hd-sdi", "Cat 6")
    with pytest.raises(InterfaceError, match="not an SDI"):
        sdi_reach_m("10gbase-t", "rg6-bc")


def test_assess_inputs():
    with pytest.raises(InterfaceError, match="list of twisted-pair Spans"):
        assess("1000BASE-T")
    with pytest.raises(InterfaceError, match="length of coax"):
        assess("hd-sdi")
    with pytest.raises(InterfaceError, match=r"copper\.budget"):
        assess("docsis-3.0")
    d = interface("docsis-3.0")
    assert d.rx_dbmv == (-15, 15) and d.tx_max_dbmv == 51
