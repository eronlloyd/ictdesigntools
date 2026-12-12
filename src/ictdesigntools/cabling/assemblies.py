"""Cable assemblies: a cable type and what is on each end, modeled as NetBox models cables.

An ``Assembly`` is a patch cord, a trunk or a breakout. Its ``profile`` follows NetBox 4.5's
cable profiles: the connectors on each end and the positions (lanes: a fiber, a pair) on each
connector, written ``single-1c12p`` (one 12-position connector each end), ``trunk-2c1p`` (two
single-position connectors each end, a duplex LC cord) or ``breakout-1c8p-8c1p`` (an MPO-8
fanned out to eight single-position connectors). ``polarity`` says which A lane meets which B
lane, by the TIA-568 connectivity types: ``A`` straight through, ``B`` reversed, ``C`` pairs
flipped. A duplex cord made A-to-B is type B (or C, the same for two lanes); an A-to-A cord is
type A. ``lanes()`` lists the map, so a path can be traced lane by lane through the cable, as
NetBox traces it.

Ends name a connector from ``data/connectors.toml`` with its polish and, for MPO and MMC, its
pins; breakouts carry their legs. ``spec`` gives the rows of a spec sheet and ``bom`` the lines
of a bill of materials; ``assembly_drawing`` draws it with the same connector components the
panels use. Generic assemblies come from ``data/assemblies.toml`` (``assemblies()``).

>>> cord = assembly("lc-lc-duplex-om4-2m")
>>> cord.profile.slug, cord.polarity, [(l.a, l.b) for l in cord.lanes()]
('trunk-2c1p', 'B', [((1, 1), (2, 1)), ((2, 1), (1, 1))])
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from typing import Literal, get_args

from ..data import rows
from ..draw import (
    INK,
    MUTED,
    Dim,
    Drawing,
    Polyline,
    Rect,
    Style,
    Text,
    Transform,
    Use,
    scale,
    translate,
    truncate,
)  # fmt: skip
from ..draw.route import s_curve
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict
from .connectors import connector, connector_component

# NetBox's cable types (dcim CableTypeChoices), the values a NetBox cable's ``type`` takes.
NETBOX_CABLE_TYPES = (
    "cat3", "cat5", "cat5e", "cat6", "cat6a", "cat7", "cat7a", "cat8", "mrj21-trunk",
    "dac-active", "dac-passive", "coaxial", "rg-6", "rg-8", "rg-11", "rg-59", "rg-62", "rg-213",
    "lmr-100", "lmr-200", "lmr-400", "mmf", "mmf-om1", "mmf-om2", "mmf-om3", "mmf-om4",
    "mmf-om5", "smf", "smf-os1", "smf-os2", "aoc", "power", "usb",
)  # fmt: skip
# NetBox's cable profiles (dcim CableProfileChoices, netbox/dcim/choices.py on main, NetBox 4.5
# and later): the values a NetBox cable's ``profile`` takes. ``Profile.netbox`` checks a slug.
NETBOX_CABLE_PROFILES = (
    "single-1c1p", "single-1c2p", "single-1c4p", "single-1c6p", "single-1c8p", "single-1c12p",
    "single-1c16p", "trunk-2c1p", "trunk-2c2p", "trunk-2c4p", "trunk-2c4p-shuffle",
    "trunk-2c6p", "trunk-2c8p", "trunk-2c12p", "trunk-3c8p", "trunk-3c12p", "trunk-4c1p",
    "trunk-4c2p", "trunk-4c4p", "trunk-4c4p-shuffle", "trunk-4c6p", "trunk-4c8p", "trunk-4c12p",
    "trunk-8c1p", "trunk-8c4p", "trunk-12c1p", "trunk-24c1p", "breakout-1c2p-2c1p",
    "breakout-1c4p-4c1p", "breakout-1c6p-6c1p", "breakout-1c8p-8c1p",
    "breakout-2c4p-8c1p-shuffle",
)  # fmt: skip
LENGTH_UNITS = {"km": 1000.0, "m": 1.0, "cm": 0.01, "mi": 1609.344, "ft": 0.3048, "in": 0.0254}
Polarity = Literal["A", "B", "C"]  # TIA-568 connectivity: straight, reversed, pairs flipped
Polish = Literal["", "pc", "upc", "apc"]  # "" for copper and coax
Pins = Literal["", "pinned", "unpinned"]  # MPO and MMC: pinned (male) or unpinned (female)
POLARITIES: tuple[Polarity, ...] = get_args(Polarity)
POLISHES: tuple[Polish, ...] = get_args(Polish)
PINS: tuple[Pins, ...] = get_args(Pins)

_PROFILE = re.compile(r"^(single|trunk|breakout)-(\d+)c(\d+)p(?:-(\d+)c(\d+)p)?(-shuffle)?$")


@dataclass(frozen=True, slots=True)
class Profile:
    """Connectors and positions on each end, as a NetBox cable profile."""

    a_connectors: int
    a_positions: int
    b_connectors: int
    b_positions: int

    def __post_init__(self):
        if min(self.a_connectors, self.a_positions, self.b_connectors, self.b_positions) < 1:
            raise ValueError("A cable profile needs at least one connector and position a side.")
        if self.lanes != self.b_connectors * self.b_positions:
            a = f"{self.a_connectors}C{self.a_positions}P"
            b = f"{self.b_connectors}C{self.b_positions}P"
            raise ValueError(f"{a} cannot meet {b}: the lanes differ.")

    @property
    def lanes(self) -> int:
        return self.a_connectors * self.a_positions

    @property
    def kind(self) -> str:
        if (self.a_connectors, self.a_positions) != (self.b_connectors, self.b_positions):
            return "breakout"
        return "single" if self.a_connectors == 1 else "trunk"

    @property
    def slug(self) -> str:
        a = f"{self.a_connectors}c{self.a_positions}p"
        if self.kind == "breakout":
            return f"breakout-{a}-{self.b_connectors}c{self.b_positions}p"
        return f"{self.kind}-{a}"

    @property
    def netbox(self) -> str | None:
        """The profile's slug when NetBox has that profile (``NETBOX_CABLE_PROFILES``), else
        None: NetBox has no single profile over 16 positions, nor a breakout of an MPO-12.

        >>> Profile(2, 1, 2, 1).netbox, Profile(1, 12, 12, 1).netbox
        ('trunk-2c1p', None)
        """
        return self.slug if self.slug in NETBOX_CABLE_PROFILES else None

    @classmethod
    def parse(cls, slug: str) -> Profile:
        """A profile from its NetBox slug. Shuffle profiles are not modeled yet: NetBox remaps
        their positions by its own tables, so they are refused rather than guessed."""
        m = _PROFILE.match(slug)
        if not m:
            raise ValueError(f"“{slug}” is not a NetBox cable profile (single-1c12p, "
                             "trunk-2c1p, breakout-1c8p-8c1p).")  # fmt: skip
        kind, ac, ap, bc, bp, shuffle = m.groups()
        if shuffle:
            raise ValueError(f"Shuffle profiles such as “{slug}” are not modeled yet.")
        if (kind == "breakout") != (bc is not None):
            raise ValueError(f"“{slug}”: a breakout names both ends, a single or trunk one.")
        p = cls(int(ac), int(ap), int(bc or ac), int(bp or ap))
        if p.kind != kind:
            raise ValueError(f"“{slug}” is a {p.kind} profile by its counts.")
        return p


@dataclass(frozen=True, slots=True)
class Lane:
    """One lane of a cable: (connector, position) on end A, and where it lands on end B."""

    a: tuple[int, int]
    b: tuple[int, int]


@dataclass(frozen=True, slots=True)
class End:
    connector: str  # a slug of data/connectors.toml
    polish: Polish = ""  # pc, upc, apc ("" for copper and coax)
    pins: Pins = ""  # MPO and MMC: pinned (male) or unpinned (female)

    def __post_init__(self):
        connector(self.connector)  # known
        if self.polish not in POLISHES:
            raise ValueError(f"Polish must be one of {', '.join(p for p in POLISHES if p)}.")
        if self.pins not in PINS:
            raise ValueError("Pins must be pinned or unpinned.")

    def label(self, positions: int = 0) -> str:
        """The plug, its polish and pins: ``LC/UPC``, ``MPO-8/APC/pinned`` (a multi-fiber
        connector given its positions)."""
        c = connector(self.connector)
        name = re.split(r"[ -]", c.name)[0]
        if positions and c.positions > 2:
            name += f"-{positions}"
        extra = [self.polish.upper()] if self.polish else []
        return "/".join([name, *extra, *([self.pins] if self.pins else [])])


@dataclass(frozen=True, slots=True)
class Legs:
    """A breakout's legs: where the cable fans out, how long each leg is, and the stagger
    between successive legs (0 for even legs)."""

    leg_length_m: float
    stagger_m: float = 0.0

    def __post_init__(self):
        if self.leg_length_m <= 0 or self.stagger_m < 0:
            raise ValueError("Legs need a positive length and a stagger of 0 or more.")


@dataclass(frozen=True, slots=True)
class Assembly:
    """A cable assembly, with NetBox's cable field names where NetBox has them (``type``,
    ``length``, ``length_unit``, ``label``, ``color``, ``profile``)."""

    name: str
    type: str  # a NetBox cable type
    profile: Profile
    a: End
    b: End
    length: float
    length_unit: str = "m"
    polarity: Polarity = "A"
    legs: Legs | None = None  # breakouts: on end B
    label: str = ""
    color: str = ""  # hex, as NetBox stores it, without the #
    cable: str = ""  # a key of cables.CABLE_TYPES, for OD, weight and bend radius
    part_number: str = ""
    slug: str = ""
    source: str = ""
    problems: tuple[str, ...] = field(default=(), compare=False)

    def __post_init__(self):
        # the name is filled in after this runs when built from a part number
        who = self.name or self.part_number or "Assembly"
        if self.type not in NETBOX_CABLE_TYPES:
            raise ValueError(f"{who}: “{self.type}” is not a NetBox cable type.")
        if self.length <= 0 or self.length_unit not in LENGTH_UNITS:
            raise ValueError(f"{who}: length must be positive, in "
                             f"{', '.join(LENGTH_UNITS)}.")  # fmt: skip
        if self.polarity not in POLARITIES:
            raise ValueError(f"{who}: polarity is type A, B or C (TIA-568).")
        if self.polarity == "C" and self.profile.lanes % 2:
            raise ValueError(f"{who}: type C flips pairs, so it needs an even lane count.")
        if (self.legs is not None) != (self.profile.kind == "breakout"):
            raise ValueError(f"{who}: legs go with a breakout profile, and only there.")
        for side, end, positions in (("A", self.a, self.profile.a_positions),
                                     ("B", self.b, self.profile.b_positions)):  # fmt: skip
            c = connector(end.connector)
            # Fixed connectors carry their own positions (an LC is one fiber, an SN two);
            # multi-fiber ones (MPO, MMC) come in several counts.
            if c.positions <= 2 and c.positions != positions:
                raise ValueError(f"{who}: an {c.name} on end {side} has {c.positions} "
                                 f"position(s), not the profile's {positions}.")  # fmt: skip

    def end_label(self, side: str) -> str:
        """``A`` or ``B``: how many of which plug, as ``8 × LC/UPC``."""
        p = self.profile
        end, n, positions = ((self.a, p.a_connectors, p.a_positions) if side == "A"
                             else (self.b, p.b_connectors, p.b_positions))  # fmt: skip
        return f"{n} × {end.label(positions)}"

    @property
    def length_m(self) -> float:
        return self.length * LENGTH_UNITS[self.length_unit]

    def lanes(self) -> list[Lane]:
        """Each lane from end A to end B, by the profile and the polarity: lanes are counted
        connector by connector, position by position, on both ends; type A keeps the count,
        type B reverses it, type C swaps each pair."""
        p = self.profile
        n = p.lanes

        def at(k: int, positions: int) -> tuple[int, int]:
            return k // positions + 1, k % positions + 1

        out = []
        for k in range(n):
            j = {"A": k, "B": n - 1 - k, "C": k ^ 1}[self.polarity]
            out.append(Lane(at(k, p.a_positions), at(j, p.b_positions)))
        return out

    def to_dict(self) -> dict:
        """The assembly as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesigntools.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Assembly:
        """The assembly from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


def _assembly(r: dict) -> Assembly:
    legs = r.get("legs")
    return Assembly(
        name=r["name"], type=r["type"], profile=Profile.parse(r["profile"]),
        a=End(**r["a"]), b=End(**r["b"]), length=r["length"],
        length_unit=r.get("length_unit", "m"), polarity=r.get("polarity", "A"),
        legs=Legs(**legs) if legs else None, label=r.get("label", ""),
        color=r.get("color", ""), cable=r.get("cable", ""),
        part_number=r.get("part_number", ""), slug=r["slug"], source=r["source"],
    )  # fmt: skip


@cache
def assemblies() -> dict[str, Assembly]:
    """The generic assemblies in ``data/assemblies.toml``, by slug."""
    return {r["slug"]: _assembly(r) for r in rows("assemblies", "assembly")}


def assembly(slug: str) -> Assembly:
    try:
        return assemblies()[slug]
    except KeyError:
        raise ValueError(f"Unknown assembly “{slug}”.") from None


def spec(asm: Assembly) -> list[tuple[str, str]]:
    """The rows of a spec sheet, as (field, value)."""
    p = asm.profile
    out = [
        ("Name", asm.name),
        ("Cable type", asm.type),
        ("Profile", f"{p.slug} ({p.lanes} lanes)"),
        ("End A", asm.end_label("A")),
        ("End B", asm.end_label("B")),
        ("Length", f"{asm.length:g} {asm.length_unit}"),
        ("Polarity", f"Type {asm.polarity} (TIA-568)"),
    ]
    if asm.legs:
        stagger = f", staggered {asm.legs.stagger_m:g} m" if asm.legs.stagger_m else ""
        out.append(("Legs", f"{asm.legs.leg_length_m:g} m{stagger}"))
    for name, v in (("Label", asm.label), ("Color", asm.color),
                    ("Part number", asm.part_number)):  # fmt: skip
        if v:
            out.append((name, v))
    return out


BOM_HEADER = ("Quantity", "Assembly", "Cable type", "Profile", "End A", "End B", "Length",
              "Part number")  # fmt: skip


def bom(items: list[Assembly]) -> list[tuple]:
    """Bill of materials lines: one per distinct assembly, with its count (see ``BOM_HEADER``)."""
    counts = Counter(items)
    return [
        (n, a.name, a.type, a.profile.slug, a.end_label("A"), a.end_label("B"),
         f"{a.length:g} {a.length_unit}", a.part_number)
        for a, n in counts.items()
    ]  # fmt: skip


# --- drawing -----------------------------------------------------------------------------------

BOOT_MM, BODY_MM = 18.0, 14.0
CABLE_MM = 120.0  # drawn length of the cable, not to scale
LEG_MM = 46.0
BEND_MM = 14.0  # where a cord curves into its neighbor at a split


def assembly_drawing(asm: Assembly, detail: str = "detailed") -> Drawing:
    """The assembly from the side, cable length not to scale: end A's connectors on the left,
    the cable, and end B's connectors (on legs from the breakout for a breakout) on the right,
    the length dimensioned, and the lane map under it.

    ``detail="detailed"`` draws each plug from ``parts.plugs`` at 1:1 (its housing in the
    TIA-568 color for the cable type and polish) with each end's mating face enlarged below,
    fiber positions numbered; ``"simple"`` draws plain bodies with the panel footprints. The
    cable takes its TIA-598 jacket color (``splices.jacket``); copper takes the assembly's
    ``color``, or gray."""
    if detail not in ("detailed", "simple"):
        raise ValueError("detail is detailed or simple.")
    from ..parts.plugs import PART_STYLES, plug, plug_face, plug_side, plugs, tone_for

    p = asm.profile
    detailed = detail == "detailed" and asm.a.connector in plugs() and asm.b.connector in plugs()
    if detailed:
        pa, pb = plug(asm.a.connector), plug(asm.b.connector)
        len_a, len_b = pa.body_mm + pa.boot_mm, pb.body_mm + pb.boot_mm
        pitch = max(pa.housing_h_mm, pb.housing_h_mm) + 6.0
        cord_a, cord_b = pa.cable_mm, pb.cable_mm  # the cable meets each boot at its size
    else:
        len_a = len_b = BODY_MM + BOOT_MM
        pitch = 16.0
        cord_a = cord_b = 2.2
    n = max(p.a_connectors, p.b_connectors)
    height = n * pitch
    from .splices import jacket

    # The TIA-598 jacket color for fiber; otherwise the assembly's own color, or gray.
    color = (jacket(asm.type) or ("", f"#{asm.color}" if asm.color else "#5f5e58"))[1]
    leg_w = cord_b if asm.legs else cord_a
    styles = {
        # Each cord in its color inside a thin dark outline, as channel drawings draw them.
        "cable-edge": Style(stroke="#5f5e58", width=cord_a),
        "cable": Style(stroke=color, width=max(cord_a - 0.5, cord_a * 0.6)),
        "leg-edge": Style(stroke="#5f5e58", width=leg_w),
        "leg": Style(stroke=color, width=max(leg_w - 0.5, leg_w * 0.6)),
        "boot": Style(fill="#d6d5cf", stroke=MUTED, width=0.35),
        "body": Style(fill="#f1f0ec", stroke=INK, width=0.35),
        "furcation": Style(fill="#3c3b37", stroke=INK, width=0.35),
        "label": Style(color=INK),
        "quiet": Style(color=MUTED),
        "port": Style(fill="#1d1c1a", stroke="#8f8e84", width=0.3),
        "port-core": Style(fill="#5f5e58"),
        **(PART_STYLES if detailed else {}),
    }
    lanes = asm.lanes()
    lane_rows = (len(lanes) + 3) // 4
    face_h = 46.0 if detailed else 0.0
    total_h = height + 34 + face_h + lane_rows * 5 + 10
    width = 2 * 22 + len_a + len_b + CABLE_MM + (LEG_MM if asm.legs else 0)
    d = Drawing(view=(-4, -14, width + 8, total_h + 14), units="mm", stroke=0.35, font=3.0,
                title=asm.name, desc=f"{p.slug}, type {asm.polarity}, {asm.length:g} "
                f"{asm.length_unit}. Cable length not to scale"
                f"{'; plugs 1:1, bodies schematic' if detailed else ''}.",
                styles=styles)  # fmt: skip
    d.add(Text(0, -8, truncate(asm.name, 4.0, width), 4.0, anchor="start", style="label"))
    mid = height / 2

    def simple(x: float, y: float, end: End, k: int, left: bool) -> None:
        """A connector: face, body and boot, pointing outwards."""
        face = connector_component(end.connector)
        c = connector(end.connector)
        scale_h = min(c.height_mm, pitch - 4)
        fx = x - 6 if left else x + 6
        d.add(Use(face, translate(fx, y), title=f"{end.label()} {k}"))
        # Face outwards, then body, then the boot towards the cable.
        body = x if left else x - BODY_MM
        boot = x + BODY_MM if left else x - BODY_MM - BOOT_MM
        d.add(Rect(body, y - scale_h / 2, BODY_MM, scale_h, rx=1, style="body"))
        d.add(Rect(boot, y - scale_h / 3, BOOT_MM, scale_h * 2 / 3, rx=2, style="boot"))
        d.add(Text(fx, y + pitch / 2 - 0.5, str(k), 2.4, style="quiet"))

    def fine(x: float, y: float, end: End, k: int, left: bool, positions: int) -> None:
        """A detailed plug at 1:1, its mating face at x, pointing outwards."""
        tone = tone_for(asm.type, end.polish)
        side = plug_side(end.connector, tone)
        t = translate(x, y) if left else translate(x, y) @ Transform.mirror_x()
        d.add(Use(side, t, title=f"{end.label(positions)} {k}"))
        lx = x - 4 if left else x + 4
        d.add(Text(lx, y + 1, str(k), 2.4, anchor="end" if left else "start", style="quiet"))

    xa = 22.0
    ea = xa + len_a  # where the cable leaves end A
    ys_a = [mid + (i - (p.a_connectors - 1) / 2) * pitch for i in range(p.a_connectors)]
    xb = ea + CABLE_MM + (LEG_MM if asm.legs else 0)  # where end B's boots start
    ys_b = [mid + (i - (p.b_connectors - 1) / 2) * pitch for i in range(p.b_connectors)]
    for i, y in enumerate(ys_a, 1):
        if detailed:
            fine(xa, y, asm.a, i, True, p.a_positions)
        else:
            simple(xa, y, asm.a, i, True)
    for i, y in enumerate(ys_b, 1):
        if detailed:
            fine(xb + len_b, y, asm.b, i, False, p.b_positions)
        else:
            simple(xb + len_b, y, asm.b, i, False)
    # The cable, joining the boots: a trunk bundles at each end, a breakout at its furcation.
    # A multi-cord trunk (a duplex zipcord) runs its cords apart for a third of the way, then
    # joins: split = 0.3 of the cable from each end, each cord curving in over BEND_MM.
    split = CABLE_MM * 0.3
    join_a, join_b = ea + split, (ea + CABLE_MM if asm.legs else xb - split)
    if p.a_connectors == 1:  # one plug: the cable runs straight out of its boot
        join_a = ea
    if p.b_connectors == 1:
        join_b = xb
    # Legs and bundled cords leave and arrive level, curving between, as they lie on a bench.
    leg = "leg" if asm.legs else "cable"
    runs: list[tuple[tuple, str]] = []  # (points, style): outlines first, then the color
    for y in ys_a if join_a > ea else ():
        bend = join_a - BEND_MM
        runs.append((((ea, y),) + tuple(s_curve((bend, y), (join_a, mid))), "cable"))
    runs.append((((join_a, mid), (join_b, mid)), "cable"))
    for y in ys_b if join_b < xb else ():
        if asm.legs:  # legs fan out from the furcation all the way to their plugs
            runs.append((tuple(s_curve((join_b, mid), (xb, y))), leg))
        else:
            bend = join_b + BEND_MM
            runs.append((tuple(s_curve((join_b, mid), (bend, y))) + ((xb, y),), leg))
    for suffix in ("-edge", ""):
        for pts, style in runs:
            d.add(Polyline(pts, style=style + suffix))
    if asm.legs:
        d.add(Rect(join_b - 7, mid - 2.6, 14, 5.2, rx=2.6, style="furcation", title="Furcation"))
        legs = f"Legs {asm.legs.leg_length_m:g} m"
        if asm.legs.stagger_m:
            legs += f", staggered {asm.legs.stagger_m:g} m"
        d.add(Text((join_b + xb) / 2, mid - height / 2 - 3, legs, 2.6, style="quiet"))
    d.add(Dim(xa, height + 6, xb + len_b, height + 6,
              f"{asm.length:g} {asm.length_unit}", -4))  # fmt: skip
    y = height + 18
    if detailed:
        # Each end's mating face, enlarged, key up, as seen looking into the plug.
        ends = ((xa + 10, asm.a, p.a_positions, "A", pa),
                (xb + len_b - 10, asm.b, p.b_positions, "B", pb))  # fmt: skip
        for x, end, positions, name, pl in ends:
            mag = min(3.0, (face_h - 8) / max(pl.housing_w_mm, pl.housing_h_mm + 1.6))
            face = plug_face(end.connector, positions if pl.ferrule == "mt" else 0,
                             end.pins, tone_for(asm.type, end.polish))  # fmt: skip
            d.add(Use(face, translate(x, y + face_h / 2 - 4) @ scale(mag),
                      title=f"End {name} face"))  # fmt: skip
            d.add(Text(x, y + face_h - 6, f"End {name} face ×{mag:.3g}", 2.4, style="quiet"))
        y += face_h
    d.add(Text(0, y, f"A: {asm.end_label('A')} · B: {asm.end_label('B')} · {p.slug} · "
               f"type {asm.polarity} · {asm.type}", 2.8,
               anchor="start", style="label"))  # fmt: skip
    # The lane map, four to a row: A connector.position → B connector.position.
    for k, lane in enumerate(lanes):
        r, c = divmod(k, 4)
        text = f"A{lane.a[0]}.{lane.a[1]} → B{lane.b[0]}.{lane.b[1]}"
        d.add(Text(c * (width / 4), y + 8 + r * 5, text, 2.6, anchor="start",
                   style="quiet"))  # fmt: skip
    return d


__all__ = [
    "BOM_HEADER", "LENGTH_UNITS", "NETBOX_CABLE_TYPES", "PINS", "POLARITIES", "POLISHES",
    "Assembly", "End", "Lane", "Legs", "Pins", "Polarity", "Polish", "Profile", "assemblies",
    "assembly", "assembly_drawing", "bom", "spec",
]  # fmt: skip
