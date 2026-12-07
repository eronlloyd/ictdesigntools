import pytest

from ictdesigntools.copper.components import (
    ComponentError,
    categories,
    category,
    mated_category,
    splitter,
    splitters,
)


def test_categories_follow_the_media_categories():
    assert [c.slug for c in categories()] == [
        "cat5e", "cat6", "cat6a", "cat7", "cat7a", "cat8", "cat8-2",
    ]  # fmt: skip
    assert category("Class E") is category("cat6")
    assert category("Cat 6").iec_unscreened == "IEC 60603-7-4"
    assert category("Cat 8").iec_unscreened == ""  # screened only
    assert all(c.max_mhz == c.category.max_mhz for c in categories())
    with pytest.raises(ComponentError, match="not twisted pair"):
        category("rg11-ccs")
    with pytest.raises(ComponentError, match="not a known"):
        category("Cat 9")


def test_connection_loss():
    assert category("Cat 5e").insertion_loss_db(100) == 0.4
    assert category("Cat 6").insertion_loss_db(250) == pytest.approx(0.316, abs=0.001)
    with pytest.raises(ComponentError, match="1 to 250 MHz"):
        category("Cat 6").insertion_loss_db(500)
    with pytest.raises(ComponentError, match="has no loss"):
        category("Cat 7").insertion_loss_db(100)


def test_mated_category_is_the_weakest():
    assert mated_category(["Cat 8", "Cat 6A"]).slug == "cat6a"
    assert mated_category(["cat5e"]).slug == "cat5e"
    with pytest.raises(ComponentError, match="No parts"):
        mated_category([])


def test_splitters():
    assert [s.ways for s in splitters()] == [2, 3, 3, 4, 6, 8]
    assert splitter(2) is splitter("2-way")
    assert splitter("3-way-balanced").insertion_loss_db(1000) == 6.1
    s = splitter(3)
    assert [s.insertion_loss_db(600, port=p) for p in (1, 2, 3)] == [3.9, 7.8, 7.8]
    assert s.insertion_loss_db(450) == 7.8  # a band edge takes the worse band
    assert splitter(8).insertion_loss_db(5) == 10.5
    assert splitter(2).return_loss_db(30) == 25
    assert splitter(2).isolation_db(30) == 40
    with pytest.raises(ComponentError, match="no return loss at 47"):
        splitter(2).return_loss_db(47)  # the diplex gap
    with pytest.raises(ComponentError, match="no insertion loss at 1200"):
        splitter(2).insertion_loss_db(1200)
    with pytest.raises(ComponentError, match="ports 1 to 2"):
        splitter(2).insertion_loss_db(100, port=3)
    with pytest.raises(ComponentError, match="not a splitter"):
        splitter(5)


def test_splitters_lose_more_with_more_ways():
    losses = [s.insertion_loss_db(800) for s in splitters() if s.slug != "3-way-balanced"]
    assert losses == sorted(losses)
