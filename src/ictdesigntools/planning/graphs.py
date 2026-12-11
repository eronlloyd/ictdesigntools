"""Planning graphs: a plan and its test fit as graphs, and the analyses that run on them.

Drawings show whether an option fits; graphs show whether it works: what is left when a
module fails, whether each space really has two independent paths, how the spaces connect.
Every graph here is plain data, a ``Graph`` of nodes and edges with attributes, so it needs
no dependency and exports as JSON, to NetworkX (``to_networkx``) or, with TopologicPy installed
(it is not a dependency; see #115), to Topologic cells (``topologic_cells`` and ``to_topologic``).

* ``space_graph(fit)``: the building, its rooms, their rows and racks by containment, and the
  rooms that share a wall by adjacency;
* ``power_graph(plan)``: utility and switchgear, then each path's transfer switch and
  generator, its UPS modules and distribution board, to each space with racks;
* ``cooling_graph(plan)``: heat rejection, the CDUs and the air handling, to each space;
* ``network_graph(plan)``: the entrance rooms, the MDA and each hall, with fibers.

Analyses:

* ``single_points_of_failure(g, sources, sinks)``: the nodes whose loss cuts a sink off from
  every source;
* ``disjoint_paths(g, source, sink)``: how many paths share no node between them;
* ``failure(plan, failed)``: the UPS and distribution capacity left for each space when the
  named power nodes fail, and whether it still carries the load; ``n_minus_1(plan)`` fails
  each power node in turn. Results are ``spaces.capacity.Problem``\\s where load is lost.

>>> from ictdesigntools.planning import Requirement, compose
>>> f3 = compose(Requirement("B200", system="dgx-b200", sus=4, availability="F3"))
>>> g = power_graph(f3)
>>> single_points_of_failure(g, ["utility"], ["space:DH-1"])
['swgr', 'transformer', 'utility']
>>> disjoint_paths(g, "swgr", "space:DH-1")
2
>>> [(r.failed, r.carried) for r in n_minus_1(f3) if not r.carried][:2]
[(('ats:A',), False), (('dist:A',), False)]
"""

import json
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..serialize import SerializationError
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict
from ..spaces.capacity import CapacityPlan, CapacityReport, Problem, report
from .fit import Fit

__all__ = ["Graph", "space_graph", "power_graph", "cooling_graph", "network_graph",
           "single_points_of_failure", "disjoint_paths", "Failure", "failure", "n_minus_1",
           "to_networkx", "topologic_cells", "to_topologic"]  # fmt: skip


@dataclass
class Graph:
    """Nodes by id, each a dict of attributes (``kind`` at least), and directed edges
    ``(a, b, attributes)``; ``directed`` False treats each edge both ways."""

    name: str
    nodes: dict[str, dict] = field(default_factory=dict)
    edges: list[tuple[str, str, dict]] = field(default_factory=list)
    directed: bool = True

    def add(self, node: str, kind: str, **attrs) -> str:
        self.nodes[node] = {"kind": kind, **attrs}
        return node

    def link(self, a: str, b: str, **attrs) -> None:
        self.edges.append((a, b, attrs))

    def succ(self, node: str, without: frozenset = frozenset()) -> list[str]:
        out = [b for a, b, _ in self.edges if a == node and b not in without]
        if not self.directed:
            out += [a for a, b, _ in self.edges if b == node and a not in without]
        return out

    def reaches(self, sources: Iterable[str], sink: str, without: frozenset = frozenset()) -> bool:
        """Some source reaches ``sink`` without passing the nodes in ``without``."""
        seen = {s for s in sources if s not in without}
        todo = deque(seen)
        while todo:
            n = todo.popleft()
            if n == sink:
                return True
            for m in self.succ(n, without):
                if m not in seen:
                    seen.add(m)
                    todo.append(m)
        return False

    def to_dict(self) -> dict:
        """The graph as JSON-ready data under a ``format`` and ``schema`` header
        (``ictdesigntools.serialize``): its name, whether it is directed, its nodes with their
        ids and its edges with their ``source`` and ``target``."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Graph:
        """A graph from ``to_dict`` data. Raises ``SerializationError``, a ``ValueError``
        naming the node or edge that is wrong."""
        return _from_dict(data, cls)

    def to_json(self) -> str:
        """``to_dict()`` as JSON text."""
        return json.dumps(self.to_dict(), indent=1, ensure_ascii=False)

    # The graph's own layout of its data, which serialize uses in place of the fields.
    def _to_data(self) -> dict:
        return {"name": self.name, "directed": self.directed,
                "nodes": [{"id": k, **_plain(v)} for k, v in self.nodes.items()],
                "edges": [{"source": a, "target": b, **_plain(e)}
                          for a, b, e in self.edges]}  # fmt: skip

    @classmethod
    def _from_data(cls, data: dict, path: str) -> Graph:
        if not isinstance(data, dict):
            raise SerializationError(path, "expected an object (Graph).")
        unknown = set(data) - {"name", "directed", "nodes", "edges"}
        if unknown:
            raise SerializationError(path, f"unknown field(s) {', '.join(sorted(unknown))} "
                                           "for a Graph.")  # fmt: skip
        if not isinstance(data.get("name"), str):
            raise SerializationError("name", "missing or not text; a Graph needs it.")
        directed = data.get("directed", True)
        if not isinstance(directed, bool):
            raise SerializationError("directed", "expected true or false.")
        g = cls(data["name"], directed=directed)
        for i, node in enumerate(data.get("nodes", [])):
            where = f"nodes[{i}]"
            if not isinstance(node, dict) or not isinstance(node.get("id"), str):
                raise SerializationError(where, "a node is an object with a text id.")
            if not isinstance(node.get("kind"), str):
                raise SerializationError(f"{where}.kind", "missing; every node has a kind.")
            if node["id"] in g.nodes:
                raise SerializationError(f"{where}.id", f"“{node['id']}” is used twice.")
            g.nodes[node["id"]] = {k: v for k, v in node.items() if k != "id"}
        for i, edge in enumerate(data.get("edges", [])):
            where = f"edges[{i}]"
            if not isinstance(edge, dict):
                raise SerializationError(where, "an edge is an object.")
            for end in ("source", "target"):
                if edge.get(end) not in g.nodes:
                    raise SerializationError(
                        f"{where}.{end}", f"{edge.get(end)!r} is not a node of the graph."
                    )
            g.edges.append(
                (
                    edge["source"],
                    edge["target"],
                    {k: v for k, v in edge.items() if k not in ("source", "target")},
                )
            )
        return g

    @classmethod
    def _json_schema(cls) -> dict:
        text = {"type": "string"}
        return {"type": "object", "required": ["name"], "additionalProperties": False,
                "properties": {
                    "name": text, "directed": {"type": "boolean"},
                    "nodes": {"type": "array", "items": {
                        "type": "object", "required": ["id", "kind"],
                        "properties": {"id": text, "kind": text}}},
                    "edges": {"type": "array", "items": {
                        "type": "object", "required": ["source", "target"],
                        "properties": {"source": text, "target": text}}}}}  # fmt: skip


def _plain(attrs: dict) -> dict:
    """Attributes as JSON values: tuples as lists, nested all the way down."""
    return json.loads(json.dumps(attrs))


def _box(outline) -> tuple[float, float, float, float]:
    xs = [x for x, _ in outline]
    ys = [y for _, y in outline]
    return min(xs), min(ys), max(xs), max(ys)


def _touch(a, b, tol: float = 1.0) -> bool:
    """Two boxes share a stretch of wall."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    over_x = min(ax1, bx1) - max(ax0, bx0)
    over_y = min(ay1, by1) - max(ay0, by0)
    return (abs(over_x) <= tol and over_y > tol) or (abs(over_y) <= tol and over_x > tol)


def space_graph(fit: Fit) -> Graph:
    """The test fit's spaces: building ⊃ rooms ⊃ rows ⊃ racks (edges ``contains``), and the
    rooms that share a wall (edges ``adjacent``, both ways). Undirected."""
    g = Graph(f"{fit.plan.name}: spaces", directed=False)
    root = g.add("building", "building", area_m2=fit.floor_m2)
    boxes = {}
    for name, sp in fit.rooms.items():
        node = g.add(f"room:{name}", sp.kind, area_m2=sp.area_m2)
        g.link(root, node, relation="contains")
        boxes[node] = _box(sp.outline)
    for p in fit.layout.racks:
        room = f"room:{p.space.name}"
        row = f"row:{p.group.slug}"
        if row not in g.nodes:
            g.add(row, "row", name=p.group.name)
            g.link(room, row, relation="contains")
        g.add(f"rack:{p.facility_id}", "rack", phase=p.tags[0] if p.tags else "")
        g.link(row, f"rack:{p.facility_id}", relation="contains")
    rooms = list(boxes)
    for i, a in enumerate(rooms):
        for b in rooms[i + 1 :]:
            if _touch(boxes[a], boxes[b]):
                g.link(a, b, relation="adjacent")
    return g


def _paths(plan: CapacityPlan) -> list[str]:
    found = sorted({s.name.rsplit("-", 1)[1] for s in plan.spaces
                    if s.kind == "electrical-room" and "-" in s.name})  # fmt: skip
    return found or ["A"]


def power_graph(plan: CapacityPlan, r: CapacityReport | None = None) -> Graph:
    """The plan's power distribution: utility → transformer → switchgear → for each path an
    ATS (with a generator on its alternate) → each UPS module (``capacity_kw``) → the path's
    distribution board → each space with racks (``load_kw``, ``provided_kw``). The UPS
    modules of ``report`` are spread over the paths."""
    r = r or report(plan)
    b = plan.basis
    g = Graph(f"{plan.name}: power")
    g.add("utility", "utility", capacity_kw=b.utility_kw.value if b.utility_kw else None)
    g.add("transformer", "transformer")
    g.add("swgr", "switchgear")
    g.link("utility", "transformer")
    g.link("transformer", "swgr")
    paths = _paths(plan)
    modules = r.ups_modules or 0
    module_kw = b.ups_module_kw.value if b.ups_module_kw else 0.0
    loads = {s.name: s for s in r.spaces}
    for i, side in enumerate(paths):
        ats = g.add(f"ats:{side}", "transfer-switch", path=side)
        gen = g.add(f"gen:{side}", "generator", path=side)
        dist = g.add(f"dist:{side}", "distribution", path=side)
        g.link("swgr", ats)
        g.link(gen, ats)
        here = modules // len(paths) + (i < modules % len(paths))
        if here:
            for m in range(1, here + 1):
                ups = g.add(f"ups:{side}{m}", "ups-module", path=side, capacity_kw=module_kw)
                g.link(ats, ups)
                g.link(ups, dist)
        else:  # no UPS: the ATS feeds the board
            g.link(ats, dist)
    for s in plan.spaces:
        if not s.rows:
            continue
        node = g.add(f"space:{s.name}", s.kind, load_kw=loads[s.name].it_kw,
                     provided_kw=s.power_kw.value if s.power_kw else None)  # fmt: skip
        for side in paths:
            g.link(f"dist:{side}", node)
    return g


def cooling_graph(plan: CapacityPlan, r: CapacityReport | None = None) -> Graph:
    """The plan's cooling: heat rejection → each CDU (``capacity_kw``) → the spaces with heat
    to liquid, and heat rejection → air handling → the spaces with heat to air."""
    r = r or report(plan)
    b = plan.basis
    g = Graph(f"{plan.name}: cooling")
    g.add("rejection", "heat-rejection", load_kw=r.it_kw)
    loads = {s.name: s for s in r.spaces}
    cdus = []
    for i in range(1, (r.cdu_modules or 0) + 1):
        cdus.append(g.add(f"cdu:{i}", "cdu", capacity_kw=b.cdu_module_kw.value))
        g.link("rejection", cdus[-1])
    if r.air_kw:
        g.add("air", "air-handling", load_kw=r.air_kw)
        g.link("rejection", "air")
    for s in plan.spaces:
        if not s.rows:
            continue
        ld = loads[s.name]
        node = g.add(f"space:{s.name}", s.kind, liquid_kw=ld.liquid_kw, air_kw=ld.air_kw)
        if ld.liquid_kw:
            for c in cdus:
                g.link(c, node)
        if ld.air_kw:
            g.link("air", node)
    return g


def network_graph(plan: CapacityPlan, r: CapacityReport | None = None) -> Graph:
    """The plan's cabling hierarchy: each entrance room → each MDA → each computer room,
    the edge to a computer room carrying its ``fibers``."""
    r = r or report(plan)
    g = Graph(f"{plan.name}: network")
    loads = {s.name: s for s in r.spaces}
    ers = [g.add(f"space:{s.name}", s.kind) for s in plan.spaces if s.kind == "entrance-room"]
    mdas = [g.add(f"space:{s.name}", s.kind, racks=loads[s.name].racks if s.name in loads else 0)
            for s in plan.spaces if s.kind == "mda"]  # fmt: skip
    for e in ers:
        for m in mdas:
            g.link(e, m)
    for s in plan.spaces:
        if s.kind == "computer-room" and s.rows:
            node = g.add(f"space:{s.name}", s.kind, racks=loads[s.name].racks)
            for m in mdas:
                g.link(m, node, fibers=loads[s.name].fibers)
    return g


def single_points_of_failure(g: Graph, sources: list[str], sinks: list[str]) -> list[str]:
    """The nodes (sources and sinks included, sinks themselves excepted) whose loss alone cuts
    some sink off from every source, sorted."""
    out = []
    for n in g.nodes:
        if n in sinks:
            continue
        gone = frozenset([n])
        if any(not g.reaches(sources, sink, gone) for sink in sinks):
            out.append(n)
    return sorted(out)


def disjoint_paths(g: Graph, source: str, sink: str) -> int:
    """The most paths from ``source`` to ``sink`` that share no node but those two: each
    node split in two joined by a unit capacity, then augmenting paths found breadth first."""
    cap: dict[tuple[str, str], int] = {}

    def add(a, b, c):
        cap[(a, b)] = cap.get((a, b), 0) + c
        cap.setdefault((b, a), 0)

    big = len(g.nodes) + 1
    for n in g.nodes:
        add(f"{n}/in", f"{n}/out", big if n in (source, sink) else 1)
    for a, b, _ in g.edges:
        add(f"{a}/out", f"{b}/in", big)
        if not g.directed:
            add(f"{b}/out", f"{a}/in", big)
    nbrs: dict[str, list[str]] = {}
    for a, b in cap:
        nbrs.setdefault(a, []).append(b)
    s, t, flow = f"{source}/out", f"{sink}/in", 0
    while True:
        prev = {s: None}
        todo = deque([s])
        while todo and t not in prev:
            u = todo.popleft()
            for v in nbrs.get(u, []):
                if v not in prev and cap[(u, v)] > 0:
                    prev[v] = u
                    todo.append(v)
        if t not in prev:
            return flow
        v = t
        while prev[v] is not None:
            u = prev[v]
            cap[(u, v)] -= 1
            cap[(v, u)] += 1
            v = u
        flow += 1


@dataclass(frozen=True, slots=True)
class Failure:
    """What a set of failed power nodes leaves: the UPS capacity still connected
    (``available_kw``; with no UPS, the provided power still connected), the IT load, whether
    it is ``carried``, the spaces cut off, and the problems."""

    failed: tuple[str, ...]
    available_kw: float
    load_kw: float
    carried: bool
    lost: tuple[str, ...]
    problems: tuple[Problem, ...]


def failure(plan: CapacityPlan, failed: Iterable[str], g: Graph | None = None,
            r: CapacityReport | None = None) -> Failure:  # fmt: skip
    """The plan's power with the ``failed`` nodes of ``power_graph`` out of service. The UPS
    modules still fed from the utility or a generator, and still feeding a distribution
    board, must carry the IT load of every space with racks; a space with no path left is
    lost."""
    r = r or report(plan)
    g = g or power_graph(plan, r)
    gone = frozenset(failed)
    unknown = gone - set(g.nodes)
    if unknown:
        raise KeyError(f"No power node {', '.join(sorted(unknown))}; use one of "
                       f"{', '.join(g.nodes)}.")  # fmt: skip
    sources = ["utility"] + [n for n, a in g.nodes.items() if a["kind"] == "generator"]
    spaces = [n for n, a in g.nodes.items() if n.startswith("space:")]
    lost = tuple(n.split(":", 1)[1] for n in spaces if not g.reaches(sources, n, gone))
    load = sum(g.nodes[n]["load_kw"] for n in spaces)
    ups = [n for n, a in g.nodes.items() if a["kind"] == "ups-module"]
    if ups:
        live = [n for n in ups if n not in gone and g.reaches(sources, n, gone)
                and any(g.reaches([n], s, gone) for s in spaces)]  # fmt: skip
        available = sum(g.nodes[n]["capacity_kw"] for n in live)
    else:
        available = sum(g.nodes[n]["provided_kw"] or 0.0 for n in spaces
                        if n.split(":", 1)[1] not in lost)  # fmt: skip
    problems = [Problem("failure", f"{', '.join(sorted(gone))} out: {s} has no power path.",
                        (f"spaces.{s}",)) for s in lost]  # fmt: skip
    if available + 1e-9 < load:
        problems.append(Problem("failure", f"{', '.join(sorted(gone))} out: {available:,.0f} kW "
                                f"of UPS left for {load:,.0f} kW of IT load.",
                                ("basis.ups_module_kw", "basis.power_redundancy")))  # fmt: skip
    return Failure(tuple(sorted(gone)), available, load, not problems, lost, tuple(problems))


def n_minus_1(plan: CapacityPlan, kinds: Iterable[str] = ("utility", "transformer",
              "switchgear", "transfer-switch", "generator", "ups-module", "distribution")
              ) -> list[Failure]:  # fmt: skip
    """``failure`` for each power node of ``kinds`` failed alone, in the graph's order. The
    utility fails with its generators running, as a utility outage does."""
    r = report(plan)
    g = power_graph(plan, r)
    return [failure(plan, [n], g, r) for n, a in g.nodes.items() if a["kind"] in set(kinds)]


def to_networkx(g: Graph):
    """The graph as a NetworkX ``DiGraph`` (or ``Graph`` when undirected); needs networkx."""
    import networkx as nx

    out = nx.DiGraph(name=g.name) if g.directed else nx.Graph(name=g.name)
    for n, a in g.nodes.items():
        out.add_node(n, **a)
    for a, b, e in g.edges:
        out.add_edge(a, b, **e)
    return out


def topologic_cells(fit: Fit) -> list[dict]:
    """Each room and rack of the test fit as a box for a Topologic cell, in meters: its
    ``origin`` (the lower corner), ``width`` (x), ``length`` (y) and ``height`` (z), and the
    ``dictionary`` it carries (name, kind, and for a rack its row and phase)."""
    ceiling = fit.layout.floor.ceiling_mm / 1000
    out = []
    for name, sp in fit.rooms.items():
        x0, y0, x1, y1 = _box(sp.outline)
        out.append({"origin": (x0 / 1000, y0 / 1000, 0.0), "width": (x1 - x0) / 1000,
                    "length": (y1 - y0) / 1000, "height": ceiling,
                    "dictionary": {"name": name, "kind": sp.kind}})  # fmt: skip
    for p in fit.layout.racks:
        x0, y0, x1, y1 = p.box
        h = (p.rack.rack_type.outer_height_mm or 2000) / 1000
        out.append({"origin": (x0 / 1000, y0 / 1000, 0.0), "width": (x1 - x0) / 1000,
                    "length": (y1 - y0) / 1000, "height": h,
                    "dictionary": {"name": p.facility_id, "kind": "rack",
                                   "row": p.group.name if p.group else "",
                                   "phase": p.tags[0] if p.tags else ""}})  # fmt: skip
    return out


def to_topologic(fit: Fit):
    """The test fit as a Topologic ``Cluster`` of cells, each with its dictionary (needs
    TopologicPy and its OpenCASCADE backend, installed separately; see #115)."""
    from topologicpy.Cell import Cell
    from topologicpy.Cluster import Cluster
    from topologicpy.Dictionary import Dictionary
    from topologicpy.Topology import Topology
    from topologicpy.Vertex import Vertex

    cells = []
    for c in topologic_cells(fit):
        cell = Cell.Prism(
            origin=Vertex.ByCoordinates(*c["origin"]),
            width=c["width"],
            length=c["length"],
            height=c["height"],
            placement="lowerleft",
        )
        d = Dictionary.ByKeysValues(list(c["dictionary"]), list(c["dictionary"].values()))
        cells.append(Topology.SetDictionary(cell, d))
    return Cluster.ByTopologies(cells)
