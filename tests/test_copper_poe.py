import math

import pytest

from ictdesigntools.copper.poe import (
    PoEError,
    Port,
    Switch,
    budget,
    class_for,
    conductor_resistance_ohm,
    port,
    power_class,
    pse_power_w,
    pse_type,
)


def test_types_and_classes():
    assert pse_type(1) is pse_type("Type 1") is pse_type("802.3af type1")
    assert [pse_type(n).min_v for n in (1, 2, 3, 4)] == [44, 50, 50, 52]
    assert [pse_type(n).max_class for n in (1, 2, 3, 4)] == [3, 4, 6, 8]
    assert [power_class(n).pse_w for n in range(9)] == [15.4, 4, 6.7, 14, 30, 45, 60, 75, 90]
    assert not power_class(4).four_pair and power_class(5).four_pair
    with pytest.raises(PoEError, match="not a PSE type"):
        pse_type("Type 5")
    with pytest.raises(PoEError, match="not a power class"):
        power_class(9)


def test_class_for_a_draw():
    assert class_for(3.0).number == 1
    assert class_for(13.0).number == 3
    assert class_for(13.1).number == 4
    assert class_for(71.3).number == 8
    with pytest.raises(PoEError, match="more than Class 8"):
        class_for(80)


def test_eq5_gives_the_class_table_back_over_the_worst_case_channel():
    # Two-pair classes over 12.5 ohm at 50 V; four-pair over 6.25 ohm at the type's voltage.
    for n in (1, 2, 3, 4):
        c = power_class(n)
        assert pse_power_w(c.pd_w, 50, 12.5) == pytest.approx(c.pse_w, abs=0.1), n
    for n, v in ((5, 50), (6, 50), (7, 52), (8, 52)):
        c = power_class(n)
        assert pse_power_w(c.pd_w, v, 6.25) == pytest.approx(c.pse_w, abs=0.1), n
    # Type 1: 12.95 W over 20 ohm from 44 V is the 15.4 W of 802.3af.
    assert pse_power_w(12.95, 44, 20) == pytest.approx(15.4, abs=0.01)
    assert pse_power_w(10, 50, 0) == 10
    with pytest.raises(PoEError, match="cannot reach"):
        pse_power_w(100, 44, 20)


def test_conductor_resistance():
    assert conductor_resistance_ohm(24, 304.8) == pytest.approx(25.67)
    assert conductor_resistance_ohm(24, 100, 60) == pytest.approx(
        25.67 / 3.048 * (1 + 0.00393 * 40)
    )
    with pytest.raises(PoEError, match="No resistance for 25 AWG"):
        conductor_resistance_ohm(25, 10)
    with pytest.raises(PoEError, match="negative"):
        conductor_resistance_ohm(24, -1)


def test_a_two_pair_port():
    r = port(Port("Phone", pd_class=2, length_m=90, cord_m=10), "Type 2")
    assert r.passes and r.pairs == 2
    assert r.channel_ohm == pytest.approx(25.67 / 3.048, abs=0.01)  # 100 m of 24 AWG
    assert r.pse_w == pytest.approx(pse_power_w(6.49, 50, r.channel_ohm), abs=0.01)
    i = r.pse_w / 50
    assert r.current_per_pair_set_a == pytest.approx(i, abs=0.001)
    assert r.cable_loss_w == pytest.approx(r.pse_w - 6.49, abs=0.01)
    assert r.pd_voltage_v == pytest.approx(50 - i * r.channel_ohm, abs=0.01)


def test_four_pair_halves_the_resistance():
    two = port(Port("AP", pd_class=4, four_pair=False), "Type 4")
    four = port(Port("AP", pd_class=4, four_pair=True), "Type 4")
    assert four.pairs == 4 and two.pairs == 2
    assert four.channel_ohm == pytest.approx(two.channel_ohm / 2, abs=0.01)
    assert four.cable_loss_w < two.cable_loss_w


def test_port_failures():
    r = port(Port("Cam", pd_class=5), "Type 2")
    assert r.failures == (
        "A Type 2 PSE assigns classes up to 4, not 5.",
        "Class 5 needs four-pair power; a Type 2 PSE powers two pairs.",
    )
    r = port(Port("AP", pd_class=6, four_pair=False), "Type 4")
    assert "Class 6 needs four-pair power." in r.failures
    r = port(Port("AP", pd_class=4, four_pair=True), "Type 2")
    assert "A Type 2 PSE powers two pairs, not four." in r.failures
    # thin, hot, long cable: more resistance than the type allows and more than the class gives
    r = port(Port("Lamp", pd_class=8, length_m=90, awg=26, cord_m=10, cord_awg=28,
                  temperature_c=60), "Type 4")  # fmt: skip
    assert not r.passes
    assert any("designed for 12.5 ohm" in f for f in r.failures)
    assert any("Class 8 reserves 90.00 W" in f for f in r.failures)
    # a draw no current can deliver
    r = port(Port("Heater", draw_w=70, length_m=90, awg=28, cord_m=10, cord_awg=28,
                  four_pair=False), "Type 4")  # fmt: skip
    assert not r.passes and math.isinf(r.pse_w)


def test_port_inputs():
    with pytest.raises(PoEError, match="power class or a draw"):
        Port("x")
    with pytest.raises(PoEError, match="more than 0 W"):
        Port("x", draw_w=0)
    with pytest.raises(PoEError, match="not a power class"):
        Port("x", pd_class=12)
    p = Port("x", draw_w=20)
    assert p.power_class.number == 4 and p.pd_w == 20
    assert Port("y", pd_class=3).pd_w == 13.0


def test_budget_by_class_and_by_draw():
    sw = Switch("SW1", budget_w=100, pse=4, base_w=50, psu_efficiency=0.8, power_factor=1)
    ports = [Port("A", pd_class=4, priority=2), Port("B", pd_class=4),
             Port("C", pd_class=4, priority=1), Port("D", pd_class=2)]  # fmt: skip
    b = budget(sw, ports)
    assert b.demand_w == 96.7
    assert b.passes and b.headroom_w == 3.3
    assert b.ac_input_w == pytest.approx((96.7 + 50) / 0.8, abs=0.01)
    assert b.ups_va == b.ac_input_w
    assert b.heat_btu_per_h == pytest.approx((b.ac_input_w - 96.7) * 3.412142, abs=0.1)
    d = budget(sw, ports, method="draw")
    assert d.demand_w < b.demand_w


def test_budget_denies_lowest_priority_last_port_first():
    sw = Switch("SW1", budget_w=65)
    ports = [Port("A", pd_class=4, priority=2), Port("B", pd_class=4),
             Port("C", pd_class=4, priority=1), Port("D", pd_class=2)]  # fmt: skip
    b = budget(sw, ports)
    assert b.denied == ("D", "B")
    assert not b.passes
    assert b.failures[-1].startswith("PoE demand is 96.7 W against a 65 W budget")
    # only the power within budget reaches the supply
    assert b.ac_input_w == pytest.approx(65 / 0.9, abs=0.01)


def test_budget_inputs():
    with pytest.raises(PoEError, match="not a method"):
        budget(Switch("s", 100), [Port("a", pd_class=1)], method="lldp")
    with pytest.raises(PoEError, match="its own name"):
        budget(Switch("s", 100), [Port("a", pd_class=1), Port("a", pd_class=1)])
    with pytest.raises(PoEError, match="negative"):
        Switch("s", -1)
    with pytest.raises(PoEError, match="between 0 and 1"):
        Switch("s", 100, psu_efficiency=1.2)
    with pytest.raises(PoEError, match="not a PSE type"):
        Switch("s", 100, pse="Type 9")
    b = budget(Switch("s", 100, pse=2), [Port("cam", pd_class=5)])
    assert b.failures == (
        "cam: A Type 2 PSE assigns classes up to 4, not 5.",
        "cam: Class 5 needs four-pair power; a Type 2 PSE powers two pairs.",
    )
