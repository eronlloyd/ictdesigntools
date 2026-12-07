import math

import pytest

from ictdesigntools.copper import media
from ictdesigntools.copper.media import CableError, Coax, TwistedPair, cable, shielding

# Values published in maker data sheets' "standard" columns, which cite ANSI/TIA-568.2-D:
# (category, MHz, insertion loss dB/100 m, NEXT, PSNEXT, ACRF, PSACRF, return loss).
PUBLISHED = [
    ("cat6", 1, 2.0, 74.3, 72.3, 67.8, 64.8, 20.0),
    ("cat6", 10, 6.0, 59.3, 57.3, 47.8, 44.8, 25.0),
    ("cat6", 100, 19.8, 44.3, 42.3, 27.8, 24.8, 20.1),
    ("cat6", 250, 32.8, 38.3, 36.3, 19.8, 16.8, 17.3),
    ("cat6a", 500, 45.3, 33.8, 31.8, 13.8, 10.8, 15.2),
]


def test_names_are_read_any_common_way():
    assert cable("Cat 6A") is cable("cat6a") is cable("Category 6A") is cable("cat-6a")
    assert cable("Class EA") is cable("Augmented Category 6")
    assert cable("Class I") is cable("Cat 8") and cable("Class II").slug == "cat8-2"
    assert cable("LMR-400").impedance_ohm == 50
    assert cable("RG-59/U").slug == "rg59-bc"
    with pytest.raises(CableError, match="could be rg6-ccs, rg6-bc"):
        cable("RG-6")
    with pytest.raises(CableError, match="not a known"):
        cable("Cat 9")


def test_kinds():
    tp, coax = media.cables("twisted-pair"), media.cables("coax")
    assert len(tp) + len(coax) == len(media.cables())
    assert all(isinstance(c, TwistedPair) for c in tp)
    assert all(isinstance(c, Coax) for c in coax)
    assert [c.iso_class for c in tp] == ["D", "E", "EA", "F", "FA", "I", "II"]
    with pytest.raises(CableError, match="not a kind"):
        media.cables("fiber")


@pytest.mark.parametrize(("slug", "mhz", "il", "nxt", "psnext", "acrf", "psacrf", "rl"),
                         PUBLISHED)  # fmt: skip
def test_limits_match_published_tables(slug, mhz, il, nxt, psnext, acrf, psacrf, rl):
    c = cable(slug)
    assert c.insertion_loss_db(mhz) == pytest.approx(il, abs=0.06)
    assert c.next_db(mhz) == pytest.approx(nxt, abs=0.051)
    assert c.psnext_db(mhz) == pytest.approx(psnext, abs=0.051)
    assert c.acrf_db(mhz) == pytest.approx(acrf, abs=0.051)
    assert c.psacrf_db(mhz) == pytest.approx(psacrf, abs=0.051)
    assert c.return_loss_db(mhz) == pytest.approx(rl, abs=0.051)


def test_well_known_values():
    assert cable("Cat 5e").insertion_loss_db(100) == pytest.approx(22.0, abs=0.051)
    assert cable("Cat 6A").insertion_loss_db(250) == pytest.approx(31.1, abs=0.051)
    assert cable("Cat 6").delay_ns(100) == pytest.approx(537.6)
    assert cable("Cat 6").max_skew_ns(90) == 40.5


def test_return_loss_pieces_meet():
    for c in media.cables("twisted-pair"):
        for left, right in zip(c.return_loss, c.return_loss[1:], strict=False):
            assert left.to_mhz == right.from_mhz
            assert left.at(left.to_mhz) == pytest.approx(right.at(right.from_mhz), abs=0.01)


def test_frequency_and_unsourced_limits_are_refused():
    with pytest.raises(CableError, match="1 to 250 MHz"):
        cable("Cat 6").insertion_loss_db(300)
    with pytest.raises(CableError, match="1 to 250 MHz"):
        cable("Cat 6").next_db(0.5)
    with pytest.raises(CableError, match="no insertion loss limit"):
        cable("Cat 8").insertion_loss_db(1000)
    with pytest.raises(CableError, match="no NEXT limit"):
        cable("Cat 7A").next_db(100)
    with pytest.raises(CableError, match="no delay"):
        cable("Cat 7").delay_ns(10)
    with pytest.raises(CableError, match="negative"):
        cable("Cat 6").insertion_loss_db(100, length_m=-1)


def test_length_temperature_and_cords_scale_insertion_loss():
    c = cable("Cat 6A")
    full = c.insertion_loss_db(500)
    assert c.insertion_loss_db(500, length_m=50) == pytest.approx(full / 2, abs=0.01)
    assert media.temperature_factor(20) == 1
    assert media.temperature_factor(10) == 1
    assert media.temperature_factor(40) == pytest.approx(1.08)  # 20 x 0.4 %
    assert media.temperature_factor(60) == pytest.approx(1.20)  # + 20 x 0.6 %
    assert media.temperature_factor(60, screened=True) == pytest.approx(1.08)
    with pytest.raises(CableError, match="up to 60"):
        media.temperature_factor(70)
    assert c.insertion_loss_db(500, cord_awg=24) == pytest.approx(full * 1.2, abs=0.01)
    assert media.cord_factor(28) == 1.95
    with pytest.raises(CableError, match="No cord derating for 30 AWG"):
        media.cord_factor(30)


def test_dc_resistance_rises_with_temperature():
    c = cable("Cat 6")
    assert c.conductor_resistance_ohm(100) == 9.38
    assert c.loop_resistance_ohm(100) == 18.76
    assert c.loop_resistance_ohm(100, 60) == pytest.approx(18.76 * (1 + 0.00393 * 40), abs=0.001)
    with pytest.raises(CableError, match="no DC resistance"):
        cable("Cat 8").loop_resistance_ohm(30)


def test_coax_attenuation_is_interpolated_on_a_log_log_scale():
    rg6 = cable("rg6-ccs")
    assert rg6.attenuation_db_per_100ft(1000) == 6.55
    a0, a1 = 4.66, 4.90  # 500 and 550 MHz
    mid = math.exp((math.log(a0) + math.log(a1)) / 2)
    assert rg6.attenuation_db_per_100ft(math.sqrt(500 * 550)) == pytest.approx(mid, abs=0.001)
    assert rg6.attenuation_db_per_100m(1000) == pytest.approx(6.55 / 0.3048, abs=0.01)
    with pytest.raises(CableError, match="5 to 1000 MHz"):
        rg6.attenuation_db_per_100ft(2000)
    assert cable("rg6-bc").attenuation_db_per_100ft(3000) == 11.5  # solid copper goes higher
    assert cable("rg11-ccs").insertion_loss_db(750, 100) < rg6.insertion_loss_db(750, 100)


def test_coax_delay_and_loop_resistance():
    assert cable("rg6-bc").delay_ns(100) == pytest.approx(100 / (0.299792458 * 0.82), abs=0.01)
    assert cable("rg11-ccs").loop_resistance_ohm(304.8) == pytest.approx(19.5)
    assert cable("rg6-bc").od_mm == 6.96
    with pytest.raises(CableError, match="no published DC resistance"):
        cable("rg6-ccs").loop_resistance_ohm(100)


def test_shielding_codes():
    assert shielding("U/UTP") == shielding("utp")
    assert not shielding("U/UTP").screened
    assert shielding("F/UTP").overall == "foil"
    assert shielding("S/FTP") == media.Shielding("S/FTP", "braid", "foil")
    assert shielding("SF/UTP").overall == "braid and foil"
    with pytest.raises(CableError, match="not a shielding code"):
        shielding("STP")
