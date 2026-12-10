"""Text sizes from the font every output draws with: DejaVu Sans, which comes with the package
(``FONT_FILE``). SVG names it first, PDF embeds it and PNG draws with it, so a label fitted
here fits in each of them. Widths are read from the font's own tables, so no font engine is
needed; outputs don't kern, so these widths are the drawn widths.

>>> round(text_width("Panel", 10), 2)
27.43
>>> lines("Rack A\\nRow 1")
['Rack A', 'Row 1']
"""

import functools
import struct
from pathlib import Path

FONT_NAME = "DejaVu Sans"
FONT_FILE = str(Path(__file__).parent / "fonts" / "DejaVuSans.ttf")
# The height of the capitals and the line spacing, in multiples of the em: text is centered
# on its capitals, and lines of a ``Text`` are LINE_SPACING apart by default.
CAP_HEIGHT = 1493 / 2048
DESCENT = 483 / 2048  # below the baseline
LINE_SPACING = 1.2
VALIGNS = ("top", "middle", "bottom", "baseline")


@functools.cache
def _advances() -> tuple[dict[int, int], int, int]:
    """The advance width of each character the font has, in units of its em; the em; and the
    width of the box drawn for a character it lacks."""
    data = Path(FONT_FILE).read_bytes()
    (count,) = struct.unpack_from(">H", data, 4)
    tables = {}
    for i in range(count):
        tag, _, offset, _ = struct.unpack_from(">4sIII", data, 12 + 16 * i)
        tables[tag.decode("latin-1")] = offset
    (em,) = struct.unpack_from(">H", data, tables["head"] + 18)
    (metrics,) = struct.unpack_from(">H", data, tables["hhea"] + 34)
    widths = struct.unpack_from(f">{metrics * 2}H", data, tables["hmtx"])[::2]
    glyphs = _cmap(data, tables["cmap"])
    return {ch: widths[min(g, metrics - 1)] for ch, g in glyphs.items()}, em, widths[0]


def _cmap(data: bytes, start: int) -> dict[int, int]:
    """Characters to glyph numbers from the font's Unicode map (format 12, else format 4)."""
    (count,) = struct.unpack_from(">H", data, start + 2)
    found = {}
    for i in range(count):
        platform, encoding, offset = struct.unpack_from(">HHI", data, start + 4 + 8 * i)
        if (platform, encoding) in ((3, 10), (3, 1), (0, 3), (0, 4)):
            (form,) = struct.unpack_from(">H", data, start + offset)
            found.setdefault(form, start + offset)
    out: dict[int, int] = {}
    if 12 in found:
        at = found[12]
        (groups,) = struct.unpack_from(">I", data, at + 12)
        for j in range(groups):
            first, last, glyph = struct.unpack_from(">III", data, at + 16 + 12 * j)
            for ch in range(first, last + 1):
                out[ch] = glyph + ch - first
        return out
    at = found[4]
    (segments,) = struct.unpack_from(">H", data, at + 6)
    segments //= 2
    ends = struct.unpack_from(f">{segments}H", data, at + 14)
    starts = struct.unpack_from(f">{segments}H", data, at + 16 + 2 * segments)
    deltas = struct.unpack_from(f">{segments}h", data, at + 16 + 4 * segments)
    ranges_at = at + 16 + 6 * segments
    ranges = struct.unpack_from(f">{segments}H", data, ranges_at)
    for k in range(segments):
        for ch in range(starts[k], ends[k] + 1):
            if ch == 0xFFFF:
                continue
            if ranges[k] == 0:
                glyph = (ch + deltas[k]) & 0xFFFF
            else:
                (glyph,) = struct.unpack_from(
                    ">H", data, ranges_at + 2 * k + ranges[k] + 2 * (ch - starts[k])
                )
                glyph = (glyph + deltas[k]) & 0xFFFF if glyph else 0
            if glyph:
                out[ch] = glyph
    return out


def has_glyph(ch: str) -> bool:
    """Whether the font draws ``ch``; outputs show a box for a character it lacks."""
    return ord(ch) in _advances()[0]


def lines(text: str) -> list[str]:
    """The lines of a ``Text``: it breaks at each newline."""
    return text.split("\n")


def text_width(text: str, size: float) -> float:
    """The width of ``text`` set at ``size`` (the em height), in the same units: that of its
    longest line."""
    advances, em, missing = _advances()
    return max(sum(advances.get(ord(c), missing) for c in line) for line in lines(text)) * size / em


def text_height(text: str, size: float, line_spacing: float = LINE_SPACING) -> float:
    """The height of ``text`` set at ``size``, from the top of the capitals on its first line
    to the baseline of its last."""
    return size * (CAP_HEIGHT + line_spacing * (len(lines(text)) - 1))


def baselines(text: str, size: float, valign: str = "middle",
              line_spacing: float = LINE_SPACING) -> list[tuple[str, float]]:  # fmt: skip
    """Each line of ``text`` and how far its baseline is below the point the text is placed
    at (y down), for the vertical anchor ``valign``: the one rule every output follows.

    >>> [(row, round(below, 2)) for row, below in baselines("A\\nB", 10, "top")]
    [('A', 7.29), ('B', 19.29)]
    """
    if valign not in VALIGNS:
        raise ValueError(f"valign is one of {', '.join(VALIGNS)}, not {valign!r}.")
    rows = lines(text)
    step = size * line_spacing
    if valign == "baseline":
        first = 0.0
    else:
        share = {"top": 0.0, "middle": 0.5, "bottom": 1.0}[valign]
        first = size * CAP_HEIGHT - share * text_height(text, size, line_spacing)
    return [(row, first + i * step) for i, row in enumerate(rows)]


def fit_size(text: str, size: float, width: float, smallest: float = 0.0) -> float | None:
    """The largest size up to ``size`` at which ``text`` fits in ``width``, or None when it
    would have to be smaller than ``smallest``."""
    natural = text_width(text, size)
    if natural <= width:
        return size
    fitted = size * width / natural
    return fitted if fitted >= smallest and fitted > 0 else None


def truncate(text: str, size: float, width: float, ellipsis: str = "…") -> str:
    """``text`` cut short with ``ellipsis`` to fit ``width`` at ``size``; "" if nothing fits."""
    if text_width(text, size) <= width:
        return text
    room = width - text_width(ellipsis, size)
    out = ""
    for ch in text:
        if text_width(out + ch, size) > room:
            break
        out += ch
    return out.rstrip() + ellipsis if out.strip() else ""


def wrap(text: str, size: float, width: float) -> list[str]:
    """``text`` broken into lines at spaces to fit ``width``; a word longer than the width is
    left on a line of its own."""
    out: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}" if line else word
        if line and text_width(trial, size) > width:
            out.append(line)
            line = word
        else:
            line = trial
    if line:
        out.append(line)
    return out
