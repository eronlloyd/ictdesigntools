import pytest

from ictdesigntools.copper import testing as ct
from ictdesigntools.copper.testing import CertificationError, Reading, certify, wire_map
from ictdesigntools.copper.transmission import limits


def test_accuracy_levels_follow_category_then_iso_class():
    assert ct.accuracy_level("Cat 5e").level == "IIe"
    assert ct.accuracy_level("Cat 6").level == "III"
    assert ct.accuracy_level("Cat 6A").level == "IIIe"
    assert ct.accuracy_level("Cat 7").level == "IV"
    assert ct.accuracy_level("Cat 7A").level == "V"
    assert ct.accuracy_level("Cat 8").level == "2G"
    assert ct.accuracy_level("Cat 8.2").level == "V"
    assert [lv.max_mhz for lv in ct.accuracy_levels()] == sorted(
        lv.max_mhz for lv in ct.accuracy_levels()
    )


def test_a_tester_certifies_its_level_and_below():
    assert ct.can_certify("IIIe", "Cat 6A")
    assert ct.can_certify("Level IIIe", "Cat 5e")
    assert not ct.can_certify("III", "Cat 6A")
    with pytest.raises(CertificationError, match="not an accuracy level"):
        ct.can_certify("VI", "Cat 6")
    with pytest.raises(CertificationError, match="not twisted pair"):
        ct.accuracy_level("rg6-ccs")


@pytest.mark.parametrize(
    ("margin", "accuracy", "result"),
    [(2.0, 1.0, "PASS"), (0.5, 1.0, "PASS*"), (0.0, 1.0, "PASS*"), (-0.5, 1.0, "FAIL*"),
     (-1.5, 1.0, "FAIL"), (0.0, 0.0, "PASS"), (-0.01, 0.0, "FAIL")],
)  # fmt: skip
def test_marginal_bands(margin, accuracy, result):
    lim = limits("Cat 6")
    limit = lim.next_db(100)
    assert ct.grade(Reading("next", 100, limit + margin), lim, accuracy).result == result
    il = lim.insertion_loss_db(100)
    assert ct.grade(Reading("insertion_loss", 100, il - margin), lim, accuracy).result == result


def test_return_loss_is_information_only_under_3_db_of_insertion_loss():
    lim = limits("Cat 6A")
    low = ct.grade(Reading("return_loss", 1, 5.0, insertion_loss_db=2.9), lim)
    assert low.result == "INFO" and low.margin < 0
    assert ct.grade(Reading("return_loss", 1, 5.0, insertion_loss_db=3.0), lim).result == "FAIL"
    assert ct.grade(Reading("return_loss", 1, 5.0), lim).result == "FAIL"
    assert "information only" in low.line


def test_skew_uses_the_links_limit():
    g = ct.grade(Reading("skew", 0, 48), limits("Cat 6"), 0)
    assert (g.limit, g.margin, g.result) == (50, 2, "PASS")
    assert "MHz" not in g.line


def test_unknown_parameter_and_frequency():
    with pytest.raises(CertificationError, match="not a parameter"):
        Reading("crosstalk", 100, 30)
    with pytest.raises(CertificationError, match="specified from"):
        ct.grade(Reading("next", 600, 30), limits("Cat 6A"))


def test_wire_map_faults():
    assert wire_map(range(1, 9)).passes
    assert wire_map([1, 2, 3, 4, 5, 6, 7, None]).faults == ("Open: pin 8.",)
    assert wire_map([1, 2, 6, 4, 5, 3, 7, 8]).faults == ("Reversed pair: pins 3 and 6.",)
    # a T568A-to-T568B crossover: pairs 1-2 and 3-6 swap
    assert wire_map([3, 6, 1, 4, 5, 2, 7, 8]).faults == ("Crossed pairs: 1-2 and 3-6.",)
    assert wire_map([1, 2, 3, 3, 5, 6, 7, 8]).faults == ("Short: pins 3, 4.",)
    assert wire_map([1, 2, 3, (4, 5), 5, 6, 7, 8]).faults == ("Short: pins 4, 5.",)
    assert wire_map([1, 2, 3, 5, 4, 7, 6, 8]).faults == (
        "Reversed pair: pins 4 and 5.", "Miswire: pin 6 to 7, pin 7 to 6.")  # fmt: skip
    with pytest.raises(CertificationError, match="8 pins"):
        wire_map([1, 2, 3])
    with pytest.raises(CertificationError, match="not 1 to 8"):
        wire_map([1, 2, 3, 4, 5, 6, 7, 9])


def test_certify_rolls_up_results():
    ok = [Reading("insertion_loss", 250, 20.0)]
    assert certify("A", "Cat 6", ok).result == "PASS"
    marginal = [*ok, Reading("next", 250, limits("Cat 6").next_db(250) + 0.2)]
    assert certify("A", "Cat 6", marginal, accuracy_db=0.5).result == "PASS*"
    failing = [*ok, Reading("next", 250, limits("Cat 6").next_db(250) - 0.2)]
    report = certify("A", "Cat 6", failing, accuracy_db=0.5)
    assert report.result == "FAIL" and not report.passes
    assert certify("A", "Cat 6", ok, wiremap=[2, 1, 3, 4, 5, 6, 7, 8]).result == "FAIL"


def test_certify_length_and_tester_level():
    ok = [Reading("insertion_loss", 100, 10.0)]
    long = certify("B", "Cat 6", ok, link="permanent-link", length_m=92)
    assert long.result == "FAIL" and "at most 90 m" in long.notes[0]
    low = certify("B", "Cat 6A", ok, tester_level="III")
    assert low.result == "FAIL" and "needs Level IIIe" in low.notes[0]
    assert "Tester: Level III; Category 6A needs Level IIIe" in "\n".join(low.lines())


def test_certify_errors():
    with pytest.raises(CertificationError, match="not a link"):
        certify("C", "Cat 6", [], link="segment")
    with pytest.raises(CertificationError, match="no channel limits"):
        certify("C", "Cat 8", [])
    with pytest.raises(CertificationError, match="Unknown parameters"):
        certify("C", "Cat 6", [], accuracy_db={"xtalk": 1})
