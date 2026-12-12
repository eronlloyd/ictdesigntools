"""Cable channels: equipment port to equipment port through cable assemblies and the parts that
join them (adapters, cassettes, splitters, splices), checked, budgeted and drawn.

A ``Channel`` is its items in order. ``Equipment`` is a port at an end (a transceiver, a
switch port). An ``Assembly`` (``cabling.assemblies``) is a patch cord, trunk or breakout.
``Bulk`` is a length of cable with bare fiber at either end, or a factory plug (a pigtail),
for splicing. ``Part`` places a join from ``parts.joins`` (``count`` of them side by side), in
a patch panel when ``panel`` names one (a TIA-606 identifier from ``identifiers``).

``problems()`` finds plugs that do not fit the next part, plugs meeting plugs or sockets
meeting sockets, connector counts that differ, angled (APC) plugs meeting flat ones in an
adapter, and splices not between bare fiber. ``loss()`` budgets the channel with the
ANSI/TIA-568.3 maxima: fiber attenuation by length, 0.75 dB a mated pair inside the channel,
0.3 dB a splice, and each splitter's own loss.

``channel_drawing()`` draws it from the side: parts and plugs at 1:1, cable lengths to
``scale`` (mm of drawing per meter), and any run longer than ``coil_over_m`` drawn that long
with the rest wound into a coil marked with the true length. Each part can carry its own
dimension line (``dims``), and the channel's total is dimensioned under them.

>>> from .assemblies import assembly
>>> ch = Channel((
...     Equipment("Switch", "lc", ports=2),
...     assembly("lc-lc-duplex-om4-2m"),
...     Part("lc-adapter", panel="AD02-35"),
...     assembly("lc-lc-duplex-om4-2m"),
...     Equipment("Server", "lc", ports=2),
... ))
>>> ch.problems(), ch.length_m
([], 4.022)
>>> [(r.what, round(r.db, 3)) for r in ch.loss(850)]
[('Fiber, 4 m', 0.014), ('Mated pairs, 1 × 0.75 dB', 0.75)]

The fiber takes the ANSI/TIA-568.3 maximum for its cable family; ``fiber`` budgets it with a
fiber category's own limit from ``optical.media`` instead:

>>> [(r.what, round(r.db, 3)) for r in ch.loss(850, fiber="OM4")]
[('Fiber, OM4, 4 m', 0.012), ('Mated pairs, 1 × 0.75 dB', 0.75)]

``reflections()`` lists what reflects along the channel, each at its least return loss, and
``return_loss_db()`` the channel's return loss from all of them together:

>>> [(r.what, r.return_loss_db) for r in ch.reflections()]
[('LC adapter, mated pair (multimode)', 20)]
>>> ch.return_loss_db()
20.0

Twisted pair takes the same items: cords are assemblies, horizontal cable is ``Bulk`` with
bare wire at its ends, punched down on a jack (a ``Part`` of kind ``jack``) in a panel or an
outlet. ``problems()`` then also checks the channel's categories (a jack or cord below the
cable, or a cable below the others: a channel performs at its weakest part), its lengths and
its connections, and ``copper_check()`` checks it against its category's channel or
permanent link limits through ``copper.transmission``. ``loss(mhz=...)`` gives its insertion
loss at a frequency, cable, cords and connections:

>>> cord = assembly("cat6a-8p8c-3m")
>>> cu = Channel((Equipment("Switch", "8p8c"), cord, Part("cat6a-jack", panel="AD02-01"),
...               Bulk("Horizontal", "cat6a", 85), Part("cat6-jack", label="Outlet"),
...               cord, Equipment("PC", "8p8c")))
>>> [p.message for p in cu.problems()]
['Item 5 is Category 6, below the Category 6A cable: a channel performs at its weakest part.']
>>> for r in cu.loss(mhz=250):
...     print(f"{r.what}: {r.db:.2f} dB")
Cords, Category 6A, 6 m: 2.24 dB
Cable, Category 6A, 85 m: 26.41 dB
Connections, 2 × 0.32 dB: 0.63 dB
>>> check = cu.copper_check()
>>> check.passes, check.connections
(True, 2)
"""

from dataclasses import dataclass, replace
from typing import Literal

from ..copper import media as copper_media
from ..copper import transmission as tx
from ..draw import (
    INK,
    MUTED,
    STANDARD_LAYERS,
    Dim,
    Drawing,
    Line,
    Polyline,
    Rect,
    Style,
    Text,
    Transform,
    Use,
    translate,
)
from ..draw.route import s_curve
from ..optical import components, media
from ..parts.joins import JOIN_STYLES, Join, join, join_side
from ..parts.plugs import PART_STYLES, plug, plug_side, plugs, tone_for
from . import polarity as pol
from .assemblies import Assembly, End
from .splices import _jackets

# Deprecated aliases of optical.components.TIA_568_3_MAX_CONNECTION_DB and
# TIA_568_3_MAX_SPLICE_DB, kept for one release.
CONNECTION_LOSS_DB = components.TIA_568_3_MAX_CONNECTION_DB
SPLICE_LOSS_DB = components.TIA_568_3_MAX_SPLICE_DB
# ANSI/TIA-568.3 maximum cable attenuation, dB/km, by (family, nm): from data/fibers.toml
# through optical.media, kept here by name for code that read it.
ATTENUATION_DB_PER_KM = {
    (f, nm): media.cabling_attenuation_db_per_km(f, nm)
    for f, nm in [("mmf", 850), ("mmf", 1300), ("smf", 1310), ("smf", 1550),
                  ("smf-osp", 1310), ("smf-osp", 1550)]
}  # fmt: skip
COPPER_CONNECTORS = ("8p8c",)  # the twisted-pair connectors a channel's checks count
CORD_AWG = 24  # a copper assembly's conductors, as TIA's channel model takes them
EQUIPMENT_MM = 36.0  # drawn width of an equipment port block
EQUIPMENT_DEPTH_MM = 8.0  # how far a plug's face sits inside an equipment port
COIL_R_MM = 12.0


@dataclass(frozen=True, slots=True)
class Equipment:
    """A port at a channel's end: ``ports`` of ``connector`` (a connectors.toml slug)."""

    name: str
    connector: str
    ports: int = 1
    polish: str = ""


@dataclass(frozen=True, slots=True)
class Bulk:
    """A length of cable of a NetBox cable ``type`` with bare fiber at an end for splicing, or
    a factory plug there (``a``, ``b``) for a pigtail."""

    name: str
    type: str
    length_m: float
    a: End | None = None
    b: End | None = None
    outside_plant: bool = False

    def __post_init__(self):
        if self.length_m <= 0:
            raise ValueError(f"{self.name}: a cable has a positive length.")


@dataclass(frozen=True, slots=True)
class Part:
    """A join from ``parts.joins`` by slug, ``count`` side by side (0: as many as the plugs
    that enter it), with a ``label`` and the ``panel`` it is mounted in. ``flip`` turns it
    round (a cassette's LC side first); by default it is turned to suit the plugs on its left."""

    slug: str
    count: int = 0
    label: str = ""
    panel: str = ""
    flip: bool | None = None  # B side first; None: turned to suit what enters it from the left

    @property
    def join(self) -> Join:
        return join(self.slug)


Item = Equipment | Assembly | Bulk | Part


@dataclass(frozen=True, slots=True)
class Problem:
    kind: Literal["mating", "connector", "count", "polish", "splice", "media", "copper", "polarity",
                  "gender"]  # fmt: skip
    message: str
    items: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class LossRow:
    what: str
    db: float
    items: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Reflection:
    """A reflection along a channel: what reflects, its least return loss in dB, and the
    item it is in."""

    what: str
    return_loss_db: float
    item: int


@dataclass(frozen=True, slots=True)
class _Side:
    role: Literal["plug", "socket", "bare"]  # bare: fiber or wire, as connector says
    connector: str
    count: int
    polish: str = ""


# A channel drawing's layers, bottom to top. Cables and plugs run under the parts they enter, so
# here cabling sits below equipment, unlike the standard order.
CABLE_LABELS, PART_LABELS = "cabling/labels", "equipment/labels"
CHANNEL_LAYERS = {n: STANDARD_LAYERS[n] for n in ("cabling", "equipment", "labels", "dimensions",
                                                  "notes")}  # fmt: skip


def _twisted_pair(cable_type: str) -> copper_media.TwistedPair | None:
    """The twisted-pair category a NetBox cable type names, or None for any other cable."""
    try:
        found = copper_media.cable(cable_type)
    except copper_media.CableError:
        return None
    return found if isinstance(found, copper_media.TwistedPair) else None


def _copper_part(it) -> bool:
    return isinstance(it, Part) and bool({it.join.a, it.join.b} & set(COPPER_CONNECTORS))


def _length_m(item: Item) -> float:
    if isinstance(item, Assembly):
        return item.length_m
    if isinstance(item, Bulk):
        return item.length_m
    return 0.0


@dataclass(frozen=True, slots=True)
class Channel:
    items: tuple[Item, ...]
    name: str = ""

    def __post_init__(self):
        if not self.items:
            raise ValueError("A channel has at least one item.")

    def count(self, i: int) -> int:
        """How many of a part sit side by side (its own count, or the plugs entering it)."""
        p = self.items[i]
        if not isinstance(p, Part):
            return 1
        if p.count:
            return p.count
        if i and p.join.a_ports == 1 and p.join.kind in ("adapter", "fusion-splice",
                                                         "mechanical-splice"):  # fmt: skip
            return self._side(i - 1, "b").count
        return 1

    def _side(self, i: int, side: str) -> _Side:
        it = self.items[i]
        if isinstance(it, Equipment):
            return _Side("socket", it.connector, it.ports, it.polish)
        if isinstance(it, Assembly):
            end = it.a if side == "a" else it.b
            n = it.profile.a_connectors if side == "a" else it.profile.b_connectors
            return _Side("plug", end.connector, n, end.polish)
        if isinstance(it, Bulk):
            end = it.a if side == "a" else it.b
            if end is None:
                bare = "wire" if _twisted_pair(it.type) else "fiber"
                return _Side("bare", bare, 1)
            return _Side("plug", end.connector, 1, end.polish)
        j, k = it.join, self.count(i)
        if self.flipped(i):
            side = "b" if side == "a" else "a"
        ports = (j.a_ports if side == "a" else j.b_ports) * k
        if j.splice:
            return _Side("bare", "fiber", ports)
        connector = j.a if side == "a" else j.b
        if connector == "wire":  # the punch-down at a jack's back
            return _Side("bare", "wire", ports)
        return _Side("socket", connector, ports)

    def flipped(self, i: int) -> bool:
        """Whether part ``i`` is turned round, its B side facing left."""
        p = self.items[i]
        if not isinstance(p, Part):
            return False
        if p.flip is not None:
            return p.flip
        j = p.join
        if not i or j.a == j.b or isinstance(self.items[i - 1], Part):
            return False
        return self._side(i - 1, "b").connector == j.b

    def problems(self) -> list[Problem]:
        out = []
        for i in range(len(self.items) - 1):
            left, right = self._side(i, "b"), self._side(i + 1, "a")
            where = (i, i + 1)
            pair = f"items {i + 1} and {i + 2}"
            if left.role == right.role == "plug":
                out.append(Problem("mating", f"Two plugs meet at {pair}: put an adapter "
                                   "between them.", where))  # fmt: skip
                continue
            if left.role == right.role == "socket":
                out.append(Problem("mating", f"Two sockets meet at {pair}: join them with a "
                                   "cord.", where))  # fmt: skip
                continue
            if "bare" in (left.role, right.role):
                bare = left if left.role == "bare" else right
                if left.role != right.role and bare.connector == "wire":
                    out.append(Problem("splice", f"Bare cable meets a connector at {pair}: "
                                       "punch it down on a jack.", where))  # fmt: skip
                elif left.role != right.role:
                    out.append(Problem("splice", f"Bare fiber meets a connector at {pair}: "
                                       "splice fiber to fiber.", where))  # fmt: skip
                elif left.connector != right.connector:
                    out.append(Problem("splice", f"Fiber meets copper wire at {pair}.",
                                       where))  # fmt: skip
                continue
            if left.connector != right.connector:
                out.append(Problem("connector", f"A {left.connector} meets a "
                                   f"{right.connector} at {pair}.", where))  # fmt: skip
            plugs_, sockets = (left, right) if left.role == "plug" else (right, left)
            if plugs_.count > sockets.count:
                out.append(Problem("count", f"{plugs_.count} plugs meet {sockets.count} "
                                   f"port(s) at {pair}.", where))  # fmt: skip
        # Across an adapter, the plugs either side must be polished alike.
        for i, it in enumerate(self.items):
            if not (isinstance(it, Part) and it.join.kind == "adapter"):
                continue
            if 0 < i < len(self.items) - 1:
                a, b = self._side(i - 1, "b").polish, self._side(i + 1, "a").polish
                if a and b and (a == "apc") != (b == "apc"):
                    flat = b if a == "apc" else a
                    msg = f"Item {i + 1}: an APC plug meets a {flat.upper()} one."
                    out.append(Problem("polish", msg, (i - 1, i, i + 1)))
        out += self._copper_problems()
        if not out and (chain := self.polarity()):
            out += [Problem(p.kind, f"Polarity: {p.message}") for p in chain.problems()]
        return out

    def _copper_problems(self) -> list[Problem]:
        spans = self.copper_spans()
        if not spans:
            return []
        out = []
        cables = [i for i, it in enumerate(self.items) if isinstance(it, (Assembly, Bulk))]
        others = [i for i in cables if not _twisted_pair(self.items[i].type)]
        if others:
            which = ", ".join(str(i + 1) for i in others)
            msg = f"Twisted pair and other cable in one channel: items {which}."
            out.append(Problem("media", msg, tuple(others)))
        try:
            chk = self.copper_check()
        except tx.TransmissionError as e:
            return [*out, Problem("copper", str(e))]
        out += [Problem("copper", m) for m in chk.problems]
        low = chk.category
        for i, it in enumerate(self.items):
            cat = _twisted_pair(it.join.category) if isinstance(it, Part) else None
            if cat and tx.weakest([cat, low]) is cat and cat is not low:
                out.append(Problem("copper", f"Item {i + 1} is {cat.name}, below the "
                                   f"{low.name} cable: a channel performs at its weakest "
                                   "part.", (i,)))  # fmt: skip
        return out

    def copper_spans(self) -> tuple[tx.Span, ...]:
        """The twisted-pair cable as ``copper.transmission`` spans: assemblies as stranded
        cords of ``CORD_AWG``, bulk cable as solid horizontal cable."""
        out = []
        for it in self.items:
            if isinstance(it, (Assembly, Bulk)) and _twisted_pair(it.type):
                awg = CORD_AWG if isinstance(it, Assembly) else None
                out.append(tx.Span(it.type, _length_m(it), cord_awg=awg))
        return tuple(out)

    @property
    def copper_connections(self) -> int:
        """The mated twisted-pair connections inside the channel: its jacks and couplers, not
        the equipment's own ports."""
        return sum(it.join.connections for it in self.items if _copper_part(it))

    def copper_check(self, link: str = "", target: str = "") -> tx.Check:
        """The twisted-pair channel against its category's limits (``copper.transmission``):
        a ``channel`` when it has cords, else a ``permanent-link``, or ``link``. ``target`` is
        the category it must meet; by default its weakest cable's."""
        spans = self.copper_spans()
        if not spans:
            raise tx.TransmissionError("The channel has no twisted-pair cable.")
        link = link or ("channel" if any(s.is_cord for s in spans) else "permanent-link")
        return tx.check(spans, link, self.copper_connections, target)

    def polarity(self) -> pol.Channel | None:
        """The channel as ``cabling.polarity`` parts, to trace lanes and check transmit meets
        receive, pins and polish end to end: array cables become trunks, two-cord duplex
        assemblies A-to-B (type B) or A-to-A cords, cassettes fiber transitions behind their
        rear adapters, and array adapters adapters. None when the channel carries no array
        (MPO or MMC) cable, or has parts this cannot follow (a breakout, a splitter, splices).
        """
        parts: list = []
        n = 0
        for i, it in enumerate(self.items):
            if isinstance(it, Equipment):
                continue
            if isinstance(it, Bulk):
                return None
            if isinstance(it, Assembly):
                p = it.profile
                if p.kind == "breakout":
                    return None
                if it.a.connector in ("mpo", "mmc"):
                    if p.a_connectors != 1 or p.b_connectors != 1:
                        return None
                    n = n or p.a_positions
                    parts.append(pol.Trunk(it.polarity, it.a, it.b))
                elif p.a_connectors == 2 and p.a_positions == 1:
                    parts.append(pol.Cord("A-to-B" if it.polarity == "B" else "A-to-A"))
                else:
                    return None
                continue
            j = it.join
            if j.kind == "adapter" and j.keying:
                parts.append(pol.Adapter(j.keying))
            elif j.kind == "cassette" and j.transition:
                n = n or j.a_positions
                left = self.flipped(i)  # the duplex side faces left: near end of the channel
                trunk_end = self._array_end(i, left)
                plug = End("mpo", trunk_end.polish if trunk_end else "", "unpinned")
                t = pol.Transition(j.transition, plug, far=not left)
                adapter = pol.Adapter(j.keying or "KU-KD")
                parts.extend((t, adapter) if left else (adapter, t))
            elif j.kind != "adapter":
                return None
        if not n or not any(isinstance(p, pol.Trunk) for p in parts):
            return None
        return pol.Channel(tuple(parts), n, _method(parts))

    def _array_end(self, i: int, left: bool) -> End | None:
        """The array plug that enters cassette ``i`` from its rear: from the right when its
        duplex side faces left."""
        k = i + 1 if left else i - 1
        if 0 <= k < len(self.items) and isinstance(self.items[k], Assembly):
            return self.items[k].a if left else self.items[k].b
        return None

    @property
    def length_m(self) -> float:
        """Cable lengths plus the lengths of the parts the light passes through (adapters,
        cassettes, splitters; a splice sleeve sits over the fiber and adds none)."""
        total = sum(_length_m(it) for it in self.items)
        total += sum(it.join.length_mm / 1000 for it in self.items
                     if isinstance(it, Part) and not it.join.splice)  # fmt: skip
        return round(total, 6)

    def loss(self, wavelength_nm: int = 1310, grade: str = "",
             mhz: float | None = None, fiber: str = "") -> list[LossRow]:  # fmt: skip
        """The loss along one fiber path of the channel, row by row: fiber by type and
        length, the mated pairs inside the channel (not the equipment's own ports), splices,
        and splitters. Parts side by side (the two adapters of a duplex port) are crossed once.
        Mated pairs take the ANSI/TIA-568.3 maximum, or with ``grade`` an IEC 61753-1
        attenuation grade's 97 % maximum (``optical.components``: B, C or D; Bm or Cm for
        multimode). Fiber takes the ANSI/TIA-568.3 cabled maximum for its family (premises or
        outside plant single-mode, or multimode), or with ``fiber`` the maximum attenuation of
        that fiber category at ``wavelength_nm`` (``optical.media``: ``G.652.D``, ``OM4``),
        which must match the cables' mode. With ``mhz``, the insertion loss of the twisted-pair
        channel instead, from each category's limits (``copper.transmission``)."""
        if mhz is not None:
            return self._copper_loss(mhz)
        category = media.fiber(fiber) if fiber else None
        mated_db = (components.grade(grade).max_db if grade
                    else components.TIA_568_3_MAX_CONNECTION_DB)  # fmt: skip
        rows: dict[str, list] = {}
        fiber_km = 0.0
        fiber_db = 0.0
        cables = []
        for i, it in enumerate(self.items):
            t = it.type if isinstance(it, (Assembly, Bulk)) else ""
            if not t.startswith(("smf", "mmf")):
                continue
            family = "mmf" if t.startswith("mmf") else "smf"
            if family == "smf" and isinstance(it, Bulk) and it.outside_plant:
                family = "smf-osp"
            km = _length_m(it) / 1000
            fiber_km += km
            if category is None:
                fiber_db += km * media.cabling_attenuation_db_per_km(family, wavelength_nm)
            elif category.single_mode != (family != "mmf"):
                raise media.FiberError(
                    f"{category.name} is {category.mode}-mode fiber, but item {i} is "
                    f"{'multimode' if family == 'mmf' else 'single-mode'} cable ({t})."
                )
            else:
                fiber_db += km * category.attenuation_db_per_km(wavelength_nm)
            cables.append(i)
        out = []
        if cables:
            name = f"{category.name}, " if category else ""
            out.append(LossRow(f"Fiber, {name}{fiber_km * 1000:g} m", fiber_db, tuple(cables)))
        for i, it in enumerate(self.items):
            if not isinstance(it, Part) or _copper_part(it):
                continue
            # One fiber path crosses one of the parts side by side (one adapter of a duplex
            # pair), so only the part's own connections and splices count, not its count.
            j = it.join
            rows.setdefault("connections", []).extend([i] * j.connections)
            rows.setdefault("splices", []).extend([i] * j.splices)
            if j.loss_db:
                out.append(LossRow(j.name, j.loss_db, (i,)))
        # Count each part once per row, however many mated pairs it holds.
        if n := len(rows.get("connections", [])):
            items = tuple(sorted(set(rows["connections"])))
            label = f"grade {components.grade(grade).grade}, " if grade else ""
            out.append(LossRow(f"Mated pairs, {label}{n} × {mated_db:g} dB", n * mated_db,
                               items))  # fmt: skip
        if n := len(rows.get("splices", [])):
            items = tuple(sorted(set(rows["splices"])))
            splice_db = components.TIA_568_3_MAX_SPLICE_DB
            out.append(LossRow(f"Splices, {n} × {splice_db:g} dB", n * splice_db,
                               items))  # fmt: skip
        # Put the fiber first, then parts in the order they add up.
        return out[:1] + sorted(out[1:], key=lambda r: r.what.startswith("PLC"))

    def _copper_loss(self, mhz: float) -> list[LossRow]:
        out = []
        groups: dict[tuple[str, bool], list[int]] = {}
        for i, it in enumerate(self.items):
            if isinstance(it, (Assembly, Bulk)) and _twisted_pair(it.type):
                groups.setdefault((it.type, isinstance(it, Assembly)), []).append(i)
        if not groups:
            raise tx.TransmissionError("The channel has no twisted-pair cable.")
        spans = self.copper_spans()
        for (ctype, cord), idx in groups.items():
            m = sum(_length_m(self.items[i]) for i in idx)
            span = tx.Span(ctype, m, cord_awg=CORD_AWG if cord else None)
            what = f"{'Cords' if cord else 'Cable'}, {span.category.name}, {m:g} m"
            out.append(LossRow(what, span.insertion_loss_db(mhz), tuple(idx)))
        if n := self.copper_connections:
            low = tx.weakest(s.category for s in spans)
            each = tx.connection_loss_db(low.slug, mhz)
            items = tuple(i for i, it in enumerate(self.items) if _copper_part(it))
            out.append(LossRow(f"Connections, {n} × {each:.2f} dB", n * each, items))
        return out

    def _cable_end(self, i: int, step: int) -> tuple[str, End | None] | None:
        """The cable next to item ``i`` on one side (``step`` -1 or 1): its type and the end
        that faces the item, or None when there is no cable there."""
        k = i + step
        if 0 <= k < len(self.items) and isinstance(self.items[k], (Assembly, Bulk)):
            it = self.items[k]
            return it.type, (it.b if step < 0 else it.a)
        return None

    def reflections(self) -> list[Reflection]:
        """Each reflection along one fiber path, in order: the mated pairs inside the channel
        (not the equipment's own ports), splitters and fusion splices, each at the least return
        loss ``parts.joins`` gives it. A mated pair takes the multimode value, or the
        single-mode one for the polish of the plug that meets it. A mechanical splice has no
        value in the data, so it is left out."""
        out = []
        for i, it in enumerate(self.items):
            if not isinstance(it, Part) or _copper_part(it):
                continue
            j = it.join
            sides = [self._cable_end(i, -1), self._cable_end(i, 1)]
            near = [sd for sd in sides if sd is not None]
            if not near:
                continue
            multimode = any(t.startswith("mmf") for t, _ in near)
            # One mated pair is met from either side; two are one on each side.
            pairs = sides if j.connections == 2 else [near[0]] * j.connections
            for side in pairs:
                end = (side or near[0])[1]
                polish = end.polish if end else "upc"
                rl = j.mated_return_loss(multimode, polish)
                if rl is not None:
                    kind = "multimode" if multimode else ("APC" if polish == "apc" else "UPC")
                    out.append(Reflection(f"{j.name}, mated pair ({kind})", rl, i))
            if j.return_loss_db is not None:
                out.append(Reflection(j.name, j.return_loss_db, i))
        return out

    def return_loss_db(self) -> float:
        """The channel's return loss from its reflections together, adding their powers and
        ignoring the loss between them (the worst case, ``optical.components``)."""
        found = self.reflections()
        if not found:
            raise ValueError("The channel has no fiber parts with a known return loss.")
        return components.combined_return_loss_db(r.return_loss_db for r in found)

    def total_loss(self, wavelength_nm: int = 1310, grade: str = "",
                   mhz: float | None = None, fiber: str = "") -> float:  # fmt: skip
        return sum(r.db for r in self.loss(wavelength_nm, grade, mhz, fiber))


# --- drawing ------------------------------------------------------------------------------------


def _method(parts: list) -> str:
    """The TIA-568.3-E method a chain of parts follows, or "" when it is none of them."""
    for name, m in pol.METHODS.items():
        trunks = [p.type for p in parts if isinstance(p, pol.Trunk)]
        keys = {p.keying for p in parts if isinstance(p, pol.Adapter)}
        transitions = {p.type for p in parts if isinstance(p, pol.Transition)}
        if trunks == [m.trunk] and keys == {m.keying} and transitions == {m.transition}:
            return name
    return ""


def _fmt_m(m: float) -> str:
    if m >= 1000:
        return f"{m / 1000:.4g} km"
    return f"{m:.4g} m" if m >= 1 else f"{m * 1000:g} mm"


def channel_drawing(ch: Channel, scale: float = 20.0, coil_over_m: float = 5.0,
                    dims: str | set[int] = "cables", wavelength_nm: int | None = None,
                    title: str = "", mhz: float | None = None) -> Drawing:  # fmt: skip
    """The channel from the side, left to right.

    ``scale`` is millimeters of drawing per meter of cable (20: 1:50). A run longer than
    ``coil_over_m`` is drawn that long and the rest wound into a coil, marked with its length;
    dimensions give true lengths, and one note under the drawing says it is not to scale.
    Cables take their TIA-598 jacket color (``splices.jacket``): yellow singlemode, aqua OM3
    and OM4, and so on; copper stays gray. Plugs and parts are drawn at 1:1. ``dims`` says
    which items get a dimension line of their own: ``"cables"`` (assemblies and bulk cable),
    ``"all"``, ``"none"``, or a set of item indexes; the channel's total length is always
    dimensioned.
    ``wavelength_nm`` adds the loss budget under the drawing, or for twisted pair ``mhz`` the
    insertion loss at that frequency."""
    items = ch.items
    used = {e.connector for it in items if isinstance(it, Assembly) for e in (it.a, it.b)}
    used |= {e.connector for it in items if isinstance(it, Bulk) for e in (it.a, it.b) if e}
    known = [plug(c) for c in used if c in plugs()]
    pitch = max([p.housing_h_mm for p in known] + [6.0]) + 7.0

    def rows(n: int) -> tuple[float, ...]:
        return tuple(round((k - (n - 1) / 2) * pitch, 3) for k in range(n))

    def depth(i: int) -> float:
        if not 0 <= i < len(items):
            return 0.0
        it = items[i]
        if isinstance(it, Equipment):
            return EQUIPMENT_DEPTH_MM
        if isinstance(it, Part):
            return it.join.depth_mm
        return 0.0

    def cable_type(it) -> str:
        return it.type if isinstance(it, (Assembly, Bulk)) else ""

    styles = {
        **PART_STYLES,
        **JOIN_STYLES,
        "cable": Style(stroke="#5f5e58", width=2.0),
        "leg": Style(stroke="#5f5e58", width=1.6),
        "jacket-edge": Style(stroke="#5f5e58", width=2.5),
        "leg-edge": Style(stroke="#5f5e58", width=2.0),
        **{
            f"{kind}-{slug}": Style(stroke=hex_, width=w)
            for slug, (_, hex_) in _jackets().items()
            for kind, w in (("cable", 1.7), ("leg", 1.3))
        },
        "equipment": Style(fill="#d6d5cf", stroke=INK, width=0.3),
        "port": Style(fill="#1d1c1a", stroke="#55534d", width=0.2),
        "panel": Style(fill="#8f8e84", stroke=INK, width=0.2),
        "furcation": Style(fill="#3c3b37", stroke=INK, width=0.3),
        "label": Style(color=INK),
        "quiet": Style(color=MUTED),
    }
    back: list = []  # cables and plugs, under the parts they enter
    front: list = []  # parts and equipment
    notes: list = []  # labels over the drawing
    spans: list[tuple[int, float, float, str]] = []  # item, x from, x to, dimension text
    coiled = False
    chain = ch.polarity()
    x = 0.0
    ys_all = [0.0]

    def plugs_at(face: float, ys, end: End, ctype: str, left: bool) -> float:
        """Plugs with their faces at ``face``, pointing left (end A) or right; returns where
        their boots end."""
        if end.connector not in plugs():
            return face
        p = plug(end.connector)
        side = plug_side(end.connector, tone_for(ctype, end.polish))
        for y in ys:
            t = translate(face, y) if left else translate(face, y) @ Transform.mirror_x()
            back.append(Use(side, t))
        return face + (p.body_mm + p.boot_mm) * (1 if left else -1)

    def wire(shape, kind: str, ctype: str) -> None:
        """A cable or cord in its jacket color (TIA-598) over a dark edge; gray if it has
        none."""
        if ctype not in _jackets():
            back.append(shape(kind))
            return
        back.append(shape("jacket-edge" if kind == "cable" else "leg-edge"))
        back.append(shape(f"{kind}-{ctype}"))

    def coil(cx: float, y: float, length_m: float, ctype: str) -> None:
        r = COIL_R_MM
        for k in (-1, 0, 1):
            c = cx + k * r * 0.22
            pts = tuple((c + r * _cos(a), y - r + r * _sin(a)) for a in range(0, 361, 10))
            wire(lambda st, pts=pts: Polyline(pts, style=st), "cable", ctype)
        notes.append(Text(cx, y - 2 * r - 3, f"{_fmt_m(length_m)} coiled", 2.6,
                          style="quiet", layer=CABLE_LABELS))  # fmt: skip

    for i, it in enumerate(items):
        if isinstance(it, Equipment):
            ys = rows(it.ports)
            ys_all += ys
            top, bottom = min(ys) - pitch / 2, max(ys) + pitch / 2
            first = i == 0
            x0 = x  # at the start, the block's left edge; at the end, its face
            front.append(Rect(x0, top, EQUIPMENT_MM, bottom - top, rx=1.5, style="equipment"))
            face = x0 + EQUIPMENT_MM if first else x0
            for y in ys:
                px = face - 6 if first else face
                front.append(Rect(px, y - 2.5, 6, 5, rx=0.5, style="port"))
            notes.append(Text(x0 + EQUIPMENT_MM / 2, top - 3, it.name, 3.0, style="label",
                              layer=PART_LABELS))  # fmt: skip
            spans.append((i, face, face, ""))
            x = x0 + EQUIPMENT_MM
            continue
        if isinstance(it, Part):
            j = it.join
            # Draw the ports in use: as many as the plugs either side (all, when none).
            sa, sb = ch._side(i, "a"), ch._side(i, "b")
            na = ch._side(i - 1, "b").count if i and ch._side(i - 1, "b").role == "plug" else 0
            nb = (ch._side(i + 1, "a").count if i + 1 < len(items)
                  and ch._side(i + 1, "a").role == "plug" else 0)  # fmt: skip
            a_ys, b_ys = rows(min(na, sa.count) or sa.count), rows(min(nb, sb.count) or sb.count)
            turned = ch.flipped(i)
            comp_a, comp_b = (b_ys, a_ys) if turned else (a_ys, b_ys)
            ys_all += a_ys + b_ys
            tone = ""
            for nb in (i - 1, i + 1):
                if 0 <= nb < len(items) and cable_type(items[nb]):
                    end = items[nb].b if nb < i else items[nb].a
                    tone = tone_for(cable_type(items[nb]), end.polish if end else "")
                    break
            if j.splice:  # the fiber runs through the sleeve
                for y in a_ys:
                    back.append(Line(x, y, x + j.length_mm, y, style="leg"))
            t = (translate(x + j.length_mm, 0) @ Transform.mirror_x() if turned
                 else translate(x, 0))  # fmt: skip
            front.append(Use(join_side(it.slug, comp_a, comp_b, tone), t))
            top = min(a_ys + b_ys) - j.height_mm / 2
            if it.panel:
                # An adapter mounts at its flange; a cassette or splitter at its front (B) face.
                if j.kind == "adapter":
                    px = x + j.length_mm / 2
                elif j.kind == "jack":  # at its flange, from whichever side it faces
                    px = x + j.length_mm * 0.5
                else:
                    px = x + (9.0 if turned else j.length_mm - 9.0)
                bottom = max(a_ys + b_ys) + j.height_mm / 2
                front.append(Rect(px - 0.8, top - 8, 1.6, bottom - top + 16, style="panel"))
                notes.append(Text(px, top - 11, it.panel, 2.4, style="quiet", layer=PART_LABELS))
                top -= 8
            label = it.label or j.name
            boxed = 3.0 if j.kind in ("cassette", "splitter") else 0.0
            notes.append(Text(x + j.length_mm / 2, top - boxed - (7 if it.panel else 3), label,
                              2.6, style="label", layer=PART_LABELS))  # fmt: skip
            spans.append((i, x, x + j.length_mm, _fmt_m(j.length_mm / 1000)))
            x += j.length_mm
            continue
        # A cable: an assembly or bulk cable, plug faces inside the parts either side.
        ctype = cable_type(it)
        if isinstance(it, Assembly):
            na, nb = it.profile.a_connectors, it.profile.b_connectors
            end_a, end_b, legs = it.a, it.b, it.legs
        else:
            na = nb = 1
            end_a, end_b, legs = it.a, it.b, None
        ys_a, ys_b = rows(na), rows(nb)
        ys_all += ys_a + ys_b
        fa = x - depth(i - 1)
        ea = plugs_at(fa, ys_a, end_a, ctype, True) if end_a else fa
        length = _length_m(it)
        leg_m = legs.leg_length_m if legs else 0.0
        trunk_m = max(length - leg_m, 0.0)
        drawn = min(trunk_m, coil_over_m) * scale
        coil_w = 2.6 * COIL_R_MM if trunk_m > coil_over_m else 0.0
        leg_w = max(leg_m * scale, 30.0) if legs else 0.0
        split = 0.0 if legs else min(30.0, drawn * 0.3)
        eb = ea + drawn + coil_w + leg_w  # cords part within the drawn length
        pb = plug(end_b.connector) if end_b and end_b.connector in plugs() else None
        fb = eb + (pb.body_mm + pb.boot_mm if pb else 0.0)
        if end_b:
            plugs_at(fb, ys_b, end_b, ctype, False)
        # The cable between the boots: cords run apart then join, legs fan from a furcation.
        ja = ea + (split if na > 1 else 0)
        jb = eb - (leg_w if legs else (split if nb > 1 else 0))
        bend = min(10.0, split) if split else 10.0  # a cord's curve ends inside its split
        for y in ys_a if na > 1 else ():
            pts = ((ea, y),) + tuple(s_curve((ja - bend, y), (ja, 0)))
            wire(lambda st, pts=pts: Polyline(pts, style=st), "leg", ctype)
        wire(lambda st, ja=ja, jb=jb: Line(ja, 0, jb, 0, style=st), "cable", ctype)
        for y in ys_b if nb > 1 else ():
            if legs:
                pts = tuple(s_curve((jb, 0), (eb, y)))
            else:
                pts = tuple(s_curve((jb, 0), (jb + bend, y))) + ((eb, y),)
            wire(lambda st, pts=pts: Polyline(pts, style=st), "leg", ctype)
        if legs:
            front.append(Rect(jb - 6, -2.4, 12, 4.8, rx=2.4, style="furcation"))
        if coil_w:
            coiled = True
            coil((ja + jb) / 2, 0, trunk_m - coil_over_m, ctype)
        name = it.name
        if chain and isinstance(it, Assembly) and it.a.connector in ("mpo", "mmc"):
            name += f" · {chain.descriptor()}"
        notes.append(Text((ja + jb) / 2, min(ys_a + ys_b) - pitch / 2 - 2
                          - (2 * COIL_R_MM + 4 if coil_w else 0), name, 2.6,
                          style="label", layer=CABLE_LABELS))  # fmt: skip
        text = _fmt_m(length)
        spans.append((i, fa if end_a else ea, fb if end_b else eb, text))
        x = fb - depth(i + 1) if end_b else eb

    top = min(ys_all) - pitch / 2 - (2 * COIL_R_MM + 8 if coiled else 0) - 16
    bottom = max(ys_all) + pitch / 2 + 6
    want = (
        set(range(len(items))) if dims == "all"
        else set() if dims == "none"
        else {i for i, it in enumerate(items) if isinstance(it, (Assembly, Bulk))}
        if dims == "cables" else set(dims)
    )  # fmt: skip
    d = Drawing(units="mm", stroke=0.3, font=2.6, styles=styles, layers=CHANNEL_LAYERS,
                title=title or ch.name or "Cable channel",
                desc=f"Parts and plugs 1:1; cable lengths 1:{1000 / scale:g}"
                f"{f', runs over {coil_over_m:g} m coiled and not to scale' if coiled else ''}."
                )  # fmt: skip
    for layer, part in (("cabling", back), ("equipment", front)):
        d.add(*(replace(it, layer=layer) for it in part))
    d.add(*notes)
    y = bottom
    row = 0
    for i, x1, x2, text in spans:
        if i in want and x2 > x1:
            d.add(
                Dim(
                    x1,
                    y + 6 + 9 * (row % 2),
                    x2,
                    y + 6 + 9 * (row % 2),
                    text,
                    -3,
                    layer="cabling/dimensions",
                )
            )
            row += 1
    y += 6 + (18 if row > 1 else 9 if row else 0)
    # The channel runs from the first plug to the last (equipment ports are its ends).
    inner = [sp for sp in spans if not isinstance(items[sp[0]], Equipment)] or spans
    x_first, x_last = inner[0][1], inner[-1][2]
    d.add(
        Dim(
            x_first,
            y + 6,
            x_last,
            y + 6,
            f"Channel {_fmt_m(ch.length_m)}",
            -3,
            layer="cabling/dimensions",
        )
    )
    d.add(Text(x_last, y + 13, "Not to scale", 2.4, anchor="end", style="quiet", layer="notes"))
    y += 16
    if wavelength_nm or mhz:
        head = (f"Insertion loss at {mhz:g} MHz (TIA-568.2-D limits)" if mhz
                else f"Loss at {wavelength_nm} nm (TIA-568.3 maxima)")  # fmt: skip
        budget = ch.loss(wavelength_nm or 1310, mhz=mhz)
        d.add(Text(x_first, y, head, 3.0, anchor="start", style="label", layer="cabling/notes"))
        for r in budget:
            y += 5
            d.add(
                Text(x_first, y, r.what, 2.6, anchor="start", style="quiet", layer="cabling/notes")
            )
            d.add(Text(x_first + 90, y, f"{r.db:.2f} dB", 2.6, anchor="end", style="quiet",
                       layer="cabling/notes"))  # fmt: skip
        y += 5
        d.add(Text(x_first, y, "Total", 2.6, anchor="start", style="label", layer="cabling/notes"))
        d.add(Text(x_first + 90, y, f"{sum(r.db for r in budget):.2f} dB", 2.6,
                   anchor="end", style="label", layer="cabling/notes"))  # fmt: skip
        y += 6
    if title or ch.name:
        d.add(Text(min(0.0, x_first), top, title or ch.name, 4.0, anchor="start",
                   style="label", layer="notes"))  # fmt: skip
    return d.fit(8)


def _cos(deg: float) -> float:
    import math

    return math.cos(math.radians(deg))


def _sin(deg: float) -> float:
    import math

    return math.sin(math.radians(deg))


__all__ = [
    "ATTENUATION_DB_PER_KM", "CONNECTION_LOSS_DB", "SPLICE_LOSS_DB", "Bulk", "Channel",
    "Equipment", "LossRow", "Part", "Problem", "Reflection", "channel_drawing",
]  # fmt: skip
