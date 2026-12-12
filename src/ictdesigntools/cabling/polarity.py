"""Polarity of array (MPO, MMC) channels: methods A, B, C, U1 and U2, adapters and mating checks.

ANSI/TIA-568.3-E builds each duplex polarity method from four parts: an array trunk, the array
adapters it plugs into, the fiber transitions (MPO-to-LC modules or harnesses) and duplex patch
cords. ``METHODS`` lists them:

======  ===========  ================  ==========  ===================
Method  Trunk        Adapters          Transition  Duplex patch cords
======  ===========  ================  ==========  ===================
A       Type-A       Type-A, KU-KD     Type-A      one A-to-B, one A-to-A
B       Type-B       Type-B, KU-KU     Type-A      A-to-B
C       Type-C       Type-A, KU-KD     Type-A      A-to-B
U1      Type-B       Type-A, KU-KD     Type-U1     A-to-B
U2      Type-B       Type-B, KU-KU     Type-U2     A-to-B
======  ===========  ================  ==========  ===================

A ``Channel`` is the parts in order from one piece of equipment to the other. Each part moves a
lane (a fiber position, counted from 0) to another: a Type-A trunk keeps position k, Type-B
turns it to n-1-k and Type-C swaps each pair; a key-up to key-down adapter keeps the positions
facing and a key-up to key-up one turns them over; an A-to-B cord crosses its pair. ``trace``
follows every lane through, and ``problems`` says where the channel fails:

* ``polarity``: a transmit lane that does not land on a receive lane;
* ``gender``: two pinned plugs, or two unpinned ones, meeting in an adapter;
* ``polish``: angled (APC) and flat (UPC) plugs meeting, or APC plugs in a key-up to key-up
  adapter, where their angles do not meet face to face.

The Type-U1 and Type-U2 transitions map each duplex pair to positions at opposite ends of the
array, U2 the mirror of U1 for its key-up to key-up adapter (pair 1: U1 to positions 1 and 12,
U2 to 12 and 1). The standard's tables are not public: the mappings here are those that make the
universal methods work with a Type-B trunk and A-to-B cords on every port, and the tests check
each method end to end.

>>> ch = method("U1", polish="apc")
>>> ch.problems(), ch.pairs()[:3]
([], [(1, 1), (2, 2), (3, 3)])
>>> ch.descriptor()
'U1 / Type-B / KU-KD / M-M / APC'
>>> [p.kind for p in method("U2", polish="apc").problems()]
['polish', 'polish']
"""

from dataclasses import dataclass, field
from typing import Literal

from .assemblies import Assembly, End, Polish

ARRAY_TYPES = ("A", "B", "C")
KEYINGS = {"KU-KD": "Type-A", "KU-KU": "Type-B"}
TRANSITIONS = ("A", "U1", "U2")
CORDS = ("A-to-B", "A-to-A")
PINNED = End("mpo", "upc", "pinned")
UNPINNED = End("mpo", "upc", "unpinned")


@dataclass(frozen=True, slots=True)
class Method:
    trunk: str
    keying: str
    transition: str
    cords: tuple[str, str]  # near end, far end


METHODS = {
    "A": Method("A", "KU-KD", "A", ("A-to-B", "A-to-A")),
    "B": Method("B", "KU-KU", "A", ("A-to-B", "A-to-B")),
    "C": Method("C", "KU-KD", "A", ("A-to-B", "A-to-B")),
    "U1": Method("B", "KU-KD", "U1", ("A-to-B", "A-to-B")),
    "U2": Method("B", "KU-KU", "U2", ("A-to-B", "A-to-B")),
}


@dataclass(frozen=True, slots=True)
class Trunk:
    """An array trunk or array patch cord of polarity ``type``, with its plug at each end."""

    type: str = "B"
    a: End = PINNED
    b: End = PINNED

    def __post_init__(self):
        if self.type not in ARRAY_TYPES:
            raise ValueError(f"An array cable is Type-A, B or C, not “{self.type}”.")

    @classmethod
    def of(cls, asm: Assembly) -> Trunk:
        """The trunk an assembly is: its polarity and its two ends."""
        return cls(asm.polarity, asm.a, asm.b)

    def lanes(self, n: int) -> list[int]:
        return [{"A": k, "B": n - 1 - k, "C": k ^ 1}[self.type] for k in range(n)]

    def faces(self) -> tuple[End | None, End | None]:
        return self.a, self.b


@dataclass(frozen=True, slots=True)
class Adapter:
    """An array adapter: key-up to key-down (Type-A) keeps the positions facing; key-up to
    key-up (Type-B) turns them over."""

    keying: str = "KU-KD"

    def __post_init__(self):
        if self.keying not in KEYINGS:
            raise ValueError(f"An array adapter is KU-KD or KU-KU, not “{self.keying}”.")

    def lanes(self, n: int) -> list[int]:
        return list(range(n)) if self.keying == "KU-KD" else [n - 1 - k for k in range(n)]

    def faces(self) -> tuple[End | None, End | None]:
        return None, None


@dataclass(frozen=True, slots=True)
class Transition:
    """A fiber transition (MPO-to-LC module or harness) of ``type`` A, U1 or U2: duplex ports on
    one side, the array plug on the other. ``far`` turns it round for the far end of a
    channel, array side first."""

    type: str = "A"
    plug: End = UNPINNED
    far: bool = False

    def __post_init__(self):
        if self.type not in TRANSITIONS:
            raise ValueError(f"A fiber transition is Type-A, U1 or U2, not “{self.type}”.")

    def lanes(self, n: int) -> list[int]:
        """Duplex lane to array position (to duplex lane when ``far``)."""
        out = list(range(n))
        if self.type != "A":
            for j in range(n // 2):
                lo, hi = j, n - 1 - j
                out[2 * j], out[2 * j + 1] = (lo, hi) if self.type == "U1" else (hi, lo)
        if self.far:
            inverse = [0] * n
            for k, v in enumerate(out):
                inverse[v] = k
            return inverse
        return out

    def faces(self) -> tuple[End | None, End | None]:
        return (self.plug, None) if self.far else (None, self.plug)


@dataclass(frozen=True, slots=True)
class Cord:
    """A duplex patch cord: A-to-B crosses its pair, A-to-A keeps it."""

    type: str = "A-to-B"

    def __post_init__(self):
        if self.type not in CORDS:
            raise ValueError(f"A duplex patch cord is A-to-B or A-to-A, not “{self.type}”.")

    def lanes(self, n: int) -> list[int]:
        return [k ^ 1 for k in range(n)] if self.type == "A-to-B" else list(range(n))

    def faces(self) -> tuple[End | None, End | None]:
        return None, None


Part = Trunk | Adapter | Transition | Cord


@dataclass(frozen=True, slots=True)
class Problem:
    kind: Literal["polarity", "gender", "polish"]
    message: str
    parts: tuple[int, ...] = ()  # indexes into the channel's parts


@dataclass(frozen=True, slots=True)
class Channel:
    """Parts in order from one piece of equipment to the other, carrying ``n`` lanes. With a
    transition the channel is duplex: transmit on each pair's A lane (even) must reach a B lane
    (odd). Without one it is parallel: transmit on the first half of the array (positions 1–4 of
    an MPO-8 used as 1–4 and 9–12, counted here 0–3) must reach the second half."""

    parts: tuple[Part, ...]
    n: int = 12
    method: str = ""
    duplex: bool = field(init=False)

    def __post_init__(self):
        if self.n < 2 or self.n % 2:
            raise ValueError("A channel carries an even number of lanes, two or more.")
        object.__setattr__(self, "duplex", any(isinstance(p, Transition) for p in self.parts))

    def trace(self, lane: int) -> int:
        for part in self.parts:
            lane = part.lanes(self.n)[lane]
        return lane

    def lanes(self) -> list[int]:
        return [self.trace(k) for k in range(self.n)]

    def pairs(self) -> list[tuple[int, int]]:
        """Duplex ports, counted from 1: where each near port's transmit lane arrives."""
        return [(j + 1, self.trace(2 * j) // 2 + 1) for j in range(self.n // 2)]

    def problems(self) -> list[Problem]:
        out = []
        for i, part in enumerate(self.parts):
            if not isinstance(part, Adapter):
                continue
            left = self.parts[i - 1].faces()[1] if i else None
            right = self.parts[i + 1].faces()[0] if i + 1 < len(self.parts) else None
            if left is None or right is None:
                continue
            where = (i - 1, i, i + 1)
            if left.pins and right.pins and left.pins == right.pins:
                msg = f"Adapter {i + 1}: two {left.pins} plugs meet; pin one of them only."
                out.append(Problem("gender", msg, where))
            polishes = {left.polish, right.polish}
            if "apc" in polishes and polishes & {"upc", "pc"}:
                out.append(Problem("polish", f"Adapter {i + 1}: an APC plug meets a flat one.",
                                   where))  # fmt: skip
            elif "apc" in (left.polish, right.polish) and part.keying == "KU-KU":
                out.append(Problem("polish", f"Adapter {i + 1}: APC plugs in a key-up to key-up "
                                   "adapter do not meet face to face; use key-up to key-down.",
                                   where))  # fmt: skip
        lanes = self.lanes()
        if self.duplex:
            bad = [j + 1 for j in range(self.n // 2) if lanes[2 * j] % 2 == 0]
            if bad:
                out.append(Problem("polarity", f"Transmit meets transmit on port"
                                   f"{'s' if len(bad) > 1 else ''} {_runs(bad)}."))  # fmt: skip
        else:
            half = self.n // 2
            bad = [k + 1 for k in range(half) if lanes[k] < half]
            if bad:
                lanes_s = "lanes" if len(bad) > 1 else "lane"
                msg = f"Transmit {lanes_s} {_runs(bad)} land on transmit."
                out.append(Problem("polarity", msg))
        return out

    def descriptor(self) -> str:
        """A compact line for badges and schedules: method, trunk, adapter keying, the trunk's
        plug genders (M pinned, F unpinned) and polish, such as ``U1 / Type-B / KU-KD / M-M /
        APC``. Parts the channel lacks are left out."""
        trunk = next((p for p in self.parts if isinstance(p, Trunk)), None)
        adapter = next((p for p in self.parts if isinstance(p, Adapter)), None)
        out = [self.method] if self.method else []
        if trunk:
            out.append(f"Type-{trunk.type}")
        if adapter:
            out.append(adapter.keying)
        if trunk:
            g = {"pinned": "M", "unpinned": "F"}
            if trunk.a.pins and trunk.b.pins:
                out.append(f"{g[trunk.a.pins]}-{g[trunk.b.pins]}")
            polishes = {e.polish for e in (trunk.a, trunk.b) if e.polish}
            if len(polishes) == 1:
                out.append(polishes.pop().upper())
        return " / ".join(out)


def method(name: str, n: int = 12, polish: Polish = "upc") -> Channel:
    """A duplex channel built by a TIA-568.3-E method, with a pinned trunk and unpinned
    transitions (as recommended for array cabling) of one ``polish``."""
    if name not in METHODS:
        raise ValueError(f"Polarity methods are {', '.join(METHODS)}, not “{name}”.")
    m = METHODS[name]
    trunk_end = End("mpo", polish, "pinned")
    plug = End("mpo", polish, "unpinned")
    parts = (
        Cord(m.cords[0]),
        Transition(m.transition, plug),
        Adapter(m.keying),
        Trunk(m.trunk, trunk_end, trunk_end),
        Adapter(m.keying),
        Transition(m.transition, plug, far=True),
        Cord(m.cords[1]),
    )
    return Channel(parts, n, name)


def _runs(ns: list[int]) -> str:
    """1, 2, 3, 5 → '1–3, 5'."""
    out, start = [], None
    for i, k in enumerate(ns):
        if start is None:
            start = k
        if i + 1 == len(ns) or ns[i + 1] != k + 1:
            out.append(f"{start}" if start == k else f"{start}–{k}")
            start = None
    return ", ".join(out)


__all__ = [
    "ARRAY_TYPES", "CORDS", "KEYINGS", "METHODS", "TRANSITIONS", "Adapter", "Channel", "Cord",
    "Method", "Problem", "Transition", "Trunk", "method",
]  # fmt: skip
