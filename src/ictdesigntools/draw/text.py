"""Text sizes without a font engine: widths from Helvetica's published metrics (the face every
output falls back to), close enough to fit labels to the space they have."""

# Helvetica advance widths per 1000 units of em, for printable ASCII (space to tilde).
_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)  # fmt: skip
_EXTRA = {"·": 278, "×": 584, "°": 400, "±": 584, "µ": 556, "–": 556, "—": 1000, "…": 1000,
          "′": 191, "″": 355, "‘": 222, "’": 222, "“": 333, "”": 333, "•": 350, "¼": 834,
          "½": 834, "¾": 834}  # fmt: skip
_OTHER = 556  # anything else: a typical letter


def text_width(text: str, size: float) -> float:
    """The width of ``text`` set at ``size`` (the em height), in the same units."""
    total = 0
    for ch in text:
        i = ord(ch) - 32
        total += _WIDTHS[i] if 0 <= i < len(_WIDTHS) else _EXTRA.get(ch, _OTHER)
    return total * size / 1000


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
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}" if line else word
        if line and text_width(trial, size) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines
