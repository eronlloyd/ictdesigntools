import pytest

from ictdesigntools.cabling.assemblies import End
from ictdesigntools.cabling.channels import Bulk, Channel, Equipment, Part
from ictdesigntools.optical import testing
from ictdesigntools.optical.testing import (
    AcceptanceError,
    acceptance,
    bidirectional_loss_db,
    inspect,
    loss_limit,
    otdr_events,
)
from tests.test_channels import spliced, structured


def spliced_link() -> Channel:
    return Channel((Equipment("ODF A", "lc"), Bulk("Pigtail", "smf-os2", 2, a=End("lc")),
                    Part("fusion-splice-40"), Bulk("Feeder", "smf-os2", 500),
                    Part("fusion-splice-40"), Bulk("Pigtail", "smf-os2", 2, b=End("lc")),
                    Equipment("ODF B", "lc")), name="A to B")  # fmt: skip


def test_reference_methods_add_end_connections():
    ch = spliced_link()
    one, two, three = (loss_limit(ch, 1310, m) for m in ("one-cord", "two-cord", "three-cord"))
    assert three.limit_db == pytest.approx(ch.total_loss(1310))
    assert two.limit_db - three.limit_db == pytest.approx(0.75)
    assert one.limit_db - three.limit_db == pytest.approx(1.5)
    graded = loss_limit(ch, 1310, "one-cord", grade="B")
    assert graded.limit_db - graded.channel_db == pytest.approx(0.5)
    assert "1310 nm" in one.line
    with pytest.raises(AcceptanceError):
        loss_limit(ch, 1310, "four-cord")


def test_otdr_events_sit_at_cumulative_lengths():
    events = otdr_events(spliced_link(), 1310)
    assert [(e.position_m, e.kind, e.loss_db) for e in events] == [
        (2, "splice", 0.3), (502, "splice", 0.3)]  # fmt: skip
    events = otdr_events(structured(), 850, rl_grade="2m")
    assert [e.kind for e in events] == ["connection", "connection"]
    assert events[0].loss_db == pytest.approx(1.5)  # a cassette: two mated pairs in one place
    assert all(e.reflectance_db == -20 for e in events)
    kinds = [e.kind for e in otdr_events(spliced(), 1310)]
    assert kinds == ["splice", "splice", "splitter"]


def test_bidirectional_average():
    assert bidirectional_loss_db(0.25, -0.05) == pytest.approx(0.1)


def test_inspection_bands_and_zones():
    assert inspect("sm-pc-35").passes
    ok = inspect("sm-pc-35", defects=[("A", 1.5)] * 10 + [("B", 20)], scratches=[("cladding", 9)])
    assert ok.passes
    bad = inspect("sm-pc-35", defects=[("A", 2.5), ("A", 3.0)], scratches=[("A", 5)])
    assert not bad.passes and len(bad.failures) == 2
    # PC at 26 dB allows two 3-4 µm core scratches, 35 dB only one.
    two = [("A", 3.5), ("A", 3.2)]
    assert (
        inspect("sm-pc-26", scratches=two).passes and not inspect("sm-pc-35", scratches=two).passes
    )
    assert not inspect("mm-pc-apc", defects=[("B", 26)]).passes
    with pytest.raises(AcceptanceError):
        inspect("sm-pc-35", defects=[("C", 1)])
    with pytest.raises(AcceptanceError):
        testing.criteria("sm-apc")
    assert len(testing.criteria()) == 3


def test_acceptance_gathers_everything():
    a = acceptance(spliced_link(), (1310, 1550), rl_grade="3")
    assert [lim.wavelength_nm for lim in a.limits] == [1310, 1550]
    assert a.inspection.slug == "sm-pc-35"
    lines = a.lines()
    assert lines[0] == "Acceptance: A to B" and any("OTDR: splice at 502 m" in ln for ln in lines)
    assert acceptance(structured(), (850, 1300)).inspection.slug == "mm-pc-apc"
    with pytest.raises(AcceptanceError):
        acceptance(spliced_link(), ())
