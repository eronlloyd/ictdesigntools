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
"""

from ..cabling.channels import Bulk, Channel, Equipment, Part
from ..copper.poe import BudgetResult
from ..draw.text import wrap
from ..spaces.racks import Rack, RackReport, check
from .elements import Box, Dot, Label, Line, SchematicError
from .power import Breaker, RackPDU
from .schematic import Schematic
from .telecom import Link, PatchPanel, Route, SpliceClosure, Switch

__all__ = ["from_rack_power", "from_poe", "from_channel"]

CHECKS = "checks"


def _flag(d: Schematic, text: str, at, align: str = "start", size_mm: float | None = None) -> None:
    """A problem the model found, in red on the checks layer."""
    d += Label(text, align=align, layer=CHECKS, style="check", size_mm=size_mm).at(at)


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
