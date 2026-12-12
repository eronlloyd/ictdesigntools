"""Certification of installed twisted-pair links from a field tester's readings: the copper
counterpart of ``optical.testing``.

* **Accuracy levels** (``accuracy_level``): the ANSI/TIA-1152-A or IEC 61935-1 level a tester
  must meet to certify a category (Level IIIe for Category 6A), from
  ``data/copper_testing.toml``. ``can_certify()`` says whether a tester's level is enough.
* **Readings** (``Reading``): the worst-case value a tester reports for each parameter, at its
  frequency. ``grade()`` compares each with the link's limit from ``copper.transmission``. A
  value within the tester's stated accuracy of the limit is *marginal*: ``PASS*`` inside it,
  ``FAIL*`` outside. Return loss is for information only at a frequency where the link's
  insertion loss is under 3 dB (the "3 dB rule", which every cabling standard applies).
* **Wire map** (``wire_map``): opens, shorts, reversed pairs, crossed pairs and other miswires
  from which far-end pin each near-end pin reaches. Split pairs keep pin-to-pin continuity and
  show only as NEXT failures, so a continuity map cannot find them.
* ``certify()`` gathers these into one link's report: ``FAIL`` if anything fails or fails
  marginally, ``PASS*`` if anything passes marginally, otherwise ``PASS``.

>>> accuracy_level("Cat 6A").level
'IIIe'
>>> can_certify("III", "Cat 6A")
False
>>> readings = [Reading("insertion_loss", 450, 39.1), Reading("next", 330, 31.2),
...             Reading("return_loss", 2.0, 19.5, insertion_loss_db=2.1)]
>>> report = certify("TR1-A-014", "Cat 6A", readings, wiremap=[1, 2, 3, 4, 5, 6, 7, 8],
...                  accuracy_db={"next": 1.0}, length_m=63.4, tester_level="IIIe")
>>> report.result
'PASS*'
>>> for line in report.lines():
...     print(line)
TR1-A-014: Category 6A channel, PASS*
  Insertion loss: 39.1 dB at 450 MHz; limit 46.57 dB; margin 7.47 dB (PASS)
  NEXT: 31.2 dB at 330 MHz; limit 30.71 dB; margin 0.49 dB (PASS*)
  Return loss: 19.5 dB at 2 MHz; limit 19 dB; information only, insertion loss under 3 dB
  Wire map: pass
  Length: 63.4 m; at most 100 m
  Tester: Level IIIe; Category 6A needs Level IIIe

NEXT passes by less than the tester's accuracy, so the link passes marginally. A reading
that fails by less than the accuracy is ``FAIL*``, and fails the link.

>>> wire_map([2, 1, 3, 4, 5, 6, 7, None]).faults
('Reversed pair: pins 1 and 2.', 'Open: pin 8.')
"""

from dataclasses import dataclass, field
from functools import cache

from ..data import rows
from ..errors import ICTDesignError
from .media import CableError, TwistedPair, cable
from .transmission import LINKS, LinkLimits, TransmissionError, limits

PAIRS = ((1, 2), (3, 6), (4, 5), (7, 8))  # T568A and T568B use the same pin pairs
RETURN_LOSS_IL_DB = 3.0  # below this insertion loss, return loss is for information only

# Each parameter a tester reports: its label, the LinkLimits method that gives its limit,
# and whether the limit is a maximum (insertion loss, delay) or a minimum (the rest).
PARAMETERS = {
    "insertion_loss": ("Insertion loss", "insertion_loss_db", "max", "dB"),
    "next": ("NEXT", "next_db", "min", "dB"),
    "psnext": ("PSNEXT", "psnext_db", "min", "dB"),
    "acrf": ("ACRF", "acrf_db", "min", "dB"),
    "psacrf": ("PSACRF", "psacrf_db", "min", "dB"),
    "return_loss": ("Return loss", "return_loss_db", "min", "dB"),
    "delay": ("Propagation delay", "delay_ns", "max", "ns"),
    "skew": ("Delay skew", None, "max", "ns"),
    "psanext": ("PSANEXT", "psanext_db", "min", "dB"),
    "psaacrf": ("PSAACRF", "psaacrf_db", "min", "dB"),
}


class CertificationError(ICTDesignError):
    """An unknown parameter, accuracy level or wire map."""


# --- Accuracy levels ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AccuracyLevel:
    """A field tester accuracy level and the categories or ISO classes it certifies."""

    slug: str
    level: str
    categories: tuple[str, ...]
    classes: tuple[str, ...]
    max_mhz: float
    source: str


@cache
def _levels() -> tuple[AccuracyLevel, ...]:
    return tuple(
        AccuracyLevel(r["slug"], r["level"], tuple(r["categories"]), tuple(r["classes"]),
                      float(r["max_mhz"]), r["source"])
        for r in rows("copper_testing", "accuracy_level")
    )  # fmt: skip


def accuracy_levels() -> tuple[AccuracyLevel, ...]:
    """Every accuracy level, by rising frequency."""
    return _levels()


def _category(name: str) -> TwistedPair:
    try:
        found = cable(name)
    except CableError as e:
        raise CertificationError(str(e)) from None
    if not isinstance(found, TwistedPair):
        raise CertificationError(f"{found.name} is not twisted pair.")
    return found


def _level(name: str) -> AccuracyLevel:
    key = name.strip().lower().removeprefix("level").strip()
    for lv in _levels():
        if key == lv.slug:
            return lv
    raise CertificationError(
        f"“{name}” is not an accuracy level (use {', '.join(lv.level for lv in _levels())})."
    )


def accuracy_level(category: str) -> AccuracyLevel:
    """The accuracy level a tester needs to certify ``category``: the TIA level for a TIA
    category, otherwise the IEC level for its ISO class."""
    cat = _category(category)
    for lv in _levels():
        if cat.slug in lv.categories:
            return lv
    for lv in _levels():
        if cat.iso_class in lv.classes:
            return lv
    raise CertificationError(f"{cat.name} has no accuracy level in this library.")


def can_certify(level: str, category: str) -> bool:
    """Whether a tester of accuracy ``level`` can certify ``category``: its level is the one
    the category needs or a later one."""
    order = [lv.slug for lv in _levels()]
    return order.index(_level(level).slug) >= order.index(accuracy_level(category).slug)


# --- Readings ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Reading:
    """A tester's worst-case ``value`` of one ``parameter`` (a key of ``PARAMETERS``), at
    ``mhz`` (ignored for delay skew). For return loss, ``insertion_loss_db`` is the link's
    insertion loss at the same frequency, so the 3 dB rule can be applied."""

    parameter: str
    mhz: float
    value: float
    insertion_loss_db: float | None = None

    def __post_init__(self):
        if self.parameter not in PARAMETERS:
            raise CertificationError(
                f"“{self.parameter}” is not a parameter (use {', '.join(PARAMETERS)})."
            )


@dataclass(frozen=True, slots=True)
class Grade:
    """A reading against its limit: ``margin`` is how far inside the limit it is (negative
    outside) and ``result`` is ``PASS``, ``PASS*``, ``FAIL*``, ``FAIL`` or ``INFO``."""

    reading: Reading
    label: str
    limit: float
    unit: str
    margin: float
    accuracy: float
    result: str

    @property
    def line(self) -> str:
        r = self.reading
        at = "" if r.parameter == "skew" else f" at {r.mhz:g} MHz"
        head = f"{self.label}: {r.value:g} {self.unit}{at}; limit {self.limit:g} {self.unit}"
        if self.result == "INFO":
            return f"{head}; information only, insertion loss under {RETURN_LOSS_IL_DB:g} dB"
        return f"{head}; margin {self.margin:g} {self.unit} ({self.result})"


def _verdict(margin: float, accuracy: float) -> str:
    if margin >= 0:
        return "PASS*" if margin < accuracy else "PASS"
    return "FAIL*" if -margin < accuracy else "FAIL"


def grade(reading: Reading, lim: LinkLimits, accuracy: float = 0.0) -> Grade:
    """``reading`` against the link limits ``lim``, marginal within ``accuracy`` of the limit
    (the tester's stated accuracy for that parameter, in its unit)."""
    label, method, kind, unit = PARAMETERS[reading.parameter]
    if method is None:
        limit = lim.max_skew_ns
    else:
        try:
            limit = getattr(lim, method)(reading.mhz)
        except TransmissionError as e:
            raise CertificationError(str(e)) from None
    margin = limit - reading.value if kind == "max" else reading.value - limit
    margin = round(margin, 2)
    il = reading.insertion_loss_db
    if reading.parameter == "return_loss" and il is not None and il < RETURN_LOSS_IL_DB:
        result = "INFO"
    else:
        result = _verdict(margin, accuracy)
    return Grade(reading, label, limit, unit, margin, accuracy, result)


# --- Wire map ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WireMap:
    """Which far-end pin or pins each near-end pin 1 to 8 reaches, and the faults found."""

    far: tuple[tuple[int, ...], ...]
    faults: tuple[str, ...]

    @property
    def passes(self) -> bool:
        return not self.faults


def _pins(entry) -> tuple[int, ...]:
    if entry is None or entry == 0:
        return ()
    if isinstance(entry, int):
        entry = (entry,)
    out = tuple(sorted(set(entry)))
    if any(not 1 <= p <= 8 for p in out):
        raise CertificationError(f"Pin {entry} is not 1 to 8.")
    return out


def wire_map(far_pins) -> WireMap:
    """Faults in a wire map: ``far_pins`` gives, for near-end pins 1 to 8 in order, the far-end
    pin each reaches (``None`` or 0 for none, a tuple for more than one), as a tester shows it.
    A straight-through link maps every pin to itself."""
    far = tuple(_pins(e) for e in far_pins)
    if len(far) != 8:
        raise CertificationError(f"A wire map has 8 pins, not {len(far)}.")
    faults: list[str] = []
    reached: dict[int, list[int]] = {}
    for near, ends in enumerate(far, 1):
        for p in ends:
            reached.setdefault(p, []).append(near)
    shorted = sorted({n for ns in reached.values() if len(ns) > 1 for n in ns}
                     | {n for n, ends in enumerate(far, 1) if len(ends) > 1})  # fmt: skip
    if shorted:
        faults.append(f"Short: pins {', '.join(map(str, shorted))}.")
    opens = [n for n, ends in enumerate(far, 1) if not ends]
    single = {n: ends[0] for n, ends in enumerate(far, 1) if len(ends) == 1 and n not in shorted}
    explained: set[int] = set()
    for a, b in PAIRS:
        if single.get(a) == b and single.get(b) == a:
            faults.append(f"Reversed pair: pins {a} and {b}.")
            explained |= {a, b}
    for i, (a, b) in enumerate(PAIRS):
        for c, d in PAIRS[i + 1 :]:
            ab, cd = {single.get(a), single.get(b)}, {single.get(c), single.get(d)}
            if ab == {c, d} and cd == {a, b}:
                faults.append(f"Crossed pairs: {a}-{b} and {c}-{d}.")
                explained |= {a, b, c, d}
    wrong = [n for n, p in single.items() if p != n and n not in explained]
    if wrong:
        faults.append("Miswire: " + ", ".join(f"pin {n} to {single[n]}" for n in wrong) + ".")
    if opens:
        faults.append(f"Open: pin{'s' if len(opens) > 1 else ''} {', '.join(map(str, opens))}.")
    return WireMap(far, tuple(faults))


# --- Certification -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Certification:
    """One link's certification report."""

    link_id: str
    limits: LinkLimits
    grades: tuple[Grade, ...]
    wiremap: WireMap | None = None
    length_m: float | None = None
    tester_level: str = ""
    notes: tuple[str, ...] = field(default=())

    @property
    def result(self) -> str:
        """``FAIL`` when anything fails (a marginal fail included), ``PASS*`` when anything
        passes marginally, otherwise ``PASS``."""
        results = {g.result for g in self.grades}
        if "FAIL" in results or "FAIL*" in results or self.notes:
            return "FAIL"
        if self.wiremap is not None and not self.wiremap.passes:
            return "FAIL"
        return "PASS*" if "PASS*" in results else "PASS"

    @property
    def passes(self) -> bool:
        return self.result != "FAIL"

    def lines(self) -> list[str]:
        lim = self.limits
        out = [f"{self.link_id}: {lim.category.name} {lim.link.replace('-', ' ')}, {self.result}"]
        out += [f"  {g.line}" for g in self.grades]
        if self.wiremap is not None:
            text = "pass" if self.wiremap.passes else " ".join(self.wiremap.faults)
            out.append(f"  Wire map: {text}")
        if self.length_m is not None:
            out.append(f"  Length: {self.length_m:g} m; at most {lim.max_length_m:g} m")
        if self.tester_level:
            need = accuracy_level(lim.category.slug).level
            out.append(f"  Tester: Level {_level(self.tester_level).level}; "
                       f"{lim.category.name} needs Level {need}")  # fmt: skip
        out += [f"  {n}" for n in self.notes]
        return out


def certify(link_id: str, category: str, readings, link: str = "channel", wiremap=None,
            accuracy_db=None, length_m: float | None = None,
            tester_level: str = "") -> Certification:  # fmt: skip
    """Certify one link of ``category`` (a ``channel`` or ``permanent-link``) from a tester's
    ``readings``. ``accuracy_db`` is the tester's stated accuracy, one value for every
    parameter or a dict by parameter (missing ones get 0, so they are never marginal).
    ``wiremap`` is as for ``wire_map()``. A tester below the category's accuracy level, or a
    length over the link's, fails the link."""
    if link not in LINKS:
        raise CertificationError(f"“{link}” is not a link (use {', '.join(LINKS)}).")
    try:
        lim = limits(category, link)
    except TransmissionError as e:
        raise CertificationError(str(e)) from None
    if isinstance(accuracy_db, dict):
        unknown = set(accuracy_db) - set(PARAMETERS)
        if unknown:
            raise CertificationError(f"Unknown parameters: {', '.join(sorted(unknown))}.")
        acc = {k: float(accuracy_db.get(k, 0.0)) for k in PARAMETERS}
    else:
        acc = dict.fromkeys(PARAMETERS, float(accuracy_db or 0.0))
    grades = tuple(grade(r, lim, acc[r.parameter]) for r in readings)
    notes = []
    if length_m is not None and length_m > lim.max_length_m:
        notes.append(f"Length is {length_m:g} m; a {link.replace('-', ' ')} is at most "
                     f"{lim.max_length_m:g} m.")  # fmt: skip
    if tester_level and not can_certify(tester_level, lim.category.slug):
        need = accuracy_level(lim.category.slug).level
        notes.append(f"A Level {_level(tester_level).level} tester cannot certify "
                     f"{lim.category.name}; it needs Level {need}.")  # fmt: skip
    wm = None if wiremap is None else wire_map(wiremap)
    return Certification(link_id, lim, grades, wm, length_m, tester_level, tuple(notes))
