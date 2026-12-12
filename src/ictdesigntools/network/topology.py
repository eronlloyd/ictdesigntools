"""A logical network: its switches tier by tier, the links between them and the VLANs they
carry, checked.

A campus network runs core, distribution and access tiers; a data center fabric runs spines
and leaves. Each switch takes traffic from below (its access ports, or the links from the
tier under it) and sends it up its uplinks. ``check`` finds:

* a switch whose downstream capacity exceeds its uplinks' by more than its tier allows
  (``data/network.toml``: 20:1 at the access tier, 4:1 at distribution, 3:1 at a leaf), or by
  more than the topology's own ``max_ratios``;
* a switch below the top tier with no uplink, or, where the topology asks for redundancy
  (``redundant=True``), one whose uplinks all go to one switch;
* a VLAN a switch carries that one of its uplinks does not allow, so it never reaches the
  tier above; and a VLAN used but never named.

>>> t = Topology("Campus", vlans=[Vlan(10, "Staff"), Vlan(20, "Voice")])
>>> t.devices += [Device("CORE-1", "core"), Device("DIST-1", "distribution"),
...               Device("ACC-1", "access", access_ports=48, access_gbps=1, vlans=(10, 20))]
>>> t.links += [NetLink("DIST-1", "CORE-1", gbps=40), NetLink("ACC-1", "DIST-1", gbps=10,
...                                                          count=2, vlans=(10,))]
>>> report = check(t)
>>> report.capacity["ACC-1"].ratio
2.4
>>> [p.message for p in report.problems]
['ACC-1-DIST-1 does not allow VLAN 20, which ACC-1 carries.']
"""

from dataclasses import dataclass, field
from functools import cache

from ..draw.graph import Graph
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict

__all__ = ["Vlan", "Device", "NetLink", "Topology", "Capacity", "Problem", "TopologyReport",
           "tier_rank", "max_ratio", "optic", "check", "from_graph", "group",
           "FiberRun", "fiber_runs"]  # fmt: skip


@dataclass(frozen=True)
class Vlan:
    """A VLAN: its ``id``, its ``name``, and the ``subnet`` it is routed as, if known."""

    id: int
    name: str = ""
    subnet: str = ""


@dataclass
class Device:
    """A switch (or a server): its ``name`` and ``tier`` (a ``tier`` row of
    ``data/network.toml``: ``"core"``, ``"distribution"``, ``"access"``, ``"spine"``,
    ``"leaf"``, ``"server"``), the ports it serves endpoints on (``access_ports`` of
    ``access_gbps`` each), and the ``vlans`` it puts them on. ``location`` is where it stands
    (a rack, a row or a room), to add up the fiber between places; ``quantity`` greater
    than one makes it a group of like devices, as ``group`` builds."""

    name: str
    tier: str
    access_ports: int = 0
    access_gbps: float = 1.0
    vlans: tuple[int, ...] = ()
    location: str = ""
    quantity: int = 1


@dataclass
class NetLink:
    """Links from switch ``a`` up to switch ``b`` (or between peers in one tier): ``count``
    links of ``gbps`` each, bundled when there are several (``lag``, the bundle's name), and
    the ``vlans`` they allow; ``None`` allows all. ``media`` is a NetBox cable type, for the
    drawing, and ``optic`` a row of ``data/optics.toml``, for the fibers each link lights."""

    a: str
    b: str
    gbps: float
    count: int = 1
    vlans: tuple[int, ...] | None = None
    lag: str = ""
    media: str = ""
    optic: str = ""

    @property
    def name(self) -> str:
        return self.lag or f"{self.a}-{self.b}"

    @property
    def total_gbps(self) -> float:
        return self.gbps * self.count

    @property
    def connectors(self) -> int:
        """The connectors the links take at each end (MPOs, LCs), by their optic; 0 without."""
        return optic(self.optic)["connectors"] * self.count if self.optic else 0

    @property
    def lit_fibers(self) -> int:
        """The fibers the links light, by their optic; 0 without one."""
        return optic(self.optic)["lit_fibers"] * self.count if self.optic else 0

    @property
    def strands(self) -> int:
        """The fibers the links' connectors hold, lit or dark: what they take of a trunk."""
        return (optic(self.optic)["fibers_per_connector"] * self.connectors) if self.optic else 0

    @property
    def speed(self) -> str:
        """The links as a label writes them: ``10G``, ``2×10G``."""
        each = f"{self.gbps:g}G" if self.gbps >= 1 else f"{self.gbps * 1000:g}M"
        return f"{self.count}×{each}" if self.count > 1 else each


@dataclass
class Topology:
    """A logical network: its devices, links and VLANs. ``redundant=True`` asks for every
    switch below the top tier to have uplinks to two switches. ``max_ratios`` sets a tier's
    largest oversubscription, over ``data/network.toml``'s (``{"leaf": 1}`` for a
    non-blocking fabric)."""

    name: str
    devices: list[Device] = field(default_factory=list)
    links: list[NetLink] = field(default_factory=list)
    vlans: list[Vlan] = field(default_factory=list)
    redundant: bool = False
    max_ratios: dict[str, float] = field(default_factory=dict)

    def device(self, name: str) -> Device:
        """The device called ``name``."""
        for d in self.devices:
            if d.name == name:
                return d
        raise KeyError(f"No device {name!r} in {self.name}.")

    def rank(self, name: str) -> int:
        """The rank of a device's tier: 0 at the top."""
        return tier_rank(self.device(name).tier)

    def uplinks(self, name: str) -> list[NetLink]:
        """The links from a device to the tier above."""
        return [k for k in self.links if self._up(k) == (name, True)]

    def _up(self, link: NetLink) -> tuple[str, bool]:
        """The lower end of a link, and whether it is an uplink (not a peer link)."""
        ra, rb = self.rank(link.a), self.rank(link.b)
        if ra == rb:
            return link.a, False
        return (link.a, True) if ra > rb else (link.b, True)

    def upper(self, link: NetLink) -> str:
        """The upper end of a link (its ``b`` for a peer link)."""
        low, _ = self._up(link)
        return link.b if low == link.a else link.a

    def to_dict(self) -> dict:
        """The topology as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesigntools.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Topology:
        """The topology from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


def _tiers() -> dict[str, dict]:
    from ..data import rows

    return {row["slug"]: row for row in rows("network", "tier")}


@cache
def _optics() -> dict[str, dict]:
    from ..data import rows

    return {row["slug"]: row for row in rows("optics", "optic")}


def optic(slug: str) -> dict:
    """A row of ``data/optics.toml``: a port's connector, connectors, fibers lit and held.

    >>> o = optic("ndr-400g-sr4")
    >>> o["connector"], o["lit_fibers"], o["fibers_per_connector"]
    ('mpo', 8, 12)
    """
    found = _optics().get(slug)
    if found is None:
        raise KeyError(f"No optic {slug!r}; use one of {', '.join(sorted(_optics()))}.")
    return found


def tier_rank(tier: str) -> int:
    """A tier's rank: 0 for the core or spines, 1 for distribution or leaves, 2 for access
    and servers, and -1 for the super-spines (core switches) of a three-tier fabric."""
    found = _tiers().get(tier)
    if found is None:
        raise KeyError(f"No tier {tier!r}; use one of {', '.join(sorted(_tiers()))}.")
    return int(found["level"]) - 2


def max_ratio(tier: str) -> float | None:
    """The most a tier may oversubscribe its uplinks (20.0 for 20:1), or None for the top."""
    found = _tiers().get(tier, {})
    return float(found["max_ratio"]) if "max_ratio" in found else None


@dataclass(frozen=True, slots=True)
class Capacity:
    """A switch's downstream and uplink capacity, in Gb/s, and their ratio (0.0 when it has
    no uplinks)."""

    down_gbps: float
    up_gbps: float

    @property
    def ratio(self) -> float:
        return round(self.down_gbps / self.up_gbps, 2) if self.up_gbps else 0.0


@dataclass(frozen=True, slots=True)
class Problem:
    """Something wrong: its ``kind`` ("oversubscription", "connect", "redundancy" or
    "vlan"), a ``message``, and the device or link it ``concerns``."""

    kind: str
    message: str
    concerns: str = ""


@dataclass(frozen=True, slots=True)
class TopologyReport:
    """What ``check`` finds: each switch's capacity, the VLANs it carries, and the problems."""

    capacity: dict[str, Capacity]
    carried: dict[str, tuple[int, ...]]
    problems: tuple[Problem, ...]

    def about(self, name: str) -> list[Problem]:
        """The problems that concern a device or link."""
        return [p for p in self.problems if p.concerns == name]


def _a(word: str) -> str:
    return "an" if word[:1] in "aeiou" else "a"


def check(topology: Topology) -> TopologyReport:
    """Each switch's capacity and oversubscription, its uplinks, and the VLANs on them."""
    t = topology
    names = {d.name for d in t.devices}
    for k in t.links:
        missing = [n for n in (k.a, k.b) if n not in names]
        if missing:
            raise KeyError(f"{k.name} ends at devices not in {t.name}: {', '.join(missing)}.")
        if k.count < 1 or k.gbps <= 0:
            raise ValueError(f"{k.name} needs at least one link of some speed.")
    problems: list[Problem] = []
    top = min((tier_rank(d.tier) for d in t.devices), default=0)
    ups: dict[str, list] = {d.name: [] for d in t.devices}
    downs: dict[str, list] = {d.name: [] for d in t.devices}
    for k in t.links:
        low, is_up = t._up(k)
        if is_up:
            ups[low].append(k)
            downs[t.upper(k)].append(k)

    capacity = {}
    for d in t.devices:
        down = d.access_ports * d.access_gbps * d.quantity
        down += sum(k.total_gbps for k in downs[d.name])
        up = sum(k.total_gbps for k in ups[d.name])
        capacity[d.name] = cap = Capacity(down, up)
        limit = t.max_ratios.get(d.tier, max_ratio(d.tier))
        if cap.up_gbps and limit is not None and cap.ratio > limit:
            message = (f"{d.name} is oversubscribed {cap.ratio:g}:1; {_a(d.tier)} {d.tier} "
                       f"switch should be at most {limit:g}:1.")  # fmt: skip
            problems.append(Problem("oversubscription", message, d.name))
        if tier_rank(d.tier) > top and not ups[d.name]:
            problems.append(Problem("connect", f"{d.name} has no uplink.", d.name))
        elif t.redundant and ups[d.name] and sum(
                t.device(u).quantity for u in {t.upper(k) for k in ups[d.name]}) < 2:  # fmt: skip
            message = f"{d.name}'s uplinks all go to {t.upper(ups[d.name][0])}; it needs two."
            problems.append(Problem("redundancy", message, d.name))

    # VLANs, from the access tier up: a switch carries its own and what its downlinks bring.
    named = {v.id for v in t.vlans}
    used = {v for d in t.devices for v in d.vlans} | {v for k in t.links for v in k.vlans or ()}
    for v in sorted(used - named):
        problems.append(Problem("vlan", f"VLAN {v} is used but not named.", t.name))
    carried: dict[str, set[int]] = {}
    for d in sorted(t.devices, key=lambda d: -tier_rank(d.tier)):
        here = set(d.vlans)
        for k in downs[d.name]:
            below = carried.get(t._up(k)[0], set())
            here |= below if k.vlans is None else below & set(k.vlans)
        carried[d.name] = here
        for k in ups[d.name]:
            if k.vlans is None:
                continue
            for v in sorted(here - set(k.vlans)):
                problems.append(Problem("vlan", f"{k.name} does not allow VLAN {v}, which "
                                        f"{d.name} carries.", k.name))  # fmt: skip
    return TopologyReport(capacity, {n: tuple(sorted(v)) for n, v in carried.items()},
                          tuple(problems))  # fmt: skip


def from_graph(g: Graph, name: str = "Fabric", *, media: str = "") -> Topology:
    """A topology from a graph whose nodes carry a ``role`` that names a tier (``spine``,
    ``leaf`` … as ``network.clos.leaf_spine`` builds it) and whose edges carry ``gbps``;
    parallel edges become one ``NetLink`` with a count. Leaves' ``downlinks`` and
    ``downlink_gbps`` become their access ports; nodes of other roles (servers) are left
    out.

    >>> from ictdesigntools.network.clos import leaf_spine
    >>> t = from_graph(leaf_spine(spines=2, leaves=4, uplink_gbps=100, downlinks=48,
    ...                           downlink_gbps=25, uplinks=2))
    >>> len(t.devices), len(t.links), t.links[0].speed
    (6, 8, '2×100G')
    """
    tiers = _tiers()
    t = Topology(name)
    for n, attrs in g.nodes.items():
        role = attrs.get("role", "")
        if role in tiers and role != "server":  # leaves' downlinks already count servers
            ports, gbps = int(attrs.get("downlinks", 0)), float(attrs.get("downlink_gbps", 1.0))
            t.devices.append(Device(str(n), role, access_ports=ports, access_gbps=gbps))
    kept = {d.name for d in t.devices}
    bundles: dict[tuple[str, str], NetLink] = {}
    for e in g.edges:
        if e.u not in kept or e.v not in kept:
            continue
        a, b = (e.u, e.v) if tier_rank(g.nodes[e.u]["role"]) >= tier_rank(g.nodes[e.v]["role"]) \
            else (e.v, e.u)  # fmt: skip
        found = bundles.get((a, b))
        if found is None:
            bundles[(a, b)] = NetLink(a, b, float(e.attrs.get("gbps", 1.0)), media=media)
        else:
            found.count += 1
    t.links = list(bundles.values())
    return t


def group(topology: Topology, key=None, name: str = "") -> Topology:
    """The topology with like devices gathered into one: ``key(device)`` names the group a
    device goes in (by default its tier and location). Each group is a ``Device`` with the
    ``quantity`` it holds; the links between two groups become one ``NetLink`` with their
    count, so a fabric of hundreds of nodes draws as a few blocks.

    >>> t = Topology("F", devices=[Device(f"n{i}", "server", location="R1") for i in (1, 2)]
    ...                  + [Device("leaf1", "leaf", location="R9")],
    ...              links=[NetLink(f"n{i}", "leaf1", 400, optic="ndr-400g-sr4") for i in (1, 2)])
    >>> g = group(t)
    >>> [(d.name, d.quantity) for d in g.devices], g.links[0].count
    ([('server R1', 2), ('leaf R9', 1)], 2)
    """
    key = key or (lambda d: f"{d.tier} {d.location}".strip())
    members: dict[str, list[Device]] = {}
    for d in topology.devices:
        members.setdefault(key(d), []).append(d)
    of = {d.name: g for g, ds in members.items() for d in ds}
    out = Topology(name or topology.name, vlans=list(topology.vlans),
                   redundant=topology.redundant, max_ratios=dict(topology.max_ratios))  # fmt: skip
    for g, ds in members.items():
        first = ds[0]
        where = first.location if all(d.location == first.location for d in ds) else ""
        out.devices.append(Device(g, first.tier, first.access_ports, first.access_gbps,
                                  first.vlans, where, sum(d.quantity for d in ds)))  # fmt: skip
    bundles: dict[tuple, NetLink] = {}
    for k in topology.links:
        ident = (of[k.a], of[k.b], k.gbps, k.optic, k.media, k.vlans)
        found = bundles.get(ident)
        if found is None:
            bundles[ident] = NetLink(of[k.a], of[k.b], k.gbps, k.count, k.vlans,
                                     media=k.media, optic=k.optic)  # fmt: skip
        else:
            found.count += k.count
    out.links = list(bundles.values())
    return out


@dataclass(frozen=True, slots=True)
class FiberRun:
    """The fiber between two places (or within one, ``a == b``): the links, the connectors
    at each end, the fibers lit and the strands the connectors hold."""

    a: str
    b: str
    links: int
    connectors: int
    lit_fibers: int
    strands: int

    def trunks(self, fibers: int = 144) -> int:
        """Trunk cables of ``fibers`` strands each that carry the run's connectors."""
        return -(-self.strands // fibers)


def fiber_runs(topology: Topology, by=None) -> list[FiberRun]:
    """The fiber the links light between places, ``by(device)`` naming a device's place (its
    ``location`` by default; its ``tier`` for the fiber between tiers). Links without an
    ``optic`` are left out. Runs come largest first.

    >>> t = Topology("F", devices=[Device("n1", "server", location="R1"),
    ...                            Device("leaf1", "leaf", location="R9")],
    ...              links=[NetLink("n1", "leaf1", 400, count=8, optic="ndr-400g-sr4")])
    >>> run = fiber_runs(t)[0]
    >>> run.connectors, run.lit_fibers, run.strands, run.trunks(144)
    (8, 64, 96, 1)
    """
    by = by or (lambda d: d.location)
    place = {d.name: by(d) for d in topology.devices}
    runs: dict[tuple[str, str], list[int]] = {}
    for k in topology.links:
        if not k.optic:
            continue
        a, b = sorted((place[k.a], place[k.b]))
        total = runs.setdefault((a, b), [0, 0, 0, 0])
        for i, v in enumerate((k.count, k.connectors, k.lit_fibers, k.strands)):
            total[i] += v
    found = [FiberRun(a, b, *v) for (a, b), v in runs.items()]
    return sorted(found, key=lambda r: (-r.strands, r.a, r.b))
