"""Cables between ports, modeled as NetBox models them, and lane-by-lane tracing.

A ``Cable`` joins its A terminations to its B terminations (NetBox's ``a_terminations`` and
``b_terminations``): front or rear ports of devices, named by device and port. It carries
NetBox's cable fields (``type``, ``status``, ``label``, ``color``, ``length``,
``length_unit``) and, optionally, the ``Assembly`` it is built from, whose profile and
polarity say which lane on end A meets which lane on end B. A cable without an assembly joins
its terminations in order, position to position, as a plain cable does in NetBox. A port
with several positions can meet as many single-position ports: a duplex LC interface (one port,
positions 1 transmit and 2 receive) takes both plugs of a duplex cord, whose other end lands on
two simplex ports of a panel.

A ``Plant`` holds the devices (by name, each with its ``DeviceType`` and so its port templates
and front-to-rear port mappings) and the cables. ``check`` finds what NetBox would refuse or a
designer would want to know: unknown devices and ports, a port cabled twice, a connector that
does not fit the port, an assembly whose connector count or positions differ from the ports'.
``trace`` follows one lane from a port position through cables and through each device's port
mappings to where it ends, as NetBox's cable trace does; ``duplex`` traces a pair of lanes and
says whether they cross, as a TIA-568 duplex channel must (transmit meets receive).

>>> from ictdesigntools.spaces.racks import device_type
>>> from ictdesigntools.cabling.assemblies import assembly
>>> panel = device_type("fiber-enclosure-1u")  # 48 LC front, 4 MPO-12 rear
>>> plant = Plant({"P1": panel, "P2": panel})
>>> trunk = plant.connect([("P1", "rear", "MPO 1")], [("P2", "rear", "MPO 1")],
...                       assembly("mpo12-trunk-om4-15m"))
>>> [str(s) for s in plant.trace(Termination("P1", "front", "1"))]
['P1 front 1', 'P1 rear MPO 1.1', 'P2 rear MPO 1.12', 'P2 front 12']
>>> plant.problems()
[]
"""

from dataclasses import dataclass, field
from typing import Literal, get_args

from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict
from ..spaces.racks import DeviceType, PortTemplate, Rack
from .assemblies import LENGTH_UNITS, NETBOX_CABLE_TYPES, Assembly
from .connectors import connector

CableStatus = Literal["connected", "planned", "decommissioning"]  # NetBox LinkStatusChoices
Side = Literal["front", "rear"]
ConnectionProblemKind = Literal["unknown", "double", "connector", "positions", "count",
                                "polarity"]  # fmt: skip
CABLE_STATUSES: tuple[CableStatus, ...] = get_args(CableStatus)
SIDES: tuple[Side, ...] = get_args(Side)
OBJECT_TYPES = {"front": "dcim.frontport", "rear": "dcim.rearport"}


@dataclass(frozen=True, slots=True)
class Termination:
    """A port a cable ends on: a device, the port's side (``front`` or ``rear``) and its name.
    ``object_type`` gives NetBox's termination type."""

    device: str
    side: Side
    port: str

    def __post_init__(self):
        if self.side not in SIDES:
            raise ValueError(f"A port is on the front or the rear, not “{self.side}”.")

    @property
    def object_type(self) -> str:
        return OBJECT_TYPES[self.side]

    def __str__(self) -> str:
        return f"{self.device} {self.side} {self.port}"


@dataclass(frozen=True, slots=True)
class Step:
    """One point of a trace: a port and a position on it (1 for a single-position port)."""

    port: Termination
    position: int = 1
    cable: int | None = None  # the index of the cable that reached this point, if one did

    def __str__(self) -> str:
        return f"{self.port}.{self.position}" if self._multi else str(self.port)

    _multi: bool = field(default=False, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class Cable:
    """A cable between ports, with NetBox's cable field names."""

    a_terminations: tuple[Termination, ...]
    b_terminations: tuple[Termination, ...]
    assembly: Assembly | None = None
    type: str = ""  # a NetBox cable type; the assembly's when it has one
    status: CableStatus = "connected"
    label: str = ""
    color: str = ""
    length: float | None = None
    length_unit: str = "m"

    def __post_init__(self):
        if not self.a_terminations or not self.b_terminations:
            raise ValueError("A cable needs at least one termination on each end.")
        if set(self.a_terminations) & set(self.b_terminations):
            raise ValueError("A cable cannot end on the same port at both ends.")
        if self.status not in CABLE_STATUSES:
            raise ValueError(f"Cable status is one of {', '.join(CABLE_STATUSES)}.")
        if self.cable_type and self.cable_type not in NETBOX_CABLE_TYPES:
            raise ValueError(f"“{self.cable_type}” is not a NetBox cable type.")
        if self.length is not None and (self.length <= 0 or self.length_unit not in LENGTH_UNITS):
            raise ValueError(f"Length must be positive, in {', '.join(LENGTH_UNITS)}.")

    @property
    def cable_type(self) -> str:
        return self.type or (self.assembly.type if self.assembly else "")

    @property
    def cable_length(self) -> tuple[float, str] | None:
        """The length and its unit: the cable's own, else its assembly's."""
        if self.length is not None:
            return self.length, self.length_unit
        if self.assembly:
            return self.assembly.length, self.assembly.length_unit
        return None

    def to_netbox(self) -> dict:
        """The request body for NetBox's ``dcim/cables``: the A and B terminations, then the
        cable's fields, its assembly's where it has none of its own, and the cable
        ``profile`` when NetBox has it (``Profile.netbox``). Each termination names its
        ``object_type``, ``device`` and port ``name``, which a loader swaps for the port's
        ``object_id``, as a bulk import does. Color is hex without ``#``.

        >>> from ictdesigntools.cabling.assemblies import assembly
        >>> cord = Cable((Termination("SW1", "front", "1"),), (Termination("PP-A", "front", "1"),
        ...              Termination("PP-A", "front", "2")), assembly("lc-lc-duplex-om4-2m"))
        >>> data = cord.to_netbox()
        >>> data["b_terminations"][1]
        {'object_type': 'dcim.frontport', 'device': 'PP-A', 'name': '2'}
        >>> data["type"], data["profile"], data["length"], data["length_unit"]
        ('mmf-om4', 'trunk-2c1p', 2, 'm')
        """

        def ends(terms: tuple[Termination, ...]) -> list[dict]:
            return [{"object_type": t.object_type, "device": t.device, "name": t.port}
                    for t in terms]  # fmt: skip

        out: dict = {"a_terminations": ends(self.a_terminations),
                     "b_terminations": ends(self.b_terminations),
                     "status": self.status}  # fmt: skip
        asm = self.assembly
        if self.cable_type:
            out["type"] = self.cable_type
        if asm and asm.profile.netbox:
            out["profile"] = asm.profile.netbox
        label = self.label or (asm.label if asm else "")
        color = self.color or (asm.color if asm else "")
        if label:
            out["label"] = label
        if color:
            out["color"] = color.lstrip("#").lower()
        if self.cable_length:
            out["length"], out["length_unit"] = self.cable_length
        return out

    def to_dict(self) -> dict:
        """The cable and its assembly as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesigntools.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Cable:
        """The cable and its assembly from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


@dataclass(frozen=True, slots=True)
class Problem:
    kind: ConnectionProblemKind
    message: str
    cables: tuple[int, ...] = ()  # indexes into plant.cables


class Plant:
    """Devices by name and the cables between their ports."""

    def __init__(self, devices: dict[str, DeviceType], cables: list[Cable] | None = None):
        self.devices = dict(devices)
        self.cables: list[Cable] = list(cables or [])

    @classmethod
    def from_racks(cls, racks: list[Rack]) -> Plant:
        """The devices of some racks, by their labels, which must be unique (NetBox names
        devices uniquely within a site)."""
        devices: dict[str, DeviceType] = {}
        for rack in racks:
            for dev in rack.devices:
                if dev.label in devices:
                    raise ValueError(f"Two devices are named “{dev.label}”: name them apart.")
                devices[dev.label] = dev.device_type
        return cls(devices)

    def connect(self, a: list[tuple[str, Side, str]], b: list[tuple[str, Side, str]],
                assembly: Assembly | None = None, **fields) -> Cable:  # fmt: skip
        """Add a cable from (device, side, port) triples on each end; returns it."""
        cable = Cable(tuple(Termination(*t) for t in a), tuple(Termination(*t) for t in b),
                      assembly, **fields)  # fmt: skip
        self.cables.append(cable)
        return cable

    # --- ports ---------------------------------------------------------------------------------

    def template(self, t: Termination) -> PortTemplate | None:
        """The port template a termination names, or None when there is no such port."""
        dt = self.devices.get(t.device)
        if dt is None:
            return None
        for tpl in dt.front_ports if t.side == "front" else dt.rear_ports:
            if t.port in tpl.names():
                return tpl
        return None

    def positions(self, t: Termination) -> int:
        tpl = self.template(t)
        return tpl.positions if tpl else 1

    def slots(self, terms: tuple[Termination, ...]) -> list[tuple[Termination, int]]:
        """Every (port, position) of some terminations, in order: their lanes."""
        return [(t, k) for t in terms for k in range(1, self.positions(t) + 1)]

    def _flat(self, terms: tuple[Termination, ...], connectors: int, positions: int) -> bool:
        """Do these terminations take a plug end of ``connectors`` × ``positions`` lanes by
        their positions rather than one port a plug (a duplex interface on a duplex cord)?"""
        return len(terms) != connectors and len(self.slots(terms)) == connectors * positions

    # --- checks --------------------------------------------------------------------------------

    def problems(self) -> list[Problem]:
        """Everything wrong with the cabling, cable by cable, in order."""
        out: list[Problem] = []
        seen: dict[Termination, int] = {}
        for i, cable in enumerate(self.cables):
            for t in (*cable.a_terminations, *cable.b_terminations):
                if t in seen:
                    out.append(Problem("double", f"{t} is cabled twice (cables {seen[t] + 1} "
                                       f"and {i + 1}).", (seen[t], i)))  # fmt: skip
                else:
                    seen[t] = i
                if t.device not in self.devices:
                    out.append(Problem("unknown", f"Cable {i + 1}: no device “{t.device}”.", (i,)))
                elif self.template(t) is None:
                    out.append(Problem("unknown", f"Cable {i + 1}: {t.device} has no {t.side} "
                                       f"port “{t.port}”.", (i,)))  # fmt: skip
            out += self._fit(i, cable)
            ta, tb = cable.a_terminations, cable.b_terminations
            if (
                not cable.assembly
                and len(ta) != len(tb)
                and len(self.slots(ta)) != len(self.slots(tb))
            ):
                out.append(Problem("count", f"Cable {i + 1} has {len(cable.a_terminations)} A and "
                                   f"{len(cable.b_terminations)} B terminations: give it an "
                                   "assembly whose profile says how they meet.", (i,)))  # fmt: skip
        return out

    def _fit(self, i: int, cable: Cable) -> list[Problem]:
        """Does each end of the cable fit the ports it lands on?"""
        asm = cable.assembly
        out = []
        if asm is None:
            if len(cable.a_terminations) != len(cable.b_terminations):
                return out  # lanes in order across the ports; ``problems`` counts them
            for ta, tb in zip(cable.a_terminations, cable.b_terminations, strict=False):
                pa, pb = self.template(ta), self.template(tb)
                if pa and pb and pa.positions != pb.positions:
                    out.append(Problem("positions", f"Cable {i + 1}: {ta} has {pa.positions} "
                                       f"position(s), {tb} {pb.positions}.", (i,)))  # fmt: skip
            return out
        p = asm.profile
        for side, terms, end, n, positions in (
            ("A", cable.a_terminations, asm.a, p.a_connectors, p.a_positions),
            ("B", cable.b_terminations, asm.b, p.b_connectors, p.b_positions),
        ):
            flat = self._flat(terms, n, positions)
            if len(terms) != n and not flat:
                msg = f"{asm.name} has {n} connector(s) on end {side}, cabled to {len(terms)}"
                out.append(Problem("count", f"Cable {i + 1}: {msg} port(s).", (i,)))
            c = connector(end.connector)
            for t in terms:
                tpl = self.template(t)
                if tpl is None:
                    continue
                if not _fits(tpl, c.netbox_type, c.slug, end.polish):
                    out.append(Problem("connector", f"Cable {i + 1}: a {end.label(positions)} "
                                       f"plug does not fit {t} ({tpl.type}).", (i,)))  # fmt: skip
                elif tpl.positions != positions and not flat:
                    out.append(Problem("positions", f"Cable {i + 1}: {t} has {tpl.positions} "
                                       f"position(s), the plug {positions}.", (i,)))  # fmt: skip
        return out

    # --- tracing -------------------------------------------------------------------------------

    def lanes(self, i: int) -> dict[tuple[Termination, int], tuple[Termination, int]]:
        """Cable ``i``'s lanes both ways: (port, position) on one end to the same on the other.
        An assembly maps them by its profile and polarity; a plain cable joins its
        terminations in order, position to position. A port with several positions on an end
        of single-position plugs takes them in order: a duplex interface's positions 1 and 2
        meet a duplex cord's two plugs."""
        cable = self.cables[i]
        out = {}
        ta, tb = cable.a_terminations, cable.b_terminations
        if cable.assembly:
            p = cable.assembly.profile

            def end(terms, n, positions):
                if not self._flat(terms, n, positions):
                    return lambda c, k: (terms[c - 1], k) if c <= len(terms) else None
                slots = self.slots(terms)
                return lambda c, k: slots[(c - 1) * positions + k - 1]

            at = end(ta, p.a_connectors, p.a_positions)
            bt = end(tb, p.b_connectors, p.b_positions)
            for lane in cable.assembly.lanes():
                a, b = at(*lane.a), bt(*lane.b)
                if a and b:
                    out[a], out[b] = b, a
            return out
        if len(ta) != len(tb):
            for a, b in zip(self.slots(ta), self.slots(tb), strict=False):
                out[a], out[b] = b, a
            return out
        for ta, tb in zip(cable.a_terminations, cable.b_terminations, strict=False):
            for k in range(1, min(self.positions(ta), self.positions(tb)) + 1):
                out[(ta, k)], out[(tb, k)] = (tb, k), (ta, k)
        return out

    def _through(self, t: Termination, position: int) -> tuple[Termination, int] | None:
        """Through a device: a front port position to its rear port position, or back."""
        dt = self.devices.get(t.device)
        if dt is None:
            return None
        for m in dt.port_mappings:
            if t.side == "front" and (m.front_port, m.front_position) == (t.port, position):
                return Termination(t.device, "rear", m.rear_port), m.rear_position
            if t.side == "rear" and (m.rear_port, m.rear_position) == (t.port, position):
                return Termination(t.device, "front", m.front_port), m.front_position
        return None

    def trace(self, start: Termination, position: int = 1) -> list[Step]:
        """One lane from a port position to its far end: across each cable at the port, then
        through the device to the port on its other face, until a port has no cable or a
        device has no mapping. Each step is a (port, position); a step a cable reached
        carries that cable's index."""
        lanes = {}
        for i in range(len(self.cables)):
            lanes.update({k: (v, i) for k, v in self.lanes(i).items()})
        steps = [self._step(start, position, None)]
        here, seen = (start, position), {(start, position)}
        while True:
            # Leave this port by its cable, or through the device if the cable brought us here.
            if steps[-1].cable is None and here in lanes:
                (nxt, cable) = lanes[here]
            else:
                nxt, cable = self._through(*here), None
                if nxt is None:
                    break
            if nxt in seen:
                raise ValueError(f"The trace from {start} loops at {nxt[0]}.")
            seen.add(nxt)
            steps.append(self._step(*nxt, cable))
            here = nxt
            if cable is None and here not in lanes:
                break
        return steps

    def _step(self, t: Termination, position: int, cable: int | None) -> Step:
        return Step(t, position, cable, self.positions(t) > 1)

    def duplex(self, tx: Termination, rx: Termination, tx_position: int = 1,
               rx_position: int = 1) -> tuple[Step, Step, bool]:  # fmt: skip
        """Trace a duplex pair: where each lane ends, and whether they cross (the pair's first
        lane ending on the far pair's second, as TIA-568 needs so transmit meets receive).
        Crossing is judged by the far ends' order: port name, then position."""
        a, b = self.trace(tx, tx_position)[-1], self.trace(rx, rx_position)[-1]
        crossed = (_order(a), _order(b)) > (_order(b), _order(a))
        return a, b, crossed


def _order(s: Step) -> tuple:
    name = s.port.port
    digits = "".join(ch for ch in name if ch.isdigit())
    return (s.port.device, name.rstrip("0123456789"), int(digits or 0), s.position)


def _fits(tpl: PortTemplate, netbox_type: str, slug: str, polish: str) -> bool:
    """Does a plug of this NetBox type (and footprint, for ``other``) fit the port? NetBox's
    polished types (``lc-apc``, ``sc-upc``) must match the plug's polish when it has one."""
    if netbox_type == "other":
        return tpl.type == "other" and tpl.connector == slug
    if tpl.type == netbox_type:
        return True
    base, _, finish = tpl.type.rpartition("-")
    return base == netbox_type and (not polish or finish == polish)


__all__ = [
    "CABLE_STATUSES", "SIDES", "Cable", "CableStatus", "ConnectionProblemKind", "Plant", "Problem",
    "Side", "Step", "Termination",
]  # fmt: skip
