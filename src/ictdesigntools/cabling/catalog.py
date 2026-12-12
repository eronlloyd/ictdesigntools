"""Catalogs of cable assemblies and channel kits, generated from code.

A catalog starts as a list of SKUs, one row each, in TOML or CSV. A row is either a part
number or the fields that make one: the connectors on each end, their polish and pins, the cable
type, the fiber count, the length, the polarity and, for a breakout, the legs. ``read`` builds
an ``Assembly`` from each row and checks it (``check``): an APC end on multimode fiber, a polish
on a copper plug or an MPO without pins is refused with the row it came from, never guessed.
Channel kits (``[[kit]]``) list their items by part number or join slug and get a loss budget.

Part numbers encode every field and parse back (``part_number``, ``from_part_number``)::

    2LCU-2LCU-OS2-3M-B            duplex LC/UPC cord, OS2, 3 m, type B
    MPO12PF-MPO12PF-OM4-15M-B     MPO-12/PC unpinned trunk, OM4, 15 m, type B
    MPO8AM-8LCU-OS2-5M-A-L0.5     MPO-8/APC pinned to 8 × LC/UPC, 0.5 m legs

An end is ``[count]CODE[positions][polish][pins]``: the count of plugs when more than one; the
connector code; the positions of a multi-fiber (MT) plug; ``U`` UPC, ``A`` APC, ``P`` PC; ``M``
pinned (male), ``F`` unpinned (female). Then the cable type (``OS2``, ``OM4``, ``C6A``), the
length and unit, the TIA-568 polarity type and, for a breakout, ``L`` leg length in meters with
an optional ``S`` stagger.

``spec_sheet`` draws one page per SKU: the assembly drawing, its specification and performance,
and a title block; ``kit_sheet`` does the same for a channel kit. ``write`` puts a whole
catalog in a folder: an index (CSV and HTML), an SVG per sheet and, with reportlab installed,
one multi-page PDF.

>>> asm = from_part_number("2LCU-2LCU-OS2-3M-B")
>>> asm.profile.slug, asm.type, asm.length_m, asm.polarity
('trunk-2c1p', 'smf-os2', 3.0, 'B')
>>> part_number(asm)
'2LCU-2LCU-OS2-3M-B'
>>> cat = read('''
... [[sku]]
... part_number = "2LCU-2LCU-OM4-2M-B"
... [[sku]]
... a = "lc"
... b = "lc"
... a_polish = "apc"
... b_polish = "upc"
... type = "mmf-om4"
... fibers = 2
... length = 1
... ''')
>>> [a.part_number for a in cat.assemblies], [p.message for p in cat.problems]
(['2LCU-2LCU-OM4-2M-B'], ['End A: APC is for single-mode fiber, not mmf-om4.'])
"""

import csv
import html
import io
import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..draw import INK, MUTED, Drawing, Group, Line, Rect, Style, Text, scale, translate
from ..draw.svg import svg_file
from ..draw.text import truncate, wrap
from ..optical import components, media
from ..parts.joins import joins
from ..parts.plugs import plugs, tone_for
from .assemblies import (
    NETBOX_CABLE_TYPES,
    POLARITIES,
    Assembly,
    End,
    Legs,
    Pins,
    Polish,
    Profile,
    assemblies,
    assembly_drawing,
    spec,
)
from .cables import CABLE_TYPES
from .channels import Channel, Part, channel_drawing
from .connectors import connector
from .splices import jacket

# Connector codes in part numbers, longest first so that parsing tries them in order.
CODES = {"8p8c": "RJ45", "mpo": "MPO", "mmc": "MMC", "lc": "LC", "sc": "SC", "sn": "SN",
         "f": "F"}  # fmt: skip
_SLUGS = {v: k for k, v in CODES.items()}
_POLISH: dict[Polish, str] = {"upc": "U", "apc": "A", "pc": "P", "": ""}
_PINS: dict[Pins, str] = {"pinned": "M", "unpinned": "F", "": ""}
_END = re.compile(r"^(\d+)?(RJ45|MPO|MMC|LC|SC|SN|F)(\d+)?([UAP])?([MF])?$")
_LENGTH = re.compile(r"^(\d+(?:\.\d+)?)(KM|CM|MI|FT|IN|M)$")
_LEGS = re.compile(r"^L(\d+(?:\.\d+)?)(?:S(\d+(?:\.\d+)?))?$")
# TIA-568 connector housing colors, by parts.plugs tone.
HOUSING_COLORS = {"smf-upc": "Blue", "smf-apc": "Green", "mmf": "Beige", "mmf-om3": "Aqua",
                   "mmf-om4": "Aqua", "mmf-om5": "Lime green", "copper": "Clear"}  # fmt: skip


def media_code(cable_type: str) -> str:
    """A NetBox cable type's code in a part number: ``smf-os2`` OS2, ``mmf-om4`` OM4, ``smf``
    SM, ``mmf`` MM, ``cat6a`` C6A, anything else its letters and digits."""
    t = cable_type
    if t in ("smf", "mmf"):
        return t[0].upper() + "M"
    if t.startswith(("smf-", "mmf-")):
        return t[4:].upper()
    if t.startswith("cat"):
        return "C" + t[3:].upper()
    return re.sub(r"[^A-Z0-9]", "", t.upper())


_MEDIA = {media_code(t): t for t in NETBOX_CABLE_TYPES}


def _is_fiber(slug: str) -> bool:
    return slug in plugs() and plugs()[slug].ferrule in ("round", "mt")


def _is_mt(slug: str) -> bool:
    return slug in plugs() and plugs()[slug].ferrule == "mt"


def _num(v: float) -> str:
    return f"{v:g}"


def _end_code(end: End, count: int, positions: int) -> str:
    code = CODES.get(end.connector)
    if code is None:
        raise ValueError(f"“{end.connector}” has no part-number code.")
    n = str(count) if count > 1 else ""
    pos = str(positions) if _is_mt(end.connector) else ""
    return f"{n}{code}{pos}{_POLISH[end.polish]}{_PINS[end.pins]}"


def part_number(asm: Assembly) -> str:
    """The part number that encodes the assembly (see the module docs)."""
    p = asm.profile
    parts = [
        _end_code(asm.a, p.a_connectors, p.a_positions),
        _end_code(asm.b, p.b_connectors, p.b_positions),
        media_code(asm.type),
        f"{_num(asm.length)}{asm.length_unit.upper()}",
        asm.polarity,
    ]
    if asm.legs:
        stagger = f"S{_num(asm.legs.stagger_m)}" if asm.legs.stagger_m else ""
        parts.append(f"L{_num(asm.legs.leg_length_m)}{stagger}")
    return "-".join(parts)


def _parse_end(token: str, pn: str) -> tuple[End, int, int]:
    m = _END.match(token)
    if not m:
        raise ValueError(f"{pn}: “{token}” is not an end ([count]CODE[positions][U|A|P][M|F]).")
    count, code, positions, polish, pins = m.groups()
    slug = _SLUGS[code]
    if positions and not _is_mt(slug):
        raise ValueError(f"{pn}: only a multi-fiber plug takes a position count, not {code}.")
    rev_polish = {v: k for k, v in _POLISH.items()}
    rev_pins = {v: k for k, v in _PINS.items()}
    end = End(slug, rev_polish[polish or ""], rev_pins[pins or ""])
    n = int(count or 1)
    per = int(positions) if positions else connector(slug).positions
    return end, n, per


def _name(asm: Assembly) -> str:
    """A description from the fields: ``LC/UPC–LC/UPC duplex cord, OS2, 3 m``."""
    p = asm.profile
    a, b = asm.a.label(p.a_positions), asm.b.label(p.b_positions)
    kind = "breakout" if p.kind == "breakout" else "trunk" if p.lanes >= 8 else "cord"
    if p.a_connectors == p.b_connectors:
        ends = f"{a}–{b}" + (" duplex" if p.a_connectors == 2 else "")
    else:
        na = f"{p.a_connectors} × " if p.a_connectors > 1 else ""
        nb = f"{p.b_connectors} × " if p.b_connectors > 1 else ""
        ends = f"{na}{a} to {nb}{b}"
    return f"{ends} {kind}, {media_code(asm.type)}, {_num(asm.length)} {asm.length_unit}"


def from_part_number(pn: str, **extra) -> Assembly:
    """The assembly a part number describes. ``extra`` sets the fields a part number does not
    carry: ``name`` (generated when left out), ``label``, ``color``, ``cable``."""
    tokens = pn.strip().upper().split("-")
    if len(tokens) not in (5, 6):
        raise ValueError(f"{pn}: a part number is END-END-MEDIA-LENGTH-POLARITY[-LEGS].")
    (a, na, pa), (b, nb, pb) = _parse_end(tokens[0], pn), _parse_end(tokens[1], pn)
    if tokens[2] not in _MEDIA:
        raise ValueError(f"{pn}: “{tokens[2]}” is not a cable type code (OS2, OM4, C6A, ...).")
    m = _LENGTH.match(tokens[3])
    if not m:
        raise ValueError(f"{pn}: “{tokens[3]}” is not a length (3M, 1.5M, 10FT).")
    if tokens[4] not in POLARITIES:
        raise ValueError(f"{pn}: polarity is A, B or C.")
    legs = None
    if len(tokens) == 6:
        lm = _LEGS.match(tokens[5])
        if not lm:
            raise ValueError(f"{pn}: “{tokens[5]}” is not legs (L0.5, L0.5S0.1).")
        legs = Legs(float(lm.group(1)), float(lm.group(2) or 0))
    asm = Assembly(
        name=extra.get("name", ""), part_number=pn.strip().upper(),  # for any error's subject
        type=_MEDIA[tokens[2]], profile=Profile(na, pa, nb, pb), a=a, b=b,
        length=_number(m.group(1)), length_unit=m.group(2).lower(), polarity=tokens[4],
        legs=legs, label=extra.get("label", ""), color=extra.get("color", ""),
        cable=extra.get("cable", ""),
    )  # fmt: skip
    return replace(asm, name=extra.get("name") or _name(asm), part_number=part_number(asm))


def _number(text: str) -> float | int:
    v = float(text)
    return int(v) if v.is_integer() else v


def check(asm: Assembly) -> list[str]:
    """What is wrong with an assembly that its own checks let through: a fiber cable with a
    copper plug or no polish, an APC end on multimode, a copper plug with a polish, an MPO or
    MMC without pins (or pins on any other plug), and twisted pair past the 100 m channel."""
    out = []
    fiber = asm.type.startswith(("smf", "mmf"))
    for side, end in (("A", asm.a), ("B", asm.b)):
        c = connector(end.connector)
        if fiber and not _is_fiber(end.connector):
            out.append(f"End {side}: {c.name} is not a fiber connector, for {asm.type}.")
            continue
        if not fiber and _is_fiber(end.connector):
            out.append(f"End {side}: {c.name} is a fiber connector, not for {asm.type}.")
            continue
        if fiber and not end.polish:
            out.append(f"End {side}: a fiber end needs a polish (PC, UPC or APC).")
        if not fiber and end.polish:
            out.append(f"End {side}: a copper plug has no polish.")
        if end.polish == "apc" and asm.type.startswith("mmf"):
            out.append(f"End {side}: APC is for single-mode fiber, not {asm.type}.")
        if _is_mt(end.connector) and not end.pins:
            out.append(f"End {side}: an {c.name.split()[0]} plug is pinned or unpinned.")
        if end.pins and not _is_mt(end.connector):
            out.append(f"End {side}: only MPO and MMC plugs have pins.")
    if asm.type.startswith("cat") and asm.length_m > 100:
        out.append("Twisted pair is limited to a 100 m channel (TIA-568.2).")
    return out


@dataclass(frozen=True, slots=True)
class Problem:
    """A row that could not become a catalog entry, and why."""

    row: int  # from 1, in its table
    sku: str  # its part number or what identifies it
    message: str
    table: str = "sku"  # the table the row is in: ``sku`` or ``kit``


@dataclass(frozen=True, slots=True)
class Kit:
    """A channel kit: its assemblies and joins in order, sold under one part number."""

    name: str
    part_number: str
    channel: Channel
    wavelengths_nm: tuple[int, ...] = ()  # empty: by the fiber, see ``wavelengths_for``

    def __post_init__(self):
        if not self.wavelengths_nm:
            object.__setattr__(self, "wavelengths_nm", wavelengths_for(self.channel))


def wavelengths_for(ch: Channel) -> tuple[int, ...]:
    """The wavelengths a channel is budgeted at by default: 850 and 1300 nm when it carries
    multimode fiber, else 1310 and 1550 nm (the ANSI/TIA-568.3 tabulated wavelengths)."""
    types = [getattr(it, "type", "") or "" for it in ch.items]
    return (850, 1300) if any(t.startswith("mmf") for t in types) else (1310, 1550)


@dataclass
class Catalog:
    title: str = "Cable assembly catalog"
    company: str = ""
    revision: str = "A"
    date: str = ""
    assemblies: list[Assembly] = field(default_factory=list)
    kits: list[Kit] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)


def _from_fields(r: dict) -> Assembly:
    """An assembly from a row's fields (see ``read``)."""
    polish = r.get("polish", "")
    a = End(r["a"], r.get("a_polish", polish), r.get("a_pins", r.get("pins", "")))
    b = End(r["b"], r.get("b_polish", polish), r.get("b_pins", r.get("pins", "")))
    lanes = int(r.get("fibers") or r.get("lanes") or 1)

    def side(end: End, count) -> tuple[int, int]:
        c = connector(end.connector)
        if not _is_mt(end.connector):
            if lanes % c.positions:
                raise ValueError(f"{lanes} fibers do not divide into {c.name} plugs.")
            return lanes // c.positions, c.positions
        n = int(count or 1)
        if lanes % n:
            raise ValueError(f"{lanes} fibers do not divide into {n} plugs.")
        return n, lanes // n

    na, pa = side(a, r.get("a_count"))
    nb, pb = side(b, r.get("b_count"))
    leg = r.get("leg_length_m")
    asm = Assembly(
        name="", type=r["type"], profile=Profile(na, pa, nb, pb), a=a, b=b,
        length=_number(str(r["length"])), length_unit=r.get("length_unit") or "m",
        polarity=r.get("polarity") or ("B" if lanes == 2 else "A"),
        legs=Legs(float(leg), float(r.get("stagger_m") or 0)) if leg else None,
        label=r.get("label", ""), color=r.get("color", ""), cable=r.get("cable", ""),
    )  # fmt: skip
    return asm


def _assembly_of(r: dict) -> Assembly:
    extra = {k: r[k] for k in ("name", "label", "color", "cable") if r.get(k)}
    if r.get("part_number"):
        return from_part_number(r["part_number"], **extra)
    asm = _from_fields({k: v for k, v in r.items() if v not in ("", None)})
    return replace(asm, name=extra.get("name") or _name(asm), part_number=part_number(asm))


def _rows(text: str, fmt: str) -> tuple[dict, list[dict], list[dict]]:
    if fmt == "toml":
        data = tomllib.loads(text)
        return data.get("catalog", {}), data.get("sku", []), data.get("kit", [])
    if fmt == "csv":
        return {}, list(csv.DictReader(io.StringIO(text.strip()))), []
    raise ValueError("format is toml or csv.")


def read(text: str, format: str = "toml", catalog: Catalog | None = None) -> Catalog:
    """A catalog from TOML (``[catalog]`` with title, company, revision, date; ``[[sku]]``
    rows; ``[[kit]]`` rows) or CSV (SKU rows, one per line, the fields as columns).

    A SKU row is a ``part_number``, or the fields: ``a`` and ``b`` (connector slugs),
    ``polish`` (or ``a_polish``, ``b_polish``), ``pins`` (or ``a_pins``, ``b_pins``), ``type``
    (a NetBox cable type), ``fibers``, ``a_count`` and ``b_count`` (multi-fiber plugs on each
    end, default 1), ``length``, ``length_unit`` (default m), ``polarity`` (default B for two
    fibers, else A), ``leg_length_m`` and ``stagger_m`` for a breakout; and ``name``, ``label``,
    ``color``, ``cable`` in either case. A kit row has ``name``, ``part_number``, ``items`` (part
    numbers, assembly slugs or join slugs, in order) and ``wavelengths_nm`` (default 850 and
    1300 nm for multimode, else 1310 and 1550 nm).

    Rows that fail become ``problems``; the rest are kept, duplicates once."""
    head, skus, kits = _rows(text, format)
    cat = catalog or Catalog()
    for k in ("title", "company", "revision", "date"):
        if k in head:
            setattr(cat, k, str(head[k]))
    seen = {a.part_number for a in cat.assemblies}
    for i, r in enumerate(skus, 1):
        sku = r.get("part_number") or r.get("name") or f"row {i}"
        try:
            asm = _assembly_of(r)
        except (ValueError, KeyError) as e:
            msg = f"Missing field {e}." if isinstance(e, KeyError) else str(e)
            cat.problems.append(Problem(i, sku, msg))
            continue
        found = check(asm)
        cat.problems += [Problem(i, asm.part_number, m) for m in found]
        if not found and asm.part_number not in seen:
            seen.add(asm.part_number)
            cat.assemblies.append(asm)
    for i, r in enumerate(kits, 1):
        try:
            kit = _kit(r, cat)
        except (ValueError, KeyError) as e:
            msg = f"Missing field {e}." if isinstance(e, KeyError) else str(e)
            cat.problems.append(Problem(i, r.get("part_number", f"kit {i}"), msg, "kit"))
            continue
        found = [p.message for p in kit.channel.problems()]
        cat.problems += [Problem(i, kit.part_number, m, "kit") for m in found]
        if not found:
            cat.kits.append(kit)
    return cat


def channel(items, name: str = "", catalog: Catalog | None = None) -> Channel:
    """A channel from its items in order, each a part number (from ``catalog`` first, else
    parsed and checked), a generic assembly slug or a join slug (``lc-adapter``)."""
    known = {a.part_number: a for a in catalog.assemblies} if catalog else {}
    out = []
    for ref in items:
        if ref in known:
            out.append(known[ref])
        elif ref in assemblies():
            out.append(assemblies()[ref])
        elif ref in joins():
            out.append(Part(ref))
        else:
            asm = from_part_number(ref)  # raises ValueError when it is none of these
            found = check(asm)
            if found:
                raise ValueError(f"{ref}: {found[0]}")
            out.append(asm)
    return Channel(tuple(out), name=name)


def _kit(r: dict, cat: Catalog) -> Kit:
    if not r.get("part_number"):
        raise ValueError("A kit needs a part number.")
    waves = tuple(int(w) for w in r.get("wavelengths_nm", ()))
    return Kit(r["name"], r["part_number"], channel(r["items"], r["name"], cat), waves)


# --- performance -------------------------------------------------------------------------------


def _family(cable_type: str) -> str:
    return "smf" if cable_type.startswith("smf") else "mmf"


def performance(asm: Assembly, grade: str = "", rl_grade: str = "") -> list[tuple[str, str]]:
    """Performance and identification rows for a spec sheet: insertion and return loss by
    connector grade (IEC 61753-1; by default C for single-mode, Cm for multimode, and return
    loss grade 1 for APC, 2 for single-mode PC and UPC, 2m for multimode), the cabled fiber
    attenuation it is budgeted with (TIA-568.3), the TIA-598 jacket and TIA-568 housing
    colors, and the cable's diameter and bend radius when ``cable`` names one."""
    out = []
    if asm.type.startswith(("smf", "mmf")):
        sm = asm.type.startswith("smf")
        g = components.grade(grade or ("C" if sm else "Cm"))
        out.append(
            (
                "Insertion loss, per mated pair",
                f"≤ {g.max_db:.2f} dB, mean ≤ {g.mean_db:.2f} dB (grade {g.grade})",
            )
        )
        for side, end in (("A", asm.a), ("B", asm.b)):
            rg = rl_grade or ("1" if end.polish == "apc" else "2" if sm else "2m")
            out.append(
                (
                    f"Return loss, end {side}",
                    f"≥ {components.return_loss_grade(rg).min_db:g} dB (grade {rg})",
                )
            )
        waves = (1310, 1550) if sm else (850, 1300)
        att = [media.cabling_attenuation_db_per_km(_family(asm.type), w) for w in waves]
        if att[0] == att[1]:
            text = f"{att[0]:g} dB/km at {waves[0]} and {waves[1]} nm"
        else:
            text = f"{att[0]:g} / {att[1]:g} dB/km at {waves[0]} / {waves[1]} nm"
        out.append(("Cable attenuation", text))
        j = jacket(asm.type)
        if j:
            out.append(("Jacket color", j[0]))
        tones = {tone_for(asm.type, e.polish) for e in (asm.a, asm.b)}
        out.append(("Connector housing", " / ".join(HOUSING_COLORS[t] for t in sorted(tones))))
    if asm.cable in CABLE_TYPES:
        c = CABLE_TYPES[asm.cable]
        out.append(("Cable diameter", f"{c.od_mm:g} mm"))
        if c.min_bend_radius_mm:
            out.append(("Bend radius, under load", f"{c.min_bend_radius_mm:g} mm"))
    return out


# --- sheets ------------------------------------------------------------------------------------

PAGES = {"Letter": (279.4, 215.9), "A4": (297.0, 210.0)}  # landscape, mm
MARGIN = 10.0
TABLE_W = 92.0
BLOCK_H = 44.0
ROW = 5.6

SHEET_STYLES = {
    "sheet-frame": Style(stroke=INK, width=0.5),
    "sheet-rule": Style(stroke=MUTED, width=0.2),
    "sheet-head": Style(fill="#eceae4", stroke=MUTED, width=0.2),
    "sheet-title": Style(color=INK),
    "sheet-text": Style(color=INK),
    "sheet-quiet": Style(color=MUTED),
}


def _page(title: str, page: str) -> tuple[Drawing, float, float]:
    w, h = PAGES[page]
    d = Drawing(view=(0, 0, w, h), units="mm", stroke=0.35, font=3.0, title=title,
                styles=dict(SHEET_STYLES))  # fmt: skip
    d.add(Rect(MARGIN, MARGIN, w - 2 * MARGIN, h - 2 * MARGIN, style="sheet-frame"))
    return d, w, h


def _place(page: Drawing, d: Drawing, x: float, y: float, w: float, h: float) -> float:
    """Draw ``d`` fitted in the box, centered; returns its scale."""
    vx, vy, vw, vh = d.view
    k = min(w / vw, h / vh)
    ox, oy = x + (w - vw * k) / 2, y + (h - vh * k) / 2
    page.styles = {**d.styles, **page.styles}
    page.font = d.font  # dimension text is drawn inside the scaled group
    page.add(Group(tuple(d.items), translate(ox - vx * k, oy - vy * k) @ scale(k),
                   title=d.title))  # fmt: skip
    return k


def _table(page: Drawing, x: float, y: float, w: float, title: str,
           rows: list[tuple[str, str]]) -> float:  # fmt: skip
    """A two-column table under a heading; returns the y under it."""
    page.add(Rect(x, y, w, ROW + 1, style="sheet-head"))
    # Text is placed by its middle, so the middle of the box centers it.
    page.add(Text(x + 2, y + (ROW + 1) / 2, title, 3.0, anchor="start", style="sheet-title"))
    y += ROW + 1
    key_w = w * 0.42
    for k, v in rows:
        y += ROW
        page.add(Text(x + 2, y - ROW / 2, truncate(k, 2.5, key_w - 3), 2.5, anchor="start",
                      style="sheet-quiet"))  # fmt: skip
        page.add(Text(x + key_w, y - ROW / 2, truncate(v, 2.5, w - key_w - 2), 2.5, anchor="start",
                      style="sheet-text"))  # fmt: skip
        page.add(Line(x, y, x + w, y, style="sheet-rule"))
    return y + 4


def _title_block(page: Drawing, w: float, h: float, cat: Catalog, title: str, pn: str,
                 sheet: str) -> None:  # fmt: skip
    """The title block, bottom right: company, title (two lines at most), part number, then
    revision, date and sheet."""
    bw = TABLE_W
    x, y = w - MARGIN - bw, h - MARGIN - BLOCK_H
    page.add(Rect(x, y, bw, BLOCK_H, style="sheet-frame"))
    page.add(Text(x + 2, y + 5, truncate(cat.company or cat.title, 2.8, bw - 4), 2.8,
                  anchor="start", style="sheet-quiet"))  # fmt: skip
    lines = wrap(title, 3.4, bw - 4)
    if len(lines) > 2:
        lines = [lines[0], truncate(" ".join(lines[1:]), 3.4, bw - 4)]
    for i, line in enumerate(lines):
        page.add(Text(x + 2, y + 10.5 + i * 4.4, line, 3.4, anchor="start", style="sheet-title"))
    page.add(Line(x, y + 19, x + bw, y + 19, style="sheet-rule"))
    page.add(Text(x + 2, y + 22.2, "Part number", 2.2, anchor="start", style="sheet-quiet"))
    page.add(Text(x + 2, y + 27, truncate(pn, 3.6, bw - 4), 3.6, anchor="start",
                  style="sheet-title"))  # fmt: skip
    page.add(Line(x, y + 31, x + bw, y + 31, style="sheet-rule"))
    cw = bw / 3
    for i, (k, v) in enumerate((("Revision", cat.revision), ("Date", cat.date or "—"),
                                ("Sheet", sheet))):  # fmt: skip
        cx = x + i * cw
        if i:
            page.add(Line(cx, y + 31, cx, y + BLOCK_H, style="sheet-rule"))
        page.add(Text(cx + 2, y + 34.2, k, 2.2, anchor="start", style="sheet-quiet"))
        page.add(Text(cx + 2, y + 39.6, truncate(v, 3.0, cw - 4), 3.0, anchor="start",
                      style="sheet-text"))  # fmt: skip
    page.add(Text(MARGIN + 2, h - MARGIN - 2, "Not to scale. Generated with ictdesigntools.",
                  2.2, anchor="start", style="sheet-quiet"))  # fmt: skip


def spec_sheet(asm: Assembly, catalog: Catalog | None = None, sheet: str = "1 of 1",
               page: str = "Letter", grade: str = "", rl_grade: str = "") -> Drawing:  # fmt: skip
    """One landscape page for an assembly: its drawing on the left, its specification and
    performance (``spec``, ``performance``) on the right, and the title block."""
    cat = catalog or Catalog()
    d, w, h = _page(asm.part_number or asm.name, page)
    tx = w - MARGIN - TABLE_W
    _place(d, assembly_drawing(asm), MARGIN + 6, MARGIN + 6, tx - MARGIN - 12,
           h - 2 * MARGIN - 12)  # fmt: skip
    rows = [r for r in spec(asm) if r[0] not in ("Name", "Part number")]  # in the title block
    y = _table(d, tx, MARGIN + 6, TABLE_W, "Specification", rows)
    _table(d, tx, y, TABLE_W, "Performance", performance(asm, grade, rl_grade))
    _title_block(d, w, h, cat, asm.name, asm.part_number, sheet)
    return d


def kit_bom(kit: Kit) -> list[tuple[str, str]]:
    """The kit's parts and counts, as (part, quantity) rows."""
    counts: Counter = Counter()
    for it in kit.channel.items:
        if isinstance(it, Assembly):
            counts[it.part_number or it.name] += 1
        elif isinstance(it, Part):
            counts[it.join.name] += 1
    return [(k, f"× {n}") for k, n in counts.items()]


def kit_sheet(kit: Kit, catalog: Catalog | None = None, sheet: str = "1 of 1",
              page: str = "Letter") -> Drawing:  # fmt: skip
    """One landscape page for a channel kit: the channel drawing, its parts, its length and
    its loss budget at each wavelength (TIA-568.3 maxima), and the title block."""
    cat = catalog or Catalog()
    ch = kit.channel
    d, w, h = _page(kit.part_number, page)
    tx = w - MARGIN - TABLE_W
    # Cords drawn short and long runs coiled early, so the channel fills the width.
    drawing = channel_drawing(ch, coil_over_m=1.0, title=kit.name)
    _place(d, drawing, MARGIN + 6, MARGIN + 6, tx - MARGIN - 12, h - 2 * MARGIN - 12)
    y = _table(d, tx, MARGIN + 6, TABLE_W, "Parts", kit_bom(kit))
    y = _table(d, tx, y, TABLE_W, "Channel", [("Length", f"{ch.length_m:g} m")])
    for nm in kit.wavelengths_nm:
        rows = [(r.what, f"{r.db:.2f} dB") for r in ch.loss(nm)]
        rows.append(("Total, at most", f"{ch.total_loss(nm):.2f} dB"))
        y = _table(d, tx, y, TABLE_W, f"Loss at {nm} nm (TIA-568.3 maxima)", rows)
    _title_block(d, w, h, cat, kit.name, kit.part_number, sheet)
    return d


def sheets(cat: Catalog, page: str = "Letter") -> list[Drawing]:
    """A sheet for every assembly, then every kit, numbered through the catalog."""
    n = len(cat.assemblies) + len(cat.kits)
    out = [spec_sheet(a, cat, f"{i} of {n}", page) for i, a in enumerate(cat.assemblies, 1)]
    k0 = len(cat.assemblies)
    out += [kit_sheet(k, cat, f"{k0 + i} of {n}", page) for i, k in enumerate(cat.kits, 1)]
    return out


INDEX_HEADER = ("Part number", "Description", "Cable type", "Profile", "End A", "End B",
                "Length", "Polarity")  # fmt: skip


def index(cat: Catalog) -> list[tuple]:
    """A row per assembly and kit (see ``INDEX_HEADER``)."""
    out: list[tuple] = [(a.part_number, a.name, a.type, a.profile.slug, a.end_label("A"),
                         a.end_label("B"), f"{_num(a.length)} {a.length_unit}", a.polarity)
                        for a in cat.assemblies]  # fmt: skip
    out += [(k.part_number, k.name, "kit", "", "", "", f"{k.channel.length_m:g} m", "")
            for k in cat.kits]  # fmt: skip
    return out


def index_csv(cat: Catalog) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(INDEX_HEADER)
    w.writerows(index(cat))
    return buf.getvalue()


def index_html(cat: Catalog, sheet_path: str = "sheets/{}.svg") -> str:
    """A self-contained HTML page listing the catalog, each part number linking to its
    sheet."""
    e = html.escape
    head = "".join(f"<th>{e(h)}</th>" for h in INDEX_HEADER)
    body = "\n".join(
        "<tr>" + f'<td><a href="{e(sheet_path.format(r[0]))}">{e(r[0])}</a></td>'
        + "".join(f"<td>{e(str(v))}</td>" for v in r[1:]) + "</tr>"
        for r in index(cat)
    )  # fmt: skip
    meta = " · ".join(e(v) for v in (cat.company, f"Revision {cat.revision}", cat.date) if v)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{e(cat.title)}</title>
<style>body{{font:14px/1.4 system-ui,sans-serif;margin:2rem;color:#1d1c1a}}
table{{border-collapse:collapse}}th,td{{padding:.3rem .7rem;border-bottom:1px solid #d6d5cf;
text-align:left}}th{{background:#eceae4}}</style></head>
<body><h1>{e(cat.title)}</h1><p>{meta}</p>
<table><thead><tr>{head}</tr></thead><tbody>
{body}
</tbody></table></body></html>
"""


def write(cat: Catalog, folder: str | Path, page: str = "Letter",
          pdf: bool | None = None) -> list[Path]:  # fmt: skip
    """Write the catalog to ``folder``: ``index.csv``, ``index.html``, ``sheets/<part
    number>.svg`` and ``catalog.pdf`` (with reportlab; ``pdf=None`` writes it when reportlab
    is installed). Returns the files written."""
    folder = Path(folder)
    (folder / "sheets").mkdir(parents=True, exist_ok=True)
    out = []
    for path, text in (("index.csv", index_csv(cat)), ("index.html", index_html(cat))):
        (folder / path).write_text(text, encoding="utf-8")
        out.append(folder / path)
    pages = sheets(cat, page)
    for d in pages:
        p = folder / "sheets" / f"{d.title}.svg"
        p.write_bytes(svg_file(d))
        out.append(p)
    if pdf is None:
        try:
            import reportlab  # noqa: F401

            pdf = True
        except ImportError:  # pragma: no cover - depends on the environment
            pdf = False
    if pdf:
        from ..draw.pdf import pdf_pages

        p = folder / "catalog.pdf"
        p.write_bytes(pdf_pages(pages, title=cat.title))
        out.append(p)
    return out


__all__ = [
    "CODES", "HOUSING_COLORS", "INDEX_HEADER", "PAGES", "Catalog", "Kit", "Problem",
    "channel", "check", "from_part_number", "index", "index_csv", "index_html", "kit_bom",
    "kit_sheet", "media_code", "part_number", "performance", "read", "sheets", "spec_sheet",
    "write",
]  # fmt: skip
