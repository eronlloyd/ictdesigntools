"""Twisted-pair pinouts: which wire lands on each pin of an 8P8C (RJ45) plug or jack under the
T568A and T568B schemes, what each pin carries for an application, and which pins carry PoE
power, from ``data/copper_pinouts.toml``; and a drawing of them for termination.

>>> [p.wire for p in pinout("T568B")][:3]
['white-orange', 'orange', 'white-green']
>>> pin = pinout("T568A", signal="1000base-t", poe="alternative-b")[3]
>>> pin.pin, pin.label, pin.pair, pin.signal, pin.dc
(4, 'Blue', 1, 'C+', '+')

A cord with T568A at one end and T568B at the other swaps pairs 2 and 3, the old crossover:

>>> crossover("T568A", "T568B")
(3, 6, 1, 4, 5, 2, 7, 8)

``pinout_drawing()`` draws each scheme's plug, enlarged, contacts up and tab down with the
cable towards the viewer (pin 1 on the left, as termination instructions hold it), with its
wires in pin order below it, and a table of pins, colors, pairs, signals and PoE polarity.
"""

from dataclasses import dataclass
from functools import cache

from ..data import rows
from ..errors import ICTDesignError

PINS = 8


class PinoutError(ICTDesignError):
    """An unknown scheme, signal or PoE alternative."""


@dataclass(frozen=True, slots=True)
class Pin:
    """One pin: its ``wire`` ("white-green" striped, "green" solid), TIA ``pair`` number,
    drawing color, and what it carries for an application (``signal``) and for PoE (``dc``:
    "+", "−" or "")."""

    pin: int
    wire: str
    pair: int
    hex: str
    signal: str = ""
    dc: str = ""

    @property
    def striped(self) -> bool:
        return self.wire.startswith("white-")

    @property
    def color(self) -> str:
        return self.wire.removeprefix("white-")

    @property
    def label(self) -> str:
        """The wire as it is read on a cord: White/green, Green."""
        return f"White/{self.color}" if self.striped else self.color.capitalize()


@cache
def _table(name: str) -> dict[str, dict]:
    return {r["slug"]: dict(r) for r in rows("copper_pinouts", name)}


def _find(table: str, name: str, what: str) -> dict:
    found = _table(table)
    key = name.strip().lower()
    for slug, row in found.items():
        if key in (slug, row.get("name", "").lower()):
            return row
    raise PinoutError(f"“{name}” is not a {what} (use {', '.join(found)}).")


def schemes() -> tuple[str, ...]:
    """The wiring schemes' names."""
    return tuple(r["name"] for r in _table("scheme").values())


def pinout(scheme: str = "T568B", signal: str = "", poe: str = "") -> tuple[Pin, ...]:
    """Pins 1 to 8 under ``scheme`` (T568A or T568B), with what they carry for a ``signal``
    (``100base-tx`` or ``1000base-t``) and for a ``poe`` alternative (``alternative-a``,
    ``alternative-b`` or ``4-pair``), when given."""
    wires = _find("scheme", scheme, "wiring scheme")["wires"]
    pairs = _table("pair")
    signals = _find("signal", signal, "signal")["pins"] if signal else [""] * PINS
    dc = dict.fromkeys(range(1, PINS + 1), "")
    if poe:
        row = _find("poe", poe, "PoE alternative")
        dc.update(dict.fromkeys(row["positive"], "+"))
        dc.update(dict.fromkeys(row["negative"], "−"))
    out = []
    for k, wire in enumerate(wires, 1):
        pair = pairs[wire.removeprefix("white-")]
        out.append(Pin(k, wire, pair["pair"], pair["hex"], signals[k - 1], dc[k]))
    return tuple(out)


def crossover(a: str, b: str) -> tuple[int, ...]:
    """The far-end pin each near-end pin 1 to 8 reaches through a cord wired ``a`` at the near
    end and ``b`` at the far end, as a tester's wire map shows it."""
    far = {p.wire: p.pin for p in pinout(b)}
    return tuple(far[p.wire] for p in pinout(a))


# --- drawing ----------------------------------------------------------------------------------

FACE_SCALE = 4.0
WIRE_W_MM = 3.0
WIRE_H_MM = 16.0
ROW_MM = 6.0


def _wire(x: float, y: float, w: float, h: float, pin: Pin) -> list:
    from ..draw import Rect

    if not pin.striped:
        return [Rect(x, y, w, h, style=f"wire-{pin.color}")]
    # A striped wire: white with bands of its pair's color.
    out = [Rect(x, y, w, h, style="wire-white")]
    band = min(w, h) * 0.45
    long = h >= w
    n = 4
    for k in range(n):
        t = (k + 0.5) / n
        if long:
            out.append(Rect(x, y + t * h - band / 2, w, band, style=f"wire-{pin.color}"))
        else:
            out.append(Rect(x + t * w - band / 2, y, band, h, style=f"wire-{pin.color}"))
    return out


def pinout_drawing(wiring: tuple[str, ...] = ("T568A", "T568B"), signal: str = "1000base-t",
                   poe: str = "", title: str = ""):  # fmt: skip
    """Each scheme's plug face, enlarged, with its wires in pin order below it, and a table of
    every pin: its wire and pair in each scheme, its ``signal`` and its ``poe`` polarity."""
    from ..draw import Drawing, Rect, Style, Text, Use, scale, translate
    from ..parts.plugs import PART_STYLES, plug, plug_face

    if not wiring:
        raise PinoutError("Name at least one wiring scheme.")
    p = plug("8p8c")
    pitch = p.contact_pitch_mm * FACE_SCALE
    face_w, face_h = p.housing_w_mm * FACE_SCALE, p.housing_h_mm * FACE_SCALE
    col = max(face_w + 24, 64.0)
    styles = dict(PART_STYLES)
    styles["wire-white"] = Style(fill="#f6f5f0", stroke="#8f8e84", width=0.12)
    for r in _table("pair").values():
        styles[f"wire-{r['slug']}"] = Style(fill=r["hex"])
    styles["head"] = Style(color="#2b2a27")
    styles["quiet"] = Style(color="#52514e")
    styles["rule"] = Style(fill="#d6d5cf")
    d = Drawing(units="mm", stroke=0.2, font=2.6, styles=styles, title=title or "RJ45 pinouts",
                desc=f"Plugs ×{FACE_SCALE:g}, contacts up, tab down, cable towards the "
                "viewer: pin 1 on the left.")  # fmt: skip
    pins_by = {s: pinout(s, signal, poe) for s in wiring}
    y_face = face_h / 2 + 8
    for i, s in enumerate(wiring):
        cx = col / 2 + i * col
        name = _find("scheme", s, "wiring scheme")["name"]
        d.add(Text(cx, 3, name, 4.0, style="head"))
        d.add(Use(plug_face("8p8c", tone="copper"), translate(cx, y_face) @ scale(FACE_SCALE)))
        top = y_face + face_h / 2 + 6
        for pin in pins_by[s]:
            x = cx + (pin.pin - (PINS + 1) / 2) * pitch
            d.add(*_wire(x - WIRE_W_MM / 2, top, WIRE_W_MM, WIRE_H_MM, pin))
            d.add(Text(x, top + WIRE_H_MM + 4, str(pin.pin), 2.4, style="quiet"))
        d.add(Text(cx, top + WIRE_H_MM + 9, "tab down, cable towards you", 2.2, style="quiet"))
    # The table: pin, then each scheme's wire and pair, then signal and PoE.
    y = y_face + face_h / 2 + WIRE_H_MM + 24
    first = pins_by[wiring[0]]
    cols = ["Pin"] + [_find("scheme", s, "wiring scheme")["name"] for s in wiring]
    if signal:
        cols.append(_find("signal", signal, "signal")["name"])
    if poe:
        cols.append(f"PoE, {_find('poe', poe, 'PoE alternative')['name']}")
    xs = [0.0] + [12.0 + 40.0 * k for k in range(len(wiring))]
    xs += [xs[-1] + 40.0 * (n + 1) for n in range(len(cols) - len(xs))]
    for x, c in zip(xs, cols, strict=True):
        d.add(Text(x, y, c, 2.8, anchor="start", style="head"))
    d.add(Rect(0, y + 1.5, xs[-1] + 40, 0.3, style="rule"))
    for k in range(PINS):
        y += ROW_MM
        d.add(Text(0, y, str(k + 1), 2.6, anchor="start", style="quiet"))
        for j, s in enumerate(wiring):
            pin = pins_by[s][k]
            x = xs[j + 1]
            d.add(*_wire(x, y - 2.6, 8.0, 3.0, pin))
            d.add(Text(x + 10, y, f"{pin.label}, pair {pin.pair}", 2.6, anchor="start",
                       style="quiet"))  # fmt: skip
        c = 1 + len(wiring)
        if signal:
            d.add(Text(xs[c], y, first[k].signal or "–", 2.6, anchor="start", style="quiet"))
            c += 1
        if poe:
            d.add(Text(xs[c], y, (first[k].dc and f"DC {first[k].dc}") or "–", 2.6,
                       anchor="start", style="quiet"))  # fmt: skip
    if poe:
        y += ROW_MM
        d.add(Text(0, y, "PoE polarity from a source at the switch (MDI-X); an MDI source "
                   "swaps Alternative A's.", 2.3, anchor="start", style="quiet"))  # fmt: skip
    return d.fit(6)
