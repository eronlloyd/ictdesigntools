"""American English spelling across the repository: code, docstrings, comments, data and docs.

The coding standard (docs/contributing.md) asks for American spelling so key terms stay consistent:
*fiber*, not *fibre*; *meter*, *color*, *center*, *catalog*. This test reads every tracked text
file, splits it into words (``fibre_loss_db`` and ``FibreError`` both give *fibre*) and fails on
any British spelling in ``STEMS``, ``WORDS`` or ``IZE`` below, naming the file, line and the
American spelling to use.

Ruff has no spelling rule, so the check lives here and runs with ``pytest``.

To keep a British spelling that must stay as written, such as the title of a published
standard or a name defined by someone else, add the line's text to ``ALLOWED`` with the reason.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# British spellings, as a stem found anywhere in a word, and the American stem that replaces it.
# A stem matches its inflections and compounds: "colour" finds colours, coloured, colourway.
STEMS = {
    "fibre": "fiber",
    "metre": "meter",  # millimetre, kilometre
    "litre": "liter",
    "centre": "center",
    "calibre": "caliber",
    "theatre": "theater",
    "spectre": "specter",
    "lustre": "luster",
    "meagre": "meager",
    "sombre": "somber",
    "manoeuvr": "maneuver",
    "colour": "color",
    "behaviour": "behavior",
    "neighbour": "neighbor",
    "favour": "favor",
    "honour": "honor",
    "harbour": "harbor",
    "labour": "labor",
    "flavour": "flavor",
    "humour": "humor",
    "rumour": "rumor",
    "vapour": "vapor",
    "armour": "armor",
    "odour": "odor",
    "rigour": "rigor",
    "vigour": "vigor",
    "endeavour": "endeavor",
    "parlour": "parlor",
    "tumour": "tumor",
    "catalogue": "catalog",
    "analogue": "analog",
    "aluminium": "aluminum",
    "sulphur": "sulfur",
    "defence": "defense",
    "offence": "offense",
    "pretence": "pretense",
    "licence": "license",
    "judgement": "judgment",
    "acknowledgement": "acknowledgment",
    "aeroplane": "airplane",
    "artefact": "artifact",
    "enrolment": "enrollment",
    "instalment": "installment",
    "fulfilment": "fulfillment",
    "skilful": "skillful",
    "wilful": "willful",
    "plough": "plow",
    "draught": "draft",
    "mould": "mold",
    "cheque": "check",
    "grey": "gray",
}

# Whole words only, because the stem alone is also part of correct American words.
WORDS = {
    "centred": "centered",
    "centring": "centering",
    "metred": "metered",
    "ageing": "aging",
    "whilst": "while",
    "amongst": "among",
    "travelled": "traveled",
    "travelling": "traveling",
    "traveller": "traveler",
    "travellers": "travelers",
    "cancelled": "canceled",
    "cancelling": "canceling",
    "modelled": "modeled",
    "modelling": "modeling",
    "modeller": "modeler",
    "labelled": "labeled",
    "labelling": "labeling",
    "signalled": "signaled",
    "signalling": "signaling",
    "levelled": "leveled",
    "levelling": "leveling",
    "channelled": "channeled",
    "channelling": "channeling",
    "tunnelled": "tunneled",
    "tunnelling": "tunneling",
    "totalled": "totaled",
    "totalling": "totaling",
    "fuelled": "fueled",
    "fuelling": "fueling",
    "marshalled": "marshaled",
    "marshalling": "marshaling",
    "counselled": "counseled",
    "dialled": "dialed",
    "dialling": "dialing",
    "fulfil": "fulfill",
    "fulfils": "fulfills",
    "enrol": "enroll",
    "enrols": "enrolls",
    "practise": "practice",
    "practised": "practiced",
    "practising": "practicing",
    "programme": "program",
    "programmes": "programs",
    "storey": "story",
    "storeys": "stories",
    "tyre": "tire",
    "tyres": "tires",
    "kerb": "curb",
    "kerbs": "curbs",
    "analyse": "analyze",
    "analysed": "analyzed",
    "analysing": "analyzing",
    "analyser": "analyzer",
    "analysers": "analyzers",
    "paralyse": "paralyze",
    "catalyse": "catalyze",
}

# Verbs Americans spell with -ize. Each stem matches -ise, -ised, -ises, -ising, -isation(s),
# -iser(s) and -isable. Stems are whole words, so "realistic" is not "realise".
IZE = [
    "apolog",
    "author",
    "capital",
    "categor",
    "central",
    "character",
    "civil",
    "critic",
    "custom",
    "digit",
    "emphas",
    "energ",
    "equal",
    "final",
    "general",
    "harmon",
    "hybrid",
    "ideal",
    "initial",
    "ital",
    "legal",
    "legitim",
    "local",
    "magnet",
    "maxim",
    "memor",
    "minim",
    "mobil",
    "modern",
    "monet",
    "natural",
    "neutral",
    "normal",
    "optim",
    "organ",
    "parameter",
    "penal",
    "personal",
    "polar",
    "priorit",
    "privat",
    "quant",
    "random",
    "rational",
    "real",
    "recogn",
    "regular",
    "sanit",
    "serial",
    "special",
    "stabil",
    "standard",
    "summar",
    "symbol",
    "synchron",
    "theor",
    "token",
    "trivial",
    "util",
    "vector",
    "virtual",
    "visual",
    "vocal",
]
IZE_ENDINGS = r"(?:e|ed|es|ing|ation|ations|er|ers|able)"
IZE_RE = re.compile(rf"^(?:{'|'.join(sorted(set(IZE)))})is{IZE_ENDINGS}$")

# Lines that keep a British spelling on purpose: (path, text on the line, why).
ALLOWED = [
    ("docs/contributing.md", "(not *fibre*)", "the policy names the spelling it rules out"),
    ("docs/contributing.md", "`FibreError`", "the policy shows how identifiers are split"),
    ("docs/contributing.md", "both give *fibre*", "the policy shows how identifiers are split"),
]

SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".dxf", ".ico", ".woff", ".woff2"}
SKIP_FILES = {"uv.lock", "tests/test_spelling.py"}

WORD_RE = re.compile(r"[A-Za-z]+")
CAMEL_RE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
TICKS_RE = re.compile(r"`[^`\n]*`")


def american(word: str) -> str | None:
    """The American spelling of ``word``, or ``None`` when it isn't a British one."""
    w = word.lower()
    if w in WORDS:
        return WORDS[w]
    if IZE_RE.match(w):
        return re.sub(r"is(?=e|ed|es|ing|ation|er|able)", "iz", w, count=1)
    for gb, us in STEMS.items():
        if gb in w:
            return w.replace(gb, us)
    return None


def words(line: str):
    """Every word in ``line``, with snake_case and CamelCase identifiers split into words."""
    for token in WORD_RE.findall(line):
        yield token
        parts = CAMEL_RE.findall(token)
        if len(parts) > 1:
            yield from parts


def tracked_files():
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    for name in out.split("\0"):
        vendored = name.endswith(".min.js")  # third-party code, minified
        if not name or name in SKIP_FILES or vendored or Path(name).suffix.lower() in SKIP_SUFFIXES:
            continue
        path = ROOT / name
        if path.is_file():
            yield name, path


def changelog_lines(text: str):
    """The changelog's lines without code spans: an entry names the API as it was then
    (``cabling.catalogue``), so only its prose is checked."""
    for line in text.splitlines():
        yield TICKS_RE.sub("", line)


def british(name: str, text: str):
    allowed = [(text_, why) for path, text_, why in ALLOWED if path == name]
    lines = changelog_lines(text) if name == "CHANGELOG.md" else text.splitlines()
    for number, line in enumerate(lines, 1):
        if any(a in line for a, _ in allowed):
            continue
        for word in words(line):
            us = american(word)
            if us:
                yield f"{name}:{number}: {word!r} -> {us!r}"


@pytest.mark.parametrize(
    ("word", "us"),
    [
        ("fibre", "fiber"),
        ("Fibres", "fibers"),
        ("millimetres", "millimeters"),
        ("colourway", "colorway"),
        ("catalogue", "catalog"),
        ("summarised", "summarized"),
        ("utilisation", "utilization"),
        ("labelled", "labeled"),
        ("grey", "gray"),
        ("centred", "centered"),
        ("ageing", "aging"),
    ],
)
def test_british_spellings_are_found(word, us):
    assert american(word) == us


@pytest.mark.parametrize(
    "word",
    ["fiber", "meter", "color", "center", "catalog", "realistic", "analyses", "emphasis",
     "otherwise", "precise", "promise", "exercise", "parameter", "labeled", "geometry"],
)  # fmt: skip
def test_american_spellings_pass(word):
    assert american(word) is None


def test_identifiers_are_split_into_words():
    assert {"fibre", "loss", "db"} <= set(words("p.fibre_loss_db"))
    assert {"Fibre", "Error"} <= set(words("class FibreError"))


def test_repository_uses_american_spelling():
    found = []
    for name, path in tracked_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        found += british(name, text)
    assert not found, "Use American spelling (see docs/contributing.md):\n" + "\n".join(found)
