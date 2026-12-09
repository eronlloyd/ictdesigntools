"""A schematic's legend and general notes, as drawing standards ask of every diagram: the
legend lists each symbol the schematic uses, once, drawn small beside what it means, and the
notes say what the symbols can't.

Both are built from the schematic as it stands, so call them once the diagram is drawn:

>>> from ictdesigntools.schematic import Breaker, Link, Panelboard, Schematic, Switch
>>> d = Schematic()
>>> d += Breaker().down().length(12)
>>> d += Breaker().length(12)
>>> d += Panelboard("PP-1", taps=2)
>>> d += Link("smf-os2").right().at((40, 0)).length(20)
>>> d += Switch("SW-1")
>>> [text for text, _ in legend_entries(d.elements)]
['Circuit breaker', 'Panelboard or switchboard', 'Singlemode fiber, OS2', 'Network switch']

Each element says how it appears in a legend through ``Element.legend``: a description and a
fresh sample of itself. Elements that need no explaining (lines, labels, plain boxes) give
none, and two elements with the same description share a row.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from ..draw.text import text_width, wrap
from .elements import Box, Element, Label, Point

if TYPE_CHECKING:
    from .schematic import Schematic

LAYER = "notes"  # the legend and notes annotate the sheet as a whole
SAMPLE_MM = 12.0  # length of a two-terminal sample
PAD_MM = 3.0


class Frame(Box):
    """The frame around a legend or a block of notes: a box on the *notes* layer that routes
    may cross."""

    kind = "frame"
    default_layer = LAYER
    obstacle = False
    moves = False


def legend_entries(elements) -> list[tuple[str, Element]]:
    """Each distinct ``(description, sample)`` among ``elements``, in the order they first
    appear. Elements on the *notes* layer (a legend's own samples) are left out."""
    seen: dict[str, Element] = {}
    for e in elements:
        if e.layer_name.split("/")[0] == LAYER:
            continue
        entry = e.legend()
        if entry and entry[0] not in seen:
            seen[entry[0]] = entry[1]
    return list(seen.items())


def device_entries(elements) -> list[tuple[str, str]]:
    """Each IEEE C37.2 device function among ``elements``, by number, with its name.

    >>> from ictdesigntools.schematic import Breaker, Disconnect
    >>> device_entries([Breaker(device="52"), Disconnect(device="89"), Breaker(device="52")])
    [('52', 'AC circuit breaker'), ('89', 'Line switch')]
    """
    from .power import device_functions

    seen: dict[str, str] = {}
    for e in elements:
        if e.device and e.layer_name.split("/")[0] != LAYER:
            for code, name in device_functions(e.device):
                seen.setdefault(code, name)
    return sorted(seen.items(), key=lambda kv: (int(re.match(r"\d+", kv[0])[0]), kv[0]))


def _sample(entry_of: Element) -> Element:
    """A fresh sample for ``entry_of``'s row, going right, on the notes layer."""
    sample = entry_of.legend()[1]
    sample.right().layer(LAYER)
    if sample.rotates:
        sample.length(SAMPLE_MM)
    return sample


def _measure(d: Schematic, sample: Element) -> tuple[float, float, float, float]:
    """``sample``'s bounds, placed at the origin in a schematic of its own."""
    from .schematic import Schematic

    probe = Schematic(unit_mm=d.ctx.unit_mm, font_mm=d.ctx.font_mm, symbols=d.ctx.symbols)
    probe.add(sample)
    return probe.bounds()


def _framed(d: Schematic, at: Point | None, build) -> Frame:
    """Run ``build(nw)``, which adds a block's content with its top left at ``nw`` and returns
    its width and height, then put a frame under it (first in drawing order)."""
    if at is None:
        bounds = d.bounds()
        at = (bounds[2] + 10.0, bounds[1]) if bounds else (0.0, 0.0)
    here, theta = d.here, d.theta
    first = len(d.elements)
    w, h = build((at[0] + PAD_MM, at[1] + PAD_MM))
    frame = Frame("", w + 2 * PAD_MM, h + 2 * PAD_MM).right().anchor("nw").at(at)
    d.add(frame)
    d.elements.insert(first, d.elements.pop())
    d.here, d.theta = here, theta
    return frame


def legend(d: Schematic, at: Point | None = None, *, title: str = "Legend") -> Frame:
    """Add a legend of every symbol in ``d``, and of the IEEE C37.2 device numbers it uses,
    framed, with its top left at ``at`` (by default 10 mm right of the drawing, at its top).
    Return the frame, whose anchors place what comes next.

    Raises
    ------
    SchematicError
        When the schematic has no symbol to list.
    """
    from .elements import SchematicError

    entries = legend_entries(d.elements)
    devices = device_entries(d.elements)
    if not entries and not devices:
        raise SchematicError("Nothing to put in a legend: no element in it has a description.")
    font = d.ctx.font_mm
    owners = [_owner(d.elements, text) for text, _ in entries]

    def build(nw: Point) -> tuple[float, float]:
        x, y = nw
        d.add(Label(title, align="start", size_mm=font * 1.2).layer(LAYER).at((x, y + font * 0.6)))
        y += font * 1.2 + 2.5
        sizes = [_measure(d, _sample(owner)) for owner in owners]
        col = max([x1 - x0 for x0, _, x1, _ in sizes] + [text_width(c, font) for c, _ in devices])
        widest = 0.0
        for owner, (text, _), (x0, y0, x1, y1) in zip(owners, entries, sizes, strict=True):
            h = max(y1 - y0, font)
            cx, cy = x + col / 2, y + h / 2  # the sample centered in its column and row
            d.add(_sample(owner).at((cx - (x0 + x1) / 2, cy - (y0 + y1) / 2)))
            d.add(Label(text, align="start").layer(LAYER).at((x + col + 4.0, cy)))
            widest = max(widest, text_width(text, font))
            y += h + 2.5
        if devices:
            head = "Device numbers (IEEE C37.2)"
            y += 1.0
            d.add(Label(head, align="start").layer(LAYER).at((x, y + font / 2)))
            widest = max(widest, text_width(head, font) - col - 4.0)
            y += font + 2.5
            for code, name in devices:
                d.add(Label(code, align="start").layer(LAYER).at((x, y + font / 2)))
                d.add(Label(name, align="start").layer(LAYER).at((x + col + 4.0, y + font / 2)))
                widest = max(widest, text_width(name, font))
                y += font + 2.0
            y += 0.5
        col += 4.0
        width = max(col + widest, text_width(title, font * 1.2))
        return width, y - 2.5 - nw[1]

    return _framed(d, at, build)


def notes(d: Schematic, texts, at: Point | None = None, *, title: str = "General notes",
          width_mm: float = 90.0) -> Frame:  # fmt: skip
    """Add numbered general notes, framed and wrapped to ``width_mm``, with their top left at
    ``at`` (by default under the legend if there is one, else 10 mm right of the drawing).
    Return the frame."""
    from .elements import SchematicError

    texts = list(texts)
    if not texts:
        raise SchematicError("No notes to add.")
    if at is None:
        frames = [e for e in d.elements if isinstance(e, Frame)]
        at = (frames[-1].sw[0], frames[-1].sw[1] + 6.0) if frames else None
    font = d.ctx.font_mm
    pitch = font * 1.3

    def build(nw: Point) -> tuple[float, float]:
        x, y = nw
        d.add(Label(title, align="start", size_mm=font * 1.2).layer(LAYER).at((x, y + font * 0.6)))
        y += font * 1.2 + 2.5
        indent = text_width(f"{len(texts)}. ", font)
        for n, text in enumerate(texts, 1):
            lines = wrap(text, font, width_mm - 2 * PAD_MM - indent)
            d.add(Label(f"{n}.", align="start").layer(LAYER).at((x, y + font / 2)))
            for line in lines:
                d.add(Label(line, align="start").layer(LAYER).at((x + indent, y + font / 2)))
                y += pitch
            y += 1.0
        return width_mm - 2 * PAD_MM, y - 1.0 - (pitch - font) - nw[1]

    return _framed(d, at, build)


def _owner(elements, text: str) -> Element:
    """The first element whose legend row is ``text``."""
    return next(e for e in elements if e.layer_name.split("/")[0] != LAYER
                and (entry := e.legend()) and entry[0] == text)  # fmt: skip
