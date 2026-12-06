import pytest

from ictdesigntools.cabling.assemblies import End, assembly
from ictdesigntools.cabling.polarity import (
    METHODS,
    Adapter,
    Channel,
    Cord,
    Transition,
    Trunk,
    method,
)

M = End("mpo", "upc", "pinned")
F = End("mpo", "upc", "unpinned")


@pytest.mark.parametrize("name", list(METHODS))
@pytest.mark.parametrize("n", [8, 12, 16, 24])
def test_every_method_works_end_to_end(name, n):
    ch = method(name, n)
    assert ch.problems() == []
    lanes = ch.lanes()
    assert sorted(lanes) == list(range(n))  # nothing lost or doubled
    assert all(lanes[2 * j] % 2 == 1 for j in range(n // 2))  # transmit reaches receive


def test_port_mapping_by_method():
    assert method("A").pairs()[0] == (1, 1)
    assert method("B").pairs()[0] == (1, 6)  # Type-A modules on a Type-B channel flip ports
    assert method("C").pairs()[5] == (6, 6)
    for name in ("U1", "U2"):  # the universal methods keep port numbers
        assert all(a == b for a, b in method(name).pairs())


@pytest.mark.parametrize("name", ["A", "B", "C", "U1", "U2"])
def test_wrong_cord_breaks_polarity(name):
    ch = method(name)
    cords = ("A-to-A", "A-to-A") if name == "A" else ("A-to-B", "A-to-A")
    parts = (Cord(cords[0]),) + ch.parts[1:-1] + (Cord(cords[1]),)
    kinds = [p.kind for p in Channel(parts, 12, name).problems()]
    assert kinds == ["polarity"]


def test_universal_transitions_swapped_fail():
    u1 = method("U1")
    parts = list(u1.parts)
    parts[1] = Transition("U2", F)
    assert [p.kind for p in Channel(tuple(parts), 12).problems()] == ["polarity"]


def test_apc_needs_key_up_to_key_down():
    assert method("U1", polish="apc").problems() == []
    assert method("A", polish="apc").problems() == []
    kinds = [p.kind for p in method("U2", polish="apc").problems()]
    assert kinds == ["polish", "polish"]
    assert [p.kind for p in method("B", polish="apc").problems()] == ["polish", "polish"]


def test_apc_meets_upc():
    apc = End("mpo", "apc", "pinned")
    ch = Channel((Trunk("B", apc, apc), Adapter("KU-KD"), Trunk("A", F, F)), 12)
    assert [p.kind for p in ch.problems()] == ["polish"]


def test_gender():
    ch = Channel((Trunk("B", M, M), Adapter("KU-KU"), Trunk("B", M, M)), 12)
    p = ch.problems()
    assert [x.kind for x in p] == ["gender"] and p[0].parts == (0, 1, 2)
    ch = Channel((Trunk("B", F, F), Adapter("KU-KU"), Trunk("B", F, F)), 12)
    assert [x.kind for x in ch.problems()] == ["gender"]


def test_parallel_channels():
    ok = Channel((Trunk("B", F, F), Adapter("KU-KU"), Trunk("B", M, M), Adapter("KU-KU"),
                  Trunk("B", F, F)), 8)  # fmt: skip
    assert not ok.duplex and ok.problems() == []
    straight = Channel((Trunk("A", F, F), Adapter("KU-KD"), Trunk("A", M, M)), 8)
    p = straight.problems()
    assert [x.kind for x in p] == ["polarity"] and "1–4" in p[0].message


def test_descriptor():
    assert method("U1", polish="apc").descriptor() == "U1 / Type-B / KU-KD / M-M / APC"
    ch = Channel((Trunk("A", M, F), Adapter("KU-KD")), 12)
    assert ch.descriptor() == "Type-A / KU-KD / M-F / UPC"
    assert Channel((Cord(),), 2).descriptor() == ""


def test_trunk_from_assembly():
    asm = assembly("mpo8-lc-breakout-os2-5m")
    t = Trunk.of(asm)
    assert t.type == asm.polarity and t.a == asm.a


def test_bad_values():
    for make in (lambda: Trunk("D"), lambda: Adapter("KD-KD"), lambda: Transition("U3"),
                 lambda: Cord("B-to-B"), lambda: method("D"), lambda: Channel((), 3)):  # fmt: skip
        with pytest.raises(ValueError):
            make()
