"""Single line diagrams drawn from the library's models, so the diagram and the calculation
cannot disagree.

Each builder lays the diagram out itself and returns a ``Schematic`` to save, restyle or add
to. It draws what the model already worked out, and checks nothing of its own: problems the
model found are written on the *checks* layer, in red, beside what they concern.

* ``from_rack_power``: a rack's power, from ``spaces.racks``: a branch breaker and rack PDU
  for each feed, a bus down each side, and every device with its planned draw, fed from
  each bus; the rack's total against its budget from ``racks.check``.
* ``from_poe``: a switch's PoE budget, from ``copper.poe.budget``: the switch with its
  budget and supply, and each powered device with its class and the power the PSE sends it
  over its cable, the cables routed around the devices in the way.
* ``from_channel``: a cabling channel, from ``cabling.channels``: its equipment, panels,
  splices and cables left to right, each cable drawn by its media and labeled with its
  length, and the channel's loss.
* ``from_bonding``: a building's TIA-607 bonding riser, from ``spaces.bonding``: each room
  on its floor with its busbar and what it bonds, the TBBs rising from the PBB, the BBCs
  between them and the TBC to the electrical service, sized by ``bonding.check``.
* ``from_backbone``: a building's backbone riser, from ``spaces.backbone``: each space with
  its cross-connect, the backbone cables between them by media, count, length and pathway,
  and each pathway's fill, checked by ``backbone.check``.
* ``from_topology``: a logical network, from ``network.topology``: each tier as a row of
  switches with its oversubscription, the links between them by speed and count, the
  fibers they light and the VLANs they carry, checked by ``topology.check``.
* ``from_fiber_runs``: a fiber schedule, from ``network.topology.fiber_runs``: the links,
  connectors, fibers lit, strands and trunks between each pair of racks, rows or rooms.
* ``from_plant``: a cross-connect map, from ``cabling.connections``: each room's racks and
  devices, every cable between them numbered and labeled with its ports, a cable schedule,
  and duplex circuits traced for polarity, checked by ``Plant.problems``.
"""

import itertools

from ..cabling.channels import Bulk, Channel, Equipment, Part
from ..cabling.connections import Plant
from ..copper.poe import BudgetResult
from ..draw.text import text_width, wrap
from ..network.topology import (
    FiberRun,
    NetLink,
    Topology,
    TopologyReport,
    fiber_runs,
    tier_rank,
)
from ..network.topology import check as check_topology
from ..spaces.backbone import BackboneReport, BuildingBackbone
from ..spaces.backbone import check as check_backbone
from ..spaces.bonding import BondingReport, Building
from ..spaces.bonding import check as check_bonding
from ..spaces.racks import Rack, RackReport, check
from .elements import Box, Dot, Label, Line, SchematicError
from .power import Breaker, RackPDU
from .schematic import Schematic
from .telecom import Link, PatchPanel, Room, Route, SpliceClosure, Switch, media_name

__all__ = ["from_rack_power", "from_poe", "from_channel", "from_bonding", "from_backbone",
           "from_topology", "from_fiber_runs", "from_plant"]  # fmt: skip

CHECKS = "checks"


def _flag(d: Schematic, text: str, at, align: str = "start", size_mm: float | None = None) -> None:
    """A problem the model found, in red on the checks layer."""
    d += Label(text, align=align, layer=CHECKS, style="check", size_mm=size_mm).at(at)


class _Marks:
    """Problems numbered in red where they are, and listed in full below the drawing."""

    def __init__(self, d: Schematic):
        self.d, self.numbered = d, []

    def add(self, at, problems, align: str = "end") -> None:
        if not problems:
            return
        marks = []
        for p in problems:  # a problem met again keeps its number
            if p.message not in self.numbered:
                self.numbered.append(p.message)
            marks.append(str(self.numbered.index(p.message) + 1))
        _flag(self.d, f"({', '.join(marks)})", at, align)

    def list(self, at) -> None:
        x, y = at
        for n, message in enumerate(self.numbered, 1):
            for line in wrap(f"{n}. {message}", self.d.ctx.font_mm, 160.0):
                _flag(self.d, line, (x, y))
                y += 4


def _is_pdu(device) -> bool:
    dt = device.device_type
    return "pdu" in (dt.slug or "").lower() or "pdu" in dt.model.lower()


# --- rack power ---------------------------------------------------------------------------------


def from_rack_power(rack: Rack, feeds: tuple[str, ...] = ("A", "B"), *, circuit: str = "30 A",
                    panels: tuple[str, ...] = (), report: RackReport | None = None,
                    pitch_mm: float = 14.0) -> Schematic:  # fmt: skip
    """A rack's power single line: for each feed (one or two), a branch breaker from its
    panel and a rack PDU, with a bus down the rack; every device with a planned draw, top of
    the rack first, fed from each bus; and the rack's planned draw against its budget.

    Parameters
    ----------
    rack : spaces.racks.Rack
        The rack. Devices whose type is a PDU become the feeds' PDUs (named by them, in
        order); the rest with a planned draw are the loads.
    feeds : tuple of str
        The feeds' names: ``("A", "B")`` for dual-corded loads, ``("A",)`` for one.
    circuit : str
        The branch circuit's rating, as its breakers are labeled.
    panels : tuple of str, optional
        The panel each feed's breaker is in, by feed; by default ``PP-<feed>``.
    report : spaces.racks.RackReport, optional
        The rack's check, if already made; else ``racks.check(rack)``.
    pitch_mm : float
        The space between loads, top to bottom.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> from ictdesigntools.spaces.racks import Device, Rack, device_type, rack_type
    >>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01", power_budget_w=5000)
    >>> rack.devices.append(Device(device_type("server-1u"), 10, name="srv-01"))
    >>> d = from_rack_power(rack)
    >>> sorted(e.id for e in d.elements if e.id)
    ['pdu-A', 'pdu-B', 'srv-01']
    """
    if not 1 <= len(feeds) <= 2:
        raise SchematicError("A rack has one feed or two (A and B).")
    report = report or check(rack)
    pdus = [dev for dev in rack.devices if _is_pdu(dev)]
    loads = sorted((dev for dev in rack.devices if not _is_pdu(dev) and dev.device_type.draw_w),
                   key=lambda dev: -(dev.top))  # fmt: skip
    d = Schematic(f"{rack.label} power single line")
    width = 110.0 if len(feeds) == 2 else 70.0
    xs = (0.0, width) if len(feeds) == 2 else (0.0,)
    top = len(loads) * pitch_mm + 10
    buses = []
    for i, (feed, x) in enumerate(zip(feeds, xs, strict=True)):
        panel = panels[i] if i < len(panels) else f"PP-{feed}"
        name = pdus[i].label if i < len(pdus) else f"PDU-{rack.label}-{feed}"
        d += Breaker().down().at((x, -40)).length(14).label(f"{panel}\n{circuit}")
        d += RackPDU(name, id=f"pdu-{feed}", feed=feed)
        d += Line().length(6)
        start = d.here
        d += Line().length(top)
        buses.append((start, d.here))
    mid = width / 2 if len(feeds) == 2 else 40.0
    for k, dev in enumerate(loads):
        y = buses[0][0][1] + 10 + k * pitch_mm
        box = d.add(Box(f"{dev.label}\n{dev.device_type.draw_w:g} W", w_mm=40,
                        id=dev.label, draw_w=dev.device_type.draw_w).right()
                    .at((mid - 20, y)))  # fmt: skip
        d += Line().left().at(box.west).tox(xs[0])
        d += Dot()
        if len(feeds) == 2:
            d += Line().right().at(box.east).tox(xs[1])
            d += Dot()
    bottom = buses[0][1][1]
    budget = f" of {report.power_budget_w:g} W budget" if report.power_budget_w else ""
    d += Label(f"{rack.label}: planned {report.allocated_w:g} W{budget}, "
               f"{len(loads)} loads").at((mid, bottom + 6))  # fmt: skip
    y = bottom + 11
    for p in report.problems:
        if p.kind == "power":
            _flag(d, p.message, (mid, y), "middle")
            y += 4
    return d


# --- PoE ----------------------------------------------------------------------------------------


def from_poe(result: BudgetResult, *, media: str = "cat6a", columns: int = 6,
             pitch_mm: float = 36.0) -> Schematic:  # fmt: skip
    """A switch's PoE single line: the switch, its budget and what its supply draws, and each
    powered device below it with its class, the power the PSE sends it and its cable's
    length. Devices sit in rows of ``columns``, each with its own home run in ``media``:
    straight down to the first row, and down the gap beside the devices above to the rows
    below. Ports that fail, or that the switch would deny for want of budget, are flagged
    under their device.

    Examples
    --------
    >>> from ictdesigntools.copper.poe import Port, Switch, budget
    >>> ports = [Port("AP-1", pd_class=4), Port("CAM-1", pd_class=3)]
    >>> r = budget(Switch("SW-1", budget_w=60), ports)
    >>> d = from_poe(r)
    >>> [e.id for e in d.elements if e.id]
    ['SW-1', 'AP-1', 'CAM-1']
    """
    sw_ = result.switch
    n = len(result.ports)
    if columns < 1:
        raise SchematicError("columns must be at least 1.")
    cols = max(1, min(columns, n))
    rows = -(-n // cols) if n else 0
    box_w = pitch_mm - 8.0
    width = cols * pitch_mm
    d = Schematic(f"{sw_.name} PoE single line")
    pse = result.ports[0].pse.name if n else str(sw_.pse)
    sw = d.add(Switch(f"{sw_.name}\nPoE {sw_.budget_w:g} W, {pse}", w_mm=width, id=sw_.name,
                      budget_w=sw_.budget_w)
               .label(f"Demand {result.demand_w:g} W, headroom {result.headroom_w:g} W\n"
                      f"AC input {result.ac_input_w:g} W, {result.ups_va:g} VA", "right")
               .right().at((0, 0)))  # fmt: skip
    notes = {}
    for r in result.ports:
        msgs = list(r.failures) + (["Denied: over budget"] if r.port.name in result.denied
                                   else [])  # fmt: skip
        notes[r.port.name] = [ln for m in msgs for ln in wrap(m, d.ctx.font_mm * 0.8, pitch_mm - 2)]
    row_h = [24.0 + 3.0 * max((len(notes[result.ports[i].port.name])
                               for i in range(rr * cols, min(n, (rr + 1) * cols))), default=0)
             for rr in range(rows)]  # fmt: skip
    tops = [sw.south[1] + 16 + sum(row_h[:rr]) for rr in range(rows)]
    for i, r in enumerate(result.ports):
        row, col = divmod(i, cols)
        p = r.port
        cls = p.power_class.number
        cx = col * pitch_mm + pitch_mm / 2
        length = p.length_m + p.cord_m
        pd = d.add(Box(f"{p.name}\nClass {cls}, {r.pse_w:g} W\n{length:g} m", w_mm=box_w,
                       id=p.name, pd_class=cls, pse_w=r.pse_w, length_m=length)
                   .down().at((cx, tops[row])))  # fmt: skip
        if row == 0:
            d += Link(media).down().at((cx, sw.south[1])).toy(pd.north)
        else:  # down the gap to the right of the column, then across to the device
            gx = cx + box_w / 2 + 1.5 + 1.2 * (row - 1)
            jog = pd.north[1] - 4.0
            d.add(Route([(gx, sw.south[1]), (gx, jog), (cx, jog), pd.north], media))
        for k, line in enumerate(notes[p.name]):
            _flag(
                d, line, (pd.south[0], pd.south[1] + 2.5 + 3.0 * k), "middle", d.ctx.font_mm * 0.8
            )
    return d


# --- channels -----------------------------------------------------------------------------------

_PANEL_MEDIA = {"8p8c": "copper", "mpo": "mpo", "mmc": "mpo"}


def _panel_media(connector: str) -> str:
    return _PANEL_MEDIA.get(connector, "fiber")


def from_channel(ch: Channel, *, wavelength_nm: int = 1310, link_mm: float = 34.0) -> Schematic:
    """A channel's single line, left to right: equipment as switches, adapters and cassettes
    as patch panels (named by their panel), splices as closures, and each cord and cable as a
    link drawn by its media and labeled with its name and length; then the channel's loss at
    ``wavelength_nm`` (fiber) and any problems ``Channel.problems`` finds.

    Examples
    --------
    >>> from ictdesigntools.cabling.assemblies import assembly
    >>> from ictdesigntools.cabling.channels import Channel, Equipment, Part
    >>> cord = assembly("lc-lc-duplex-os2-3m")
    >>> ch = Channel((Equipment("SW-A", "lc", 2), cord, Part("lc-adapter", panel="1MC.AA01"),
    ...               cord, Equipment("SW-B", "lc", 2)), name="A to B")
    >>> [type(e).__name__ for e in from_channel(ch).elements][:4]
    ['Switch', 'Link', 'PatchPanel', 'Link']
    """
    d = Schematic(ch.name or "Channel")
    d.theta = 0.0
    for i, it in enumerate(ch.items):
        if isinstance(it, Equipment):
            d += Switch(it.name, id=f"item-{i}", connector=it.connector, ports=it.ports)
        elif isinstance(it, Part):
            j = it.join
            name = it.panel or it.label or j.name
            if j.splice:
                d += SpliceClosure(name, id=f"item-{i}", join=j.slug)
            elif j.kind == "splitter":
                d += Box(f"{name}\n1 × {j.b_ports}", id=f"item-{i}", join=j.slug)
            else:
                media = _panel_media(j.a if j.a not in ("fiber", "wire") else j.b)
                d += PatchPanel(name, ports=max(1, ch.count(i)), media=media, id=f"item-{i}",
                                join=j.slug)  # fmt: skip
        else:  # a cord (Assembly) or a cable (Bulk)
            length = it.length_m
            kind = "cable" if isinstance(it, Bulk) else "cord"
            text = it.name if f"{length:g} m" in it.name else f"{it.name}\n{length:g} m"
            link = Link(it.type, id=f"item-{i}", length_m=length, part=kind)
            d += link.right().length(link_mm).label(text)
    notes = []
    try:
        rows = ch.loss(wavelength_nm)
        if rows:
            notes.append(f"Loss at {wavelength_nm} nm: {sum(r.db for r in rows):.2f} dB")
    except ValueError, KeyError:
        pass
    x = d.elements[0].anchors["west"][0] if d.elements else 0.0
    y = max(e.placed.group.transform.f for e in d.elements) + 14 if d.elements else 0.0
    for k, text in enumerate(notes):
        d += Label(text, align="start").at((x, y + 4 * k))
    for k, p in enumerate(ch.problems()):
        _flag(d, p.message, (x, y + 4 * (len(notes) + k)))
    return d


# --- bonding --------------------------------------------------------------------------------------

ROOM_W, ROOM_H, FLOOR_MM, COL_MM = 84.0, 34.0, 50.0, 112.0
RISER_MM = ROOM_W - 6  # each TBB's riser, from its column's left edge


def _bonded_items(room) -> list[tuple[str, object, str]]:
    """What a room's busbar bonds, left to right: (what, element, bond conductor), with
    ``element`` None for what is there but not bonded."""
    from .telecom import BondingGrid, BuildingSteel

    items = []
    if room.panel:
        items.append(("panel", Box("ACEG", w_mm=11, h_mm=6), ""))
    if room.steel:
        items.append(("steel", BuildingSteel(), ""))
    if room.racks:
        items.append(("racks", Box(f"{room.racks} racks", w_mm=14, h_mm=6), "RBC"))
    if room.grid:
        items.append(("grid", BondingGrid("SBG", 12, 6), ""))
    return items


def from_bonding(building: Building, report: BondingReport | None = None) -> Schematic:
    """A building's TIA-607 bonding riser, from ``spaces.bonding``: each room on its floor
    with its busbar along the bottom and, above it, what the busbar bonds (the panelboard's
    ACEG, building steel, racks by their RBCs, a bonding grid); each TBB rising from the PBB
    through its rooms, labeled with the size it needs; the BBCs joining the TBBs' busbars;
    and the TBC from the PBB down to the electrical service's grounding electrode system.

    What the check found is numbered in red at the room or conductor it concerns and listed
    below the riser, on the *checks* layer. A bond the model says is missing is not drawn.

    Parameters
    ----------
    building : spaces.bonding.Building
        The building.
    report : spaces.bonding.BondingReport, optional
        Its check, if already made; else ``bonding.check(building)``.

    Returns
    -------
    Schematic

    Examples
    --------
    >>> from ictdesigntools.spaces.bonding import Backbone, BondedRoom, Building
    >>> b = Building("HQ", rooms=[BondedRoom("ER-1", 1, busbar="PBB"), BondedRoom("TR-2", 2)],
    ...              backbones=[Backbone("TBB-1", ("ER-1", "TR-2"), length_m=5)])
    >>> d = from_bonding(b)
    >>> sorted(e.id for e in d.elements if e.id)
    ['bus-ER-1', 'bus-TR-2', 'room-ER-1', 'room-TR-2', 'service', 'tbb-TBB-1']
    """
    from .power import Ground
    from .telecom import Bond, Busbar, Room

    report = report or check_bonding(building)
    pbb = building.pbb_room
    floors = sorted({r.floor for r in building.rooms})
    low = floors[0] if floors else 1
    top_y = {f: -(f - low) * FLOOR_MM for f in floors}  # each floor's rooms' top edge

    # Columns: one for each TBB, then one for each room on no TBB.
    column: dict[str, int] = {}
    for i, tbb in enumerate(building.backbones):
        for name in tbb.rooms:
            if pbb is None or name != pbb.name:
                column.setdefault(name, i)
    extra = len(building.backbones)
    for r in building.rooms:
        if r is not pbb and r.name not in column:
            column[r.name] = extra
            extra += 1
    ncols = max(extra, 1)

    d = Schematic(f"{building.name} telecommunications bonding riser")
    marks = _Marks(d)
    mark = marks.add

    bars: dict[str, Busbar] = {}
    for r in building.rooms:
        x = 0.0 if r is pbb else column[r.name] * COL_MM
        w = (ncols - 1) * COL_MM + ROOM_W if r is pbb else ROOM_W
        y = top_y[r.floor]
        d += Room(r.name, w, ROOM_H, kind=r.kind if r.kind in _space_kinds() else "",
                  id=f"room-{r.name}").anchor("nw").at((x, y))  # fmt: skip
        items = _bonded_items(r)
        if r.busbar:
            bar = Busbar(role=r.busbar, w_mm=w - 8, id=f"bus-{r.name}")
            bar._labels = [(f"{r.busbar} {r.name}", "bottom", 0.0)]
            d += bar.right().anchor("nw").at((x + 4, y + ROOM_H - 10))
            bars[r.name] = bar
        mark((x + w - 10, y + 4), report.about(r.name))
        bonded = {"panel": r.panel_bonded, "steel": r.steel_bonded, "grid": True,
                  "racks": r.racks_bonded is None or r.racks_bonded > 0}  # fmt: skip
        for k, (what, el, conductor) in enumerate(items):
            if isinstance(el, Box):
                el.anchor("center")
            d += el.at((x + 14 + k * 17, y + 15))
            if r.busbar and bonded[what]:
                d += Bond(conductor, size="#6").down().at(el.south).toy(bars[r.name].north)

    # TBBs: a riser at the right of each column, from the PBB up through its rooms, its
    # name and size written once, between the first two floors.
    for i, tbb in enumerate(building.backbones):
        x = i * COL_MM + RISER_MM
        rooms = [building.room(n) for n in tbb.rooms if n in bars]
        size = tbb.size or report.tbb_sizes[tbb.name]
        for k, (a, b) in enumerate(itertools.pairwise(rooms)):
            d += Bond("TBB", rated=False, id=f"tbb-{tbb.name}" if k == 0 else "").up().at(
                (x, bars[a.name].north[1])).toy(bars[b.name].south[1])  # fmt: skip
        if len(rooms) > 1:
            gap = top_y[rooms[1].floor] + ROOM_H + (FLOOR_MM - ROOM_H) / 2
            d += Label(f"{tbb.name}, {size}", align="start").at((x + 1.5, gap))
            mark((x - 1.5, gap), report.about(tbb.name))

    # BBCs: between the busbars of neighboring TBBs' rooms on each floor that has one.
    for f in building.bbc_floors:
        on_floor = sorted((r for r in building.rooms if r.floor == f and r.name in bars
                           and r is not pbb), key=lambda r: column[r.name])  # fmt: skip
        for a, b in itertools.pairwise(on_floor):
            d += Bond("BBC", size=building.bbc_size or report.bbc_size).right().at(
                bars[a.name].east).tox(bars[b.name].west)  # fmt: skip
    if report.about("BBC") and building.rooms:
        mark((ncols * COL_MM, top_y[floors[-1]] - 4), report.about("BBC"), "start")

    # TBC: from the PBB down to the service's grounding electrode system.
    if pbb is not None:
        bar = bars[pbb.name]
        service = Box(building.service, id="service")
        d += Bond("TBC", size=building.tbc_size or report.tbc_size).down().at(
            (bar.west[0] + 8, bar.south[1])).length(20)  # fmt: skip
        d += service.down()
        d += Line().down().at(service.south).length(4)
        d += Ground()
        mark((service.east[0] + 2, service.east[1]), report.about("TBC"), "start")

    # Floors, and the problems listed.
    for f in floors:
        d += Label(f"Floor {f}", align="end").at((-6, top_y[f] + ROOM_H / 2))
    y = (top_y[low] if floors else 0.0) + ROOM_H + 40
    mark((0.0, y - 6), report.about(building.name), "start")
    marks.list((0.0, y))
    return d


def _space_kinds() -> dict:
    from ..spaces.floor import SPACE_KINDS

    return SPACE_KINDS


# --- backbone -------------------------------------------------------------------------------------

BB_ROOM_W, BB_COL_MM, BB_LANE_MM, BB_TIE_MM = 70.0, 90.0, 3.0, 3.0


def _short_media(media: str) -> str:
    """A cable's media as a label writes it: OS2, OM4, Cat 6A."""
    kind, _, grade = media.partition("-")
    if kind in ("smf", "mmf"):
        return grade.upper() or kind.upper()
    if media.startswith("cat"):
        return f"Cat {media[3:].upper()}"
    return media


def from_backbone(building: BuildingBackbone, report: BackboneReport | None = None) -> Schematic:
    """A building's backbone riser, from ``spaces.backbone``: each space on its floor with its
    cross-connect, each riser pathway as a shaft beside them, and each backbone cable drawn
    by its media in its pathway, from the main cross-connect to the room it serves; below, a
    schedule of the cables (count, media, length, pathway, path) and each pathway's fill.

    What the check found is numbered in red at the cable, pathway or space it concerns and
    listed below, on the *checks* layer.

    Examples
    --------
    >>> from ictdesigntools.spaces.backbone import (BackboneCable, BackboneSpace,
    ...                                             BuildingBackbone)
    >>> b = BuildingBackbone("HQ", spaces=[BackboneSpace("ER-1", 1, kind="entrance-room"),
    ...                                    BackboneSpace("TR-2", 2)],
    ...                      cables=[BackboneCable("BB-2", "ER-1", "TR-2", "smf-os2", 24, 40)])
    >>> d = from_backbone(b)
    >>> sorted(e.id for e in d.elements if e.id)
    ['BB-2', 'xc-ER-1', 'xc-TR-2']
    """
    report = report or check_backbone(building)
    main = building.main_space
    floors = sorted({s.floor for s in building.spaces})
    low = floors[0] if floors else 1
    d = Schematic(f"{building.name} backbone riser")
    marks = _Marks(d)

    # Where each cable meets each of its spaces: a tie, one under another down the room.
    ties: dict[str, list[str]] = {s.name: [] for s in building.spaces}
    for c in building.cables:
        for end in (c.a, c.b):
            if end not in ties:
                raise KeyError(f"{c.name} ends at {end}, which is not in the building.")
            ties[end].append(c.name)
    height = {s.name: max(26.0, 12.0 + BB_TIE_MM * len(ties[s.name])) for s in building.spaces}
    pitch = max(height.values(), default=26.0) + 24.0
    top_y = {f: -(f - low) * pitch for f in floors}

    # Columns: spaces on a floor side by side; then, right of them, a shaft for each pathway
    # with a lane in it for each of its cables.
    room_at: dict[str, tuple[float, float]] = {}
    col: dict[int, int] = {}
    for s in building.spaces:
        k = col.get(s.floor, 0)
        col[s.floor] = k + 1
        room_at[s.name] = (k * BB_COL_MM, top_y[s.floor])
    known = {p.name for p in building.pathways}
    groups = [(p.name, [c for c in building.cables if c.pathways and c.pathways[0] == p.name])
              for p in building.pathways]  # fmt: skip
    groups.append(
        ("", [c for c in building.cables if not c.pathways or c.pathways[0] not in known])
    )
    x = max(col.values(), default=1) * BB_COL_MM - (BB_COL_MM - BB_ROOM_W) + 22
    lane: dict[str, float] = {}
    shafts = []
    for name, cables in groups:
        if not cables:
            continue
        w = BB_LANE_MM * len(cables) + 3
        shafts.append((name, cables, x, w))
        for k, c in enumerate(cables):
            lane[c.name] = x + 3 + BB_LANE_MM * k
        x += w + 10

    # Order each room's ties so that no cable crosses another's lane on its way in: at a
    # cable's lower end the farther lanes tie in lower, at its upper end higher.
    def lower(c, room: str) -> bool:
        other = c.b if room == c.a else c.a
        return room_at[room][1] >= room_at[other][1]

    by_name = {c.name: c for c in building.cables}
    for room, names in ties.items():
        names.sort(key=lambda n: lane[n] if lower(by_name[n], room) else -lane[n])

    for s in building.spaces:
        x, y = room_at[s.name]
        kind = s.kind if s.kind in _space_kinds() else ""
        d += Room(s.name, BB_ROOM_W, height[s.name], kind=kind).anchor("nw").at((x, y))
        fibers = any(c.family in ("smf", "mmf") for c in building.cables if s.name in (c.a, c.b))
        panel = PatchPanel("MC" if s is main else "HC", ports=12,
                           media="fiber" if fibers else "copper", id=f"xc-{s.name}")  # fmt: skip
        d += panel.right().anchor("center").at((x + 24, y + height[s.name] / 2 + 3))
        marks.add((x + BB_ROOM_W - 2, y + 4), report.about(s.name))
        if ties[s.name]:  # a bus at the room's edge gathers the cables into the panel
            bus_x = x + BB_ROOM_W - 6
            y0 = min(y + 9, panel.east[1])
            y1 = max(y + 9 + BB_TIE_MM * (len(ties[s.name]) - 1), panel.east[1])
            d += Line().down().at((bus_x, y0)).toy(y1)
            d += Line().right().at(panel.east).tox(bus_x)

    for name, cables, x, w in shafts:
        ys = [room_at[e][1] + 9 + BB_TIE_MM * ties[e].index(c.name)
              for c in cables for e in (c.a, c.b)]  # fmt: skip
        top, bottom = min(ys) - 6, max(ys) + 4
        if name:
            d += Room("", w, bottom - top).anchor("nw").at((x, top))
            fill = report.fills.get(name)
            d += Label(name, size_mm=2.2).at((x + w / 2, top - 5.5))
            if fill:
                d += Label(f"{fill.fill_pct:.0f}%", size_mm=2.0).at((x + w / 2, top - 2.5))
            marks.add((x + w / 2, top - 9), report.about(name), "middle")

    for c in building.cables:
        lx = lane[c.name]
        ends = []
        for e in (c.a, c.b):
            rx, ry = room_at[e]
            ends.append((rx + BB_ROOM_W - 6, ry + 9 + BB_TIE_MM * ties[e].index(c.name)))
        (xa, ya), (xb, yb) = sorted(ends, key=lambda p: -p[1])  # lower end first
        d += Link(c.media, id=c.name, conductors=c.count, length_m=c.length_m).right().at(
            (xa, ya)).tox(lx)  # fmt: skip
        d += Link(c.media).up().toy(yb)
        d += Link(c.media).left().tox(xb)
        d += Label(c.name, align="end", size_mm=1.8).at((lx - 1.5, yb - 1.2))
        marks.add((lx - 12, yb - 1.2), report.about(c.name))

    for f in floors:
        d += Label(f"Floor {f}", align="end").at((-6, top_y[f] + pitch / 2 - 12))

    # The schedule: each cable, then each pathway's fill.
    y = (top_y[low] if floors else 0.0) + height.get(main.name if main else "", 26.0) + 14
    for c in building.cables:
        unit = "f" if c.family in ("smf", "mmf") else " pr"
        cols = [c.name, f"{c.count}{unit} {_short_media(c.media)}", f"{c.length_m:g} m",
                ", ".join(c.pathways) or "–", f"path {c.path}" if c.path else ""]  # fmt: skip
        for cx, text in zip((0, 22, 50, 70, 92), cols, strict=True):
            if text:
                d += Label(text, align="start", size_mm=2.2).at((cx, y))
        y += 3.8
    y += 2
    for p in building.pathways:
        fill = report.fills.get(p.name)
        text = f"{p.name}: {p.conduit.upper()} {p.size}"
        if fill:
            text += f", {fill.fill_pct:.0f}% full of {fill.limit_pct:.0f}% allowed"
        d += Label(text, align="start", size_mm=2.2).at((0.0, y))
        y += 3.8
    marks.add((0.0, y), report.about(building.name), "start")
    marks.list((0.0, y + 6))
    return d


# --- logical network ------------------------------------------------------------------------------

NET_COL_MM, NET_ROW_MM, NET_SW_W, NET_SW_H = 48.0, 46.0, 38.0, 12.0


def _rate(gbps: float) -> str:
    """A capacity as a label writes it: ``40G``, ``12.8T``."""
    return f"{gbps / 1000:.4g}T" if gbps >= 10000 else f"{gbps:g}G"


def _fiber(link: NetLink) -> str:
    """The fibers a link lights, for its label: ``, 2,048 f``; nothing without an optic."""
    return f", {link.lit_fibers:,} f" if link.optic else ""


def _fiber_table(d: Schematic, runs, y: float, head: str, trunk_fibers: int = 144,
                 capitalize: bool = False) -> float:  # fmt: skip
    """Fiber runs as a table from ``y`` down: where, links, connectors, fibers lit, strands
    and trunks; returns the ``y`` under it."""
    heads = (head, "Links", "Connectors", "Fibers lit", "Strands", f"{trunk_fibers}f trunks")
    xs = (0, 44, 62, 84, 106, 126)
    for cx, text in zip(xs, heads, strict=True):
        d += Label(text, align="start", size_mm=2.2).at((cx, y))
    y += 4.5
    for r in runs:
        a = r.a.capitalize() if capitalize else r.a
        cols = (f"{a} to {r.b}" if r.a != r.b else f"Within {a}", f"{r.links:,}",
                f"{r.connectors:,}", f"{r.lit_fibers:,}", f"{r.strands:,}",
                f"{r.trunks(trunk_fibers):,}")  # fmt: skip
        for cx, text in zip(xs, cols, strict=True):
            d += Label(text, align="start", size_mm=2.0).at((cx, y))
        y += 3.6
    return y


def from_fiber_runs(runs, name: str = "Fiber runs", *, trunk_fibers: int = 144) -> Schematic:
    """A fiber schedule, from ``network.topology.fiber_runs``: each run between two places
    (racks, rows or rooms) with its links, the connectors at each end, the fibers lit, the
    strands they take, and the trunks of ``trunk_fibers`` that carry them; and the totals.

    >>> from ictdesigntools.network.topology import FiberRun
    >>> d = from_fiber_runs([FiberRun("R01", "NET", 32, 32, 256, 384)])
    >>> "3" in [getattr(e, "text", "") for e in d.elements]
    True
    """
    d = Schematic(name)
    y = _fiber_table(d, runs, 0.0, "Run", trunk_fibers)
    total = FiberRun("All runs", "", *(sum(getattr(r, f) for r in runs)
                     for f in ("links", "connectors", "lit_fibers", "strands")))  # fmt: skip
    trunks = sum(r.trunks(trunk_fibers) for r in runs)
    y += 1.5
    for cx, text in zip((0, 44, 62, 84, 106, 126),
                        ("Total", f"{total.links:,}", f"{total.connectors:,}",
                         f"{total.lit_fibers:,}", f"{total.strands:,}", f"{trunks:,}"),
                        strict=True):  # fmt: skip
        d += Label(text, align="start", size_mm=2.2).at((cx, y))
    return d


def _vlan_list(vlans) -> str:
    return "VLAN " + ", ".join(str(v) for v in vlans) if vlans else ""


def from_topology(topology: Topology, report: TopologyReport | None = None) -> Schematic:
    """A logical network diagram, from ``network.topology``: each tier as a row of switches,
    the core or spines at the top, each switch with its oversubscription, and the links
    between them labeled with their speed and count, and with the VLANs they allow where
    those differ from what the switch below carries; the VLANs each access switch carries
    under it, and below, the VLANs by name and subnet.

    What the check found is numbered in red at the switch or link it concerns and listed
    below, on the *checks* layer.

    Examples
    --------
    >>> from ictdesigntools.network.topology import Device, NetLink, Topology
    >>> t = Topology("Campus", devices=[Device("CORE-1", "core"),
    ...                                 Device("ACC-1", "access", access_ports=24)],
    ...              links=[NetLink("ACC-1", "CORE-1", gbps=10)])
    >>> d = from_topology(t)
    >>> sorted(e.id for e in d.elements if e.id)
    ['ACC-1', 'ACC-1-CORE-1', 'CORE-1']
    """
    t = topology
    report = report or check_topology(t)
    d = Schematic(f"{t.name} logical network")
    marks = _Marks(d)
    ranks = sorted({tier_rank(dev.tier) for dev in t.devices})
    rows = [[dev for dev in t.devices if tier_rank(dev.tier) == r] for r in ranks]

    # Order each row under the switches it uplinks to, so that few links cross.
    x_of: dict[str, float] = {}
    widest = max((len(row) for row in rows), default=0)
    for i, row in enumerate(rows):
        if i:

            def under(dev):
                xs = [x_of[t.upper(k)] for k in t.uplinks(dev.name) if t.upper(k) in x_of]
                return (sum(xs) / len(xs) if xs else 1e9, t.devices.index(dev))

            row.sort(key=under)
        left = (widest - len(row)) * NET_COL_MM / 2
        for k, dev in enumerate(row):
            x_of[dev.name] = left + k * NET_COL_MM
    y_of = {dev.name: i * NET_ROW_MM for i, row in enumerate(rows) for dev in row}

    for dev in t.devices:
        cap = report.capacity[dev.name]
        lines = [f"{dev.name} ×{dev.quantity}" if dev.quantity > 1 else dev.name]
        if dev.access_ports:
            lines.append(f"{dev.access_ports}×{dev.access_gbps:g}G ports")
        if cap.up_gbps and cap.down_gbps:
            lines.append(f"{cap.ratio:g}:1 ({_rate(cap.down_gbps)}/{_rate(cap.up_gbps)})")
        elif cap.up_gbps:
            lines.append(f"{_rate(cap.up_gbps)} to the fabric")
        kind = Box if dev.tier == "server" else Switch
        sw = kind("\n".join(lines), w_mm=NET_SW_W, h_mm=NET_SW_H, id=dev.name, tier=dev.tier)
        x, y = x_of[dev.name], y_of[dev.name]
        d += sw.anchor("nw").at((x, y))
        marks.add((x + NET_SW_W + 1, y + 2), report.about(dev.name), "start")
        if not any(t.upper(k) == dev.name for k in t.links if t._up(k)[1]):
            vlans = _vlan_list(report.carried.get(dev.name, ()))
            for j, line in enumerate(wrap(vlans, 2.0, NET_SW_W)):
                d += Label(line, size_mm=2.0).at((x + NET_SW_W / 2, y + NET_SW_H + 3.5 + 3 * j))

    # Where each link meets a switch: spread along its top (uplinks) or bottom (downlinks),
    # in the order of the switches at their other ends.
    ends: dict[tuple[str, str], list[NetLink]] = {}
    for k in t.links:
        low, is_up = t._up(k)
        if is_up:
            ends.setdefault((low, "top"), []).append(k)
            ends.setdefault((t.upper(k), "bottom"), []).append(k)

    def attach(dev: str, side: str, link: NetLink) -> tuple[float, float]:
        links = ends[(dev, side)]
        links.sort(key=lambda k: x_of[k.a if k.b == dev else k.b])
        n = links.index(link)
        x = x_of[dev] + NET_SW_W * (n + 1) / (len(links) + 1)
        return x, y_of[dev] + (0.0 if side == "top" else NET_SW_H)

    # Where every uplink from a row runs at one speed, the speed is written once, beside it.
    row_of = {dev.name: i for i, row in enumerate(rows) for dev in row}
    speeds: dict[int, set[str]] = {}
    for k in t.links:
        low, is_up = t._up(k)
        if is_up:
            speeds.setdefault(row_of[low], set()).add(k.speed)
    for i, found in speeds.items():
        optics = any(k.optic for k in t.links if t._up(k)[1] and row_of[t._up(k)[0]] == i)
        if len(found) == 1 and i and not optics:
            y = i * NET_ROW_MM - (NET_ROW_MM - NET_SW_H) / 2
            d += Label(f"{next(iter(found))} links", align="end", size_mm=2.2).at((-6, y))

    for k in t.links:
        low, is_up = t._up(k)
        # A link's VLANs are written only where they differ from what its lower end carries.
        differs = k.vlans is not None and set(k.vlans) != set(report.carried.get(low, ()))
        vlans = f", {_vlan_list(k.vlans)}" if differs else ""
        if is_up:
            (x0, y0), (x1, y1) = attach(low, "top", k), attach(t.upper(k), "bottom", k)
            d += Link(k.media, id=k.name, speed=k.speed, lag=k.lag or None).at((x0, y0)).to(
                (x1, y1))  # fmt: skip
            f = (0.16, 0.34)[ends[(low, "top")].index(k) % 2]  # neighbors' labels staggered
            at = (x0 + (x1 - x0) * f + 1.0, y0 + (y1 - y0) * f)
            uniform = len(speeds[row_of[low]]) == 1 and row_of[low] and not k.optic
            text = vlans[2:] if uniform else f"{k.speed}{_fiber(k)}{vlans}"
            if text:
                d += Label(text, align="start", size_mm=2.0).at(at)
            marks.add((at[0] - 2, at[1]), report.about(k.name))
        else:  # peers in a tier: side by side
            a, b = sorted((k.a, k.b), key=lambda n: x_of[n])
            y = y_of[a] + NET_SW_H / 2
            d += Link(k.media, id=k.name, speed=k.speed).right().at((x_of[a] + NET_SW_W, y)).tox(
                x_of[b])  # fmt: skip
            mid = (x_of[a] + NET_SW_W + x_of[b]) / 2
            d += Label(f"{k.speed}{_fiber(k)}{vlans}", size_mm=2.0).at((mid, y - 2))
            marks.add((mid, y + 4), report.about(k.name), "middle")

    for i in range(len(ranks)):
        names = sorted({dev.tier.capitalize() for dev in rows[i]})
        d += Label(" / ".join(names), align="end").at((-6, i * NET_ROW_MM + NET_SW_H / 2))

    # The VLANs, the fiber between tiers, and the problems listed.
    y = (len(rows) - 1) * NET_ROW_MM + NET_SW_H + 16 if rows else 0.0
    runs = fiber_runs(t, by=lambda dev: dev.tier)
    if runs:
        runs = [r if tier_rank(r.a) >= tier_rank(r.b) else
                FiberRun(r.b, r.a, r.links, r.connectors, r.lit_fibers, r.strands)
                for r in runs]  # fmt: skip
        y = _fiber_table(d, runs, y, "Between tiers", capitalize=True) + 4
    for v in sorted(t.vlans, key=lambda v: v.id):
        for cx, text in zip((0, 16, 56), (f"VLAN {v.id}", v.name, v.subnet), strict=True):
            if text:
                d += Label(text, align="start", size_mm=2.2).at((cx, y))
        y += 3.8
    marks.add((0.0, y), report.about(t.name), "start")
    marks.list((0.0, y + 6))
    return d


# --- cross-connect map ----------------------------------------------------------------------------

XC_DEV_W, XC_SIDE_MM, XC_GAP_MM, XC_TIE_MM = 56.0, 24.0, 7.0, 4.0
XC_LOOP_MM, XC_LANE_MM = 26.0, 3.0  # cables within a column loop out past their labels


def _ports(terms) -> str:
    """Terminations on one device as a label writes them: ``front 1–2``, ``rear MPO 1``."""
    side = terms[0].side
    names = [t.port for t in terms]
    if len(names) > 2 and all(n.isdigit() for n in names):
        nums = [int(n) for n in names]
        if nums == list(range(nums[0], nums[0] + len(nums))):
            return f"{side} {nums[0]}–{nums[-1]}"
    return f"{side} {', '.join(names)}"


def _ends(terms) -> str:
    by_device: dict[str, list] = {}
    for t in terms:
        by_device.setdefault(t.device, []).append(t)
    return "; ".join(f"{dev} {_ports(ts)}" for dev, ts in by_device.items())


def from_plant(plant: Plant, rooms: dict[str, list[Rack]] | None = None, *,
               circuits=(), name: str = "Cross-connect map") -> Schematic:  # fmt: skip
    """A cross-connect map, from ``cabling.connections``: each room as a column of its
    racks' devices, and every cable of the plant between them, drawn by its media, numbered
    and labeled at each end with the ports it lands on; below, a schedule of the cables
    (ends, assembly or type, length, status) and of the ``circuits`` asked for.

    ``rooms`` names the room each rack is in; devices in no rack go in a column of their own.
    ``circuits`` are duplex pairs to trace, each a pair of ``Termination``\\ s (transmit,
    receive): the schedule gives where each pair ends, and a pair that does not cross, so
    that transmit meets transmit, is a problem. What ``Plant.problems`` finds is numbered in
    red at the cables it concerns and listed below, on the *checks* layer.

    Examples
    --------
    >>> from ictdesigntools.cabling.assemblies import assembly
    >>> from ictdesigntools.cabling.connections import Plant
    >>> from ictdesigntools.spaces.racks import device_type
    >>> panel = device_type("fiber-enclosure-1u")
    >>> plant = Plant({"P1": panel, "P2": panel})
    >>> _ = plant.connect([("P1", "rear", "MPO 1")], [("P2", "rear", "MPO 1")],
    ...                   assembly("mpo12-trunk-om4-15m"))
    >>> d = from_plant(plant)
    >>> sorted(e.id for e in d.elements if e.id)
    ['C1', 'P1', 'P2']
    """
    from ..cabling.connections import Termination

    d = Schematic(name)
    marks = _Marks(d)
    rooms = rooms or {}
    cabled = {t.device for c in plant.cables for t in (*c.a_terminations, *c.b_terminations)}

    # Columns: each room's racks, their cabled devices in order; then what is in no rack.
    columns: list[tuple[str, list[tuple[str, list[str]]]]] = []
    placed: set[str] = set()
    for room, racks in rooms.items():
        groups = []
        for rack in racks:
            names = [dev.label for dev in rack.devices if dev.label in cabled]
            placed.update(names)
            if names:
                groups.append((rack.label, names))
        columns.append((room, groups))
    rest = [n for n in plant.devices if n in cabled and n not in placed]
    rest += sorted(cabled - set(plant.devices) - placed)
    if rest:
        columns.append(("" if not rooms else "Not in a room", [("", rest)]))
    col_of = {n: k for k, (_, groups) in enumerate(columns) for _, names in groups for n in names}

    # Which side of its device each cable end is on, and how many ends each side takes.
    def side(here: str, there: str) -> str:
        return "west" if col_of.get(there, 0) < col_of.get(here, 0) else "east"

    ends: dict[tuple[str, str], list[int]] = {}
    for i, c in enumerate(plant.cables):
        a, b = c.a_terminations[0].device, c.b_terminations[0].device
        ends.setdefault((a, side(a, b)), []).append(i)
        ends.setdefault((b, side(b, a)), []).append(i)

    def height(dev: str) -> float:
        n = max(len(ends.get((dev, "east"), [])), len(ends.get((dev, "west"), [])))
        return max(10.0, 4.0 + XC_TIE_MM * n)

    # Each room is wide enough for the labels at its west side, and at its east side for the
    # lanes of the cables that stay in it.
    within = [0] * len(columns)
    for c in plant.cables:
        a, b = c.a_terminations[0].device, c.b_terminations[0].device
        if a in col_of and col_of.get(a) == col_of.get(b):
            within[col_of[a]] += 1
    edges, x0 = [], 0.0
    for k in range(len(columns)):
        w = XC_SIDE_MM + XC_DEV_W + XC_LOOP_MM + XC_LANE_MM * within[k] + 4
        edges.append((x0, x0 + w))
        x0 += w + 40

    box: dict[str, tuple[float, float, float]] = {}  # x, y, h
    bottom = 0.0
    for k, (room, groups) in enumerate(columns):
        x0 = edges[k][0]
        y = 8.0
        for rack, names in groups:
            if rack:
                d += Label(rack, align="start", size_mm=2.2).at((x0 + XC_SIDE_MM, y + 2))
                y += 5
            for n in names:
                h = height(n)
                box[n] = (x0 + XC_SIDE_MM, y, h)
                y += h + XC_GAP_MM
            y += 2
        if room:
            d += Room(room, edges[k][1] - x0, y - XC_GAP_MM + 2).anchor("nw").at(
                (x0, 0.0))  # fmt: skip
        bottom = max(bottom, y)
    for n, (x, y, h) in box.items():
        dt = plant.devices.get(n)
        role = dt.role.slug if dt and dt.role else ""
        passive = bool(dt and dt.port_mappings)
        text = n if dt is None else f"{n}\n{dt.model}"
        if passive or role == "patching":
            media = "fiber" if any(p.type in ("lc", "sc", "mpo", "sn") for p in dt.front_ports) \
                else "copper"  # fmt: skip
            el = PatchPanel(text, ports=12, media=media, id=n, w_mm=XC_DEV_W, h_mm=h)
        elif role == "network" or (dt and "switch" in dt.model.lower()):
            el = Switch(text, w_mm=XC_DEV_W, h_mm=h, id=n)
        else:
            el = Box(text, w_mm=XC_DEV_W, h_mm=h, id=n)
        d += el.anchor("nw").at((x, y))

    # Each cable: from its A end to its B end, ends spread down the side in the order of the
    # device at the other end, numbered and labeled with its ports.
    def attach(dev: str, s: str, i: int) -> tuple[float, float]:
        x, y, h = box[dev]
        order = ends[(dev, s)]
        k = order.index(i)
        return (x + XC_DEV_W if s == "east" else x), y + (h - XC_TIE_MM * (len(order) - 1)) / 2 \
            + XC_TIE_MM * k  # fmt: skip

    def far(dev: str, i: int) -> float:
        c = plant.cables[i]
        other = c.b_terminations[0].device if c.a_terminations[0].device == dev \
            else c.a_terminations[0].device  # fmt: skip
        return box[other][1] if other in box else 0.0

    for (dev, _), order in ends.items():
        order.sort(key=lambda i, dev=dev: (far(dev, i), i))
    by_cable: dict[int, list] = {}
    for p in plant.problems():
        for i in p.cables:
            by_cable.setdefault(i, []).append(p)
    lanes: dict[int, int] = {}
    for i, c in enumerate(plant.cables):
        a, b = c.a_terminations[0].device, c.b_terminations[0].device
        if a not in box or b not in box:
            continue
        sa, sb = side(a, b), side(b, a)
        pa, pb = attach(a, sa, i), attach(b, sb, i)
        media, cid = c.cable_type, f"C{i + 1}"
        if col_of.get(a) == col_of.get(b):  # out past the labels, along a lane, and back
            k = lanes[col_of[a]] = lanes.get(col_of[a], -1) + 1
            lane_x = pa[0] + XC_LOOP_MM + XC_LANE_MM * k
            d += Link(media, id=cid, cable=i + 1).right().at(pa).tox(lane_x)
            d += Link(media).down().toy(pb[1]) if pb[1] > pa[1] else Link(media).up().toy(pb[1])
            d += Link(media).left().tox(pb[0])
        else:  # straight out of each room, and routed between

            def out(dev, s, p):
                left, right = edges[col_of[dev]]
                return (right + 3 if s == "east" else left - 3), p[1]

            ea, eb = out(a, sa, pa), out(b, sb, pb)
            d += Link(media, id=cid, cable=i + 1).at(pa).to(ea)
            try:
                d.route(ea, eb, media)
            except SchematicError:
                d += Link(media).at(ea).to(eb)
            d += Link(media).at(eb).to(pb)
        for (dev, s, (px, py), terms) in ((a, sa, pa, c.a_terminations),
                                          (b, sb, pb, c.b_terminations)):  # fmt: skip
            here = [t for t in terms if t.device == dev]
            text = f"C{i + 1} {_ports(here)}"
            east = s == "east"
            d += Label(text, align="start" if east else "end", size_mm=1.8).at(
                (px + (1.2 if east else -1.2), py - 0.9))  # fmt: skip
            if dev == a:  # what is wrong with the cable, beside its A end's label
                gap = 2.4 + text_width(text, 1.8)
                marks.add((px + (gap if east else -gap), py - 0.9), by_cable.get(i, []),
                          "start" if east else "end")  # fmt: skip

    # The schedule: each cable, then each circuit traced end to end.
    y = bottom + 10
    heads = ("Cable", "A end", "B end", "Assembly or type", "Length", "Status")
    xs = (0, 12, 62, 112, 162, 178)
    for cx, text in zip(xs, heads, strict=True):
        d += Label(text, align="start", size_mm=2.2).at((cx, y))
    y += 4.5
    for i, c in enumerate(plant.cables):
        length = c.cable_length
        cols = (f"C{i + 1}", _ends(c.a_terminations), _ends(c.b_terminations),
                c.assembly.name if c.assembly else media_name(c.cable_type),
                f"{length[0]:g} {length[1]}" if length else "", c.status)  # fmt: skip
        for cx, text in zip(xs, cols, strict=True):
            if text:
                d += Label(text, align="start", size_mm=2.0).at((cx, y))
        y += 3.6
    if circuits:
        y += 3
        d += Label("Circuits, traced", align="start", size_mm=2.2).at((0.0, y))
        y += 4.5
    for tx, rx in circuits:
        tx, rx = (t if isinstance(t, Termination) else Termination(*t) for t in (tx, rx))
        far_tx, far_rx, crossed = plant.duplex(tx, rx)
        text = (f"{tx.device} {tx.side} {tx.port}/{rx.port} to {far_tx}/{far_rx.port.port}"
                if far_tx.port.device == far_rx.port.device
                else f"{tx}/{rx.port} to {far_tx} and {far_rx}")  # fmt: skip
        text += ", crossed" if crossed else ", not crossed"
        d += Label(text, align="start", size_mm=2.0).at((0.0, y))
        if not crossed:
            message = (f"{tx}/{rx.port} does not cross: transmit meets transmit at "
                       f"{far_tx.port.device}.")  # fmt: skip
            marks.add((-2.0, y), [_Note(message)])
        y += 3.6
    unflagged = [p for p in plant.problems() if not p.cables]
    marks.add((0.0, y + 2), unflagged, "start")
    marks.list((0.0, y + 8))
    return d


class _Note:
    """A problem a builder finds itself, for ``_Marks``."""

    def __init__(self, message: str):
        self.message = message
