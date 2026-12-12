"""Save drawings and load them back, to keep each issue of a drawing and compare it later.

A drawing's model (its shapes, groups, components, styles and layers, and each part's
``Meta``) is written as JSON, the standard library only. ``save`` keeps an issued revision
exactly as it was drawn: regenerate a drawing from its design after the library changes and
it may draw a little differently, but the stored revision doesn't, so ``draw.diff.compare``
of two stored revisions shows only what the design changed.

The JSON is canonical: keys sorted, numbers rounded to a millionth of a drawing unit, fields
left at their defaults left out, components written once. The same drawing always gives the
same bytes, so its SHA-256 (``content_hash``) identifies it: a document system can tell an
unchanged drawing without reading it, and a revision can name the one before it.

A stored file has a header and the drawing::

    {"format": "ictdesigntools.drawing", "schema": 2, "library": "0.3.2",
     "hash": "sha256:…", "revision": {"name": "B", "issued": "2026-12-09", …},
     "drawing": {…}}

``schema`` is the version of the layout of ``drawing``: a file of an older schema is
migrated when read, and one of a newer schema is refused, with the library version that wrote
it. The model can also ride inside an SVG it was drawn as (``svg_with_model``), so an issued
SVG can be compared shape by shape later, not only as a picture.

>>> from ictdesigntools.draw import Drawing, Rect, Text
>>> d = Drawing(title="Panel").add(Rect(0, 0, 482.6, 44.45, stroke="#000"),
...                                Text(241.3, 22.2, "A", 8))
>>> text = dumps(d, Revision("A", issued="2026-12-09"))
>>> back = loads(text)
>>> back.drawing.items == d.items, back.revision.name, back.hash == content_hash(d)
(True, 'A', True)
"""

import hashlib
import json
import re
from dataclasses import MISSING, dataclass, fields, is_dataclass
from pathlib import Path
from typing import Any

from ..errors import ICTDesignError
from .drawing import Drawing, Layer
from .shapes import (
    Arc,
    Circle,
    Component,
    Dim,
    Earth,
    Group,
    Hatch,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Style,
    Text,
    Use,
)
from .transform import Transform

FORMAT = "ictdesigntools.drawing"
SCHEMA = 2
DIGITS = 6  # decimal places kept: a millionth of a drawing unit

# Every type a stored drawing holds, by the name it is written under. Renaming a class means
# keeping its old name here (and a migration) so files written before still read.
TYPES = {cls.__name__: cls for cls in (
    Rect, Circle, Ring, Polygon, Polyline, Arc, Line, Text, Dim, Earth, Group, Use,
    Meta, Hatch, Style, Layer, Transform,
)}  # fmt: skip


class StoreError(ICTDesignError):
    """A stored drawing that can't be read: not one, damaged, or of a newer schema."""


@dataclass(frozen=True, slots=True)
class Revision:
    """What an issue of a drawing is: its ``name`` (``"B"``, ``"P03"``), when it was
    ``issued`` (an ISO 8601 date), ``by`` whom, a ``note`` on what changed, and the hash of
    the revision it follows, ``parent``, so revisions form a chain."""

    name: str = ""
    issued: str = ""
    by: str = ""
    note: str = ""
    parent: str = ""


@dataclass(frozen=True, slots=True)
class Stored:
    """A drawing as read back: the ``drawing``, its ``revision``, the ``hash`` of its
    content, the ``schema`` it was written in and the ``library`` version that wrote it."""

    drawing: Drawing
    revision: Revision = Revision()
    hash: str = ""
    schema: int = SCHEMA
    library: str = ""


# --- writing -----------------------------------------------------------------------------------


def _number(v: float):
    """A number as stored: rounded, and whole numbers without a decimal point."""
    r = round(float(v), DIGITS)
    if r == 0:
        return 0
    return int(r) if r.is_integer() else r


def _value(v):
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, int | float):
        return _number(v)
    if isinstance(v, tuple | list):
        return [_value(x) for x in v]
    if isinstance(v, Component):
        return v.name  # placed by name; written once under "components"
    if is_dataclass(v):
        return _node(v)
    raise StoreError(f"Can't store a {type(v).__name__}; a drawing holds shapes, groups and "
                     "components of draw.shapes.")  # fmt: skip


def _node(obj) -> dict:
    """A shape, group or setting as a dict: its type and the fields not at their default."""
    name = type(obj).__name__
    if TYPES.get(name) is not type(obj):
        raise StoreError(f"Can't store a {name}; a drawing holds shapes, groups and components "
                         "of draw.shapes.")  # fmt: skip
    out = {"type": name}
    for f in fields(obj):
        v = getattr(obj, f.name)
        default = f.default if f.default is not MISSING else MISSING
        if default is not MISSING and v == default:
            continue
        out[f.name] = _value(v)
    return out


def to_dict(drawing: Drawing) -> dict:
    """The drawing's model as plain data (lists, dicts, strings and numbers), canonical: the
    same drawing always gives the same data.

    >>> from ictdesigntools.draw import Drawing, Line
    >>> to_dict(Drawing().add(Line(0, 0, 10, 0)))["items"]
    [{'type': 'Line', 'x1': 0, 'x2': 10, 'y1': 0, 'y2': 0}]
    """
    out: dict = {"view": _value(drawing.view), "items": [_value(it) for it in drawing.items]}
    defaults = Drawing()
    for name in ("title", "desc", "units", "stroke", "font"):
        v = getattr(drawing, name)
        if v != getattr(defaults, name):
            out[name] = _value(v)
    if drawing.layers:  # a list: layers stack in the order they're declared
        out["layers"] = [{"name": k, **_node(v)} for k, v in drawing.layers.items()]
    if drawing.styles:
        out["styles"] = {k: _node(v) for k, v in drawing.styles.items()}
    components = drawing.components()
    if components:
        out["components"] = [_component(c) for c in components]
    return json.loads(_canonical(out))  # sorted keys, as hashed


def _component(c: Component) -> dict:
    out = {"name": c.name, "items": [_value(it) for it in c.items]}
    if c.title:
        out["title"] = c.title
    return out


def _canonical(data) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_hash(drawing: Drawing) -> str:
    """``"sha256:…"`` of the drawing's canonical model: equal for drawings that store alike,
    whatever their revision header."""
    return "sha256:" + hashlib.sha256(_canonical(to_dict(drawing)).encode()).hexdigest()


def dumps(drawing: Drawing, revision: Revision | None = None, *, indent: int | None = None) -> str:
    """The drawing as a stored JSON document, with its header. ``indent`` pretty-prints it
    (the hash is of the canonical form either way)."""
    from .. import __version__

    body = to_dict(drawing)
    doc = {
        "format": FORMAT,
        "schema": SCHEMA,
        "library": __version__,
        "hash": "sha256:" + hashlib.sha256(_canonical(body).encode()).hexdigest(),
        "drawing": body,
    }
    if revision and revision != Revision():
        doc["revision"] = {f.name: getattr(revision, f.name) for f in fields(revision)
                           if getattr(revision, f.name)}  # fmt: skip
    if indent is None:
        return _canonical(doc)
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, indent=indent)


def save(drawing: Drawing, path: str | Path, revision: Revision | None = None) -> Path:
    """Write the drawing to ``path`` as stored JSON (``.json``), or, for ``.svg``, as an SVG
    file that carries its model (``svg_with_model``). Returns the path."""
    path = Path(path)
    if path.suffix.lower() == ".svg":
        path.write_bytes(svg_with_model(drawing, revision))
    else:
        path.write_text(dumps(drawing, revision, indent=1) + "\n", encoding="utf-8")
    return path


# --- reading -----------------------------------------------------------------------------------


def _decode(v):
    if isinstance(v, list):
        return tuple(_decode(x) for x in v)
    if isinstance(v, dict):
        return _build(v)
    return v


def _build(data: dict, components: dict[str, Component] | None = None):
    kind = data.get("type")
    cls = TYPES.get(kind)
    if cls is None:
        raise StoreError(f"Unknown type {kind!r} in a stored drawing; it may have been written by "
                         "a newer version of ictdesigntools.")  # fmt: skip
    kw: dict[str, Any] = {}
    for f in fields(cls):
        if f.name not in data:
            continue
        v = data[f.name]
        if f.name == "component" and cls is Use:
            if components is None or v not in components:
                raise StoreError(f"A placed component {v!r} is not among the drawing's "
                                 "components.")  # fmt: skip
            kw[f.name] = components[v]
        elif f.name == "items":
            kw[f.name] = tuple(_build(x, components) for x in v)
        else:
            kw[f.name] = _decode(v)
    unknown = set(data) - {f.name for f in fields(cls)} - {"type"}
    if unknown:
        raise StoreError(f"A stored {kind} has fields this version doesn't know: "
                         f"{', '.join(sorted(unknown))}.")  # fmt: skip
    try:
        return cls(**kw)
    except TypeError as e:
        raise StoreError(f"A stored {kind} is incomplete: {e}") from e


def from_dict(data: dict) -> Drawing:
    """The drawing from its model as ``to_dict`` gives it."""
    components: dict[str, Component] = {}
    for c in data.get("components", ()):
        components[c["name"]] = Component(c["name"], tuple(_build(x, components)
                                                            for x in c["items"]),
                                          c.get("title", ""))  # fmt: skip
    d = Drawing(view=tuple(data.get("view", (0, 0, 100, 100))))
    for name in ("title", "desc", "units", "stroke", "font"):
        if name in data:
            setattr(d, name, data[name])
    d.layers = {lay["name"]: _build({k: v for k, v in lay.items() if k != "name"})
                for lay in data.get("layers", ())}  # fmt: skip
    d.styles = {k: _build(v) for k, v in data.get("styles", {}).items()}
    d.items = [_build(x, components) for x in data.get("items", ())]
    return d


# Migrations from each older schema to the next: a function of the "drawing" data. Add one
# here whenever SCHEMA goes up, so every file ever written still reads.
def _schema_2(data):
    """Schema 1 to 2 (API consistency, #240): a ``Line`` and a ``Ring`` store their color as
    ``stroke``, and a ``Dim`` and an ``Earth`` that left out their layer were on ``DIM`` and
    ``EARTH``, which are no longer the defaults."""
    if isinstance(data, list):
        return [_schema_2(v) for v in data]
    if not isinstance(data, dict):
        return data
    data = {k: _schema_2(v) for k, v in data.items()}
    kind = data.get("type")
    if kind in ("Line", "Ring") and "color" in data:
        data["stroke"] = data.pop("color")
    elif kind in ("Dim", "Earth") and "layer" not in data:
        data["layer"] = kind.upper() if kind == "Earth" else "DIM"
    return data


MIGRATIONS: dict[int, object] = {1: _schema_2}


def loads(text: str) -> Stored:
    """A stored drawing from its JSON text (or an SVG that carries one).

    Raises
    ------
    StoreError
        The text is not a stored drawing, its content doesn't match its hash (it was edited
        by hand or damaged), or it was written in a newer schema than this version reads.
    """
    if text.lstrip().startswith("<"):
        text = _model_in_svg(text)
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as e:
        raise StoreError(f"Not a stored drawing: {e}") from e
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise StoreError(f"Not a stored drawing: its format is not {FORMAT!r}.")
    schema = doc.get("schema")
    if not isinstance(schema, int) or schema > SCHEMA:
        raise StoreError(f"This drawing is in schema {schema}, written by ictdesigntools "
                         f"{doc.get('library', '?')}; this version reads up to schema "
                         f"{SCHEMA}. Upgrade ictdesigntools to read it.")  # fmt: skip
    body = doc.get("drawing", {})
    # The hash names the file as it was written, so it still matches after the library moves on.
    digest = "sha256:" + hashlib.sha256(_canonical(body).encode()).hexdigest()
    if doc.get("hash") and doc["hash"] != digest:
        raise StoreError("The drawing doesn't match its hash: it was changed after it was "
                         "saved, or damaged.")  # fmt: skip
    for version in range(schema, SCHEMA):
        body = MIGRATIONS[version](body)
    revision = Revision(**{k: str(v) for k, v in doc.get("revision", {}).items()
                           if k in Revision.__dataclass_fields__})  # fmt: skip
    return Stored(from_dict(body), revision, digest, schema, str(doc.get("library", "")))


def load(path: str | Path) -> Stored:
    """A stored drawing from a ``.json`` file, or an ``.svg`` that carries its model."""
    return loads(Path(path).read_text(encoding="utf-8"))


# --- inside an SVG ----------------------------------------------------------------------------

_METADATA = re.compile(r'<metadata id="ictdesigntools-model"><!\[CDATA\[(.*?)\]\]></metadata>',
                       re.S)  # fmt: skip


def svg_with_model(drawing: Drawing, revision: Revision | None = None) -> bytes:
    """A standalone SVG file of the drawing that also carries its stored model, in a
    ``<metadata>`` element viewers ignore, so ``load`` reads the drawing back from it."""
    from .svg import svg_file

    svg = svg_file(drawing).decode("utf-8")
    model = dumps(drawing, revision).replace("]]>", "]]]]><![CDATA[>")
    block = f'<metadata id="ictdesigntools-model"><![CDATA[{model}]]></metadata>'
    head = svg.index(">", svg.index("<svg")) + 1
    return (svg[:head] + block + svg[head:]).encode("utf-8")


def _model_in_svg(svg: str) -> str:
    m = _METADATA.search(svg)
    if not m:
        raise StoreError("This SVG doesn't carry a drawing's model; save it with "
                         "draw.store.save(drawing, 'name.svg').")  # fmt: skip
    return m.group(1).replace("]]]]><![CDATA[>", "]]>")
