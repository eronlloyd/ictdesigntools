"""Read OTDR trace files (Telcordia SR-4731 ``.sor``, versions 1 and 2) into plain values.

``read()`` takes a path, ``bytes`` or a binary file and gives a frozen ``Trace``: the settings,
the instrument, the event table and the samples, every quantity with its unit in its name.
``read_many()`` reads a batch, in one process or several, and can hand back each failure as a
value instead of stopping. ``Trace.to_dict()`` and ``to_json()`` give JSON-safe values for a
pipeline, the same bytes for the same file every time. ``write()`` turns a trace back into a
file, byte for byte when nothing changed, and ``synthetic()`` makes a license-clean trace of a
designed channel (``synthesize()`` from a list of events), the same bytes for the same seed.
``compare()`` accepts an installed link: it checks a trace's events against the design and
names what fails, with the trace from the other end and at a second wavelength if you have them.

Damaged input always raises ``OtdrError``, which names the block and the byte where reading
stopped, never another exception, a hang or a partial trace. Unknown blocks are kept as bytes
in ``Trace.raw`` and listed in ``Trace.warnings``.

The reader is written clean-room (see docs/contributing.md). It knows no byte layout itself:
it walks the field table ``data/sor.toml``, where every row cites its source and has a status.
Until a field is confirmed by two independent sources, it is listed in ``Trace.unconfirmed``.
``Layout.from_toml()`` reads a table of your own, for a vendor's variant or a test.

Field descriptions credit `sor-format <https://github.com/otdrmaster/sor-format>`_
(CC BY 4.0) and `OpenSOD <https://github.com/BaldrAI/OpenSOD>`_ and its OTDRFile
(Apache-2.0), as the table's rows record.

>>> from ictdesigntools.optical import otdr
>>> t = otdr.synthesize([otdr.SyntheticEvent(1000.0, loss_db=0.1)], 2000.0, seed=1)
>>> [(round(e.position_m), e.kind, e.loss_db) for e in t.events]
[(1000, 'non-reflective', 0.1), (2000, 'reflective', 0.0)]
>>> t.events[-1].kinds
('reflective', 'end of fiber')
>>> otdr.read(otdr.write(t)) == t
True
>>> try:
...     otdr.read(b"")
... except otdr.OtdrError as exc:
...     print(exc)
the file is empty (at byte 0)
"""

import os
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from typing import BinaryIO, Literal

from . import _decode, _encode
from ._analyze import Analysis, Section, analyze
from ._compare import Comparison, Match, Problem, compare
from ._layout import Layout, library_layout
from ._model import SCHEMA, Block, Event, Instrument, OtdrError, Trace
from ._synthetic import SyntheticEvent, synthesize, synthetic

__all__ = [
    "read", "read_many", "write", "Trace", "Event", "Instrument", "Block", "OtdrError", "Layout",
    "SCHEMA", "MAX_FILE_BYTES",
    "synthetic", "synthesize", "SyntheticEvent", "compare", "Comparison", "Match", "Problem",
    "analyze", "Analysis", "Section",
]  # fmt: skip

MAX_FILE_BYTES = _decode.MAX_FILE_BYTES

type Source = str | os.PathLike[str] | bytes | bytearray | memoryview | BinaryIO


def read(source: Source, *, samples: bool = True, strict: bool = False, quirks: bool = True,
         layout: Layout | None = None) -> Trace:  # fmt: skip
    """Read one trace file.

    Parameters
    ----------
    source
        A path, the file's bytes, or a binary file object open for reading.
    samples
        False to skip the samples and read only the settings and events, which is faster.
    strict
        True to raise on what is otherwise a warning: a checksum mismatch, or a directory whose
        block sizes don't fit the file.
    quirks
        False to return the values as written, without the vendor corrections the table names.
    layout
        A field table of your own; the library's ``data/sor.toml`` by default.

    Returns
    -------
    Trace

    Raises
    ------
    OtdrError
        The file is damaged, truncated, larger than 16 MiB, of a version the table does not know,
        or there is no field table yet.
    """
    name = _name(source)
    try:
        table = layout if layout is not None else library_layout()
        data = _bytes(source)
        return _decode.decode(data, table, samples=samples, strict=strict, quirks=quirks)
    except OtdrError as exc:
        raise (exc.with_source(name) if name else exc) from None
    except (OSError, MemoryError) as exc:
        raise OtdrError(f"can't read the file: {exc}", source=name) from exc
    except Exception as exc:  # a promise to callers: only OtdrError escapes
        raise OtdrError(f"the reader failed on this file ({type(exc).__name__}: {exc}); "
                        "please report it with the file", source=name) from exc  # fmt: skip


def write(trace: Trace, path: str | os.PathLike[str] | None = None, *,
          layout: Layout | None = None) -> bytes:  # fmt: skip
    """The bytes of a trace file for ``trace``, saved to ``path`` when one is given.

    A trace that was read and not changed is written back byte for byte. Blocks whose values
    changed, and traces built by ``synthetic()``, are encoded from the field table, with the
    directory's sizes and the checksum worked out again. Unknown blocks are written as read.

    Raises
    ------
    OtdrError
        A value doesn't fit its field, or the trace was read with ``samples=False``.
    """
    data = _encode.write_trace(trace, layout if layout is not None else library_layout())
    if path is not None:
        with open(path, "wb") as f:
            f.write(data)
    return data


def read_many(sources: Iterable[Source], *, processes: int | None = None,
              errors: Literal["raise", "return"] = "raise", samples: bool = True,
              strict: bool = False, quirks: bool = True,
              layout: Layout | None = None) -> Iterator[Trace | OtdrError]:  # fmt: skip
    """Read many trace files, in order, for a batch job or a pipeline.

    Parameters
    ----------
    sources
        Paths, bytes or file objects, as ``read()`` takes. With ``processes``, give paths or
        bytes: file objects can't be sent to another process.
    processes
        How many worker processes to read with; None or 1 reads in this process.
    errors
        ``"raise"`` to stop at the first bad file, ``"return"`` to yield its ``OtdrError`` in its
        place and go on.
    samples, strict, quirks, layout
        As for ``read()``.

    Yields
    ------
    Trace or OtdrError
        One per source, in the order given.
    """
    if errors not in ("raise", "return"):
        raise ValueError('errors must be "raise" or "return".')
    one = partial(_read_one, samples=samples, strict=strict, quirks=quirks, layout=layout)
    if not processes or processes <= 1:
        results: Iterator[Trace | OtdrError] = map(one, sources)
        for result in results:
            if isinstance(result, OtdrError) and errors == "raise":
                raise result
            yield result
        return
    with ProcessPoolExecutor(max_workers=processes) as pool:
        for result in pool.map(one, sources, chunksize=16):
            if isinstance(result, OtdrError) and errors == "raise":
                raise result
            yield result


def _read_one(source: Source, **kwargs) -> Trace | OtdrError:
    try:
        return read(source, **kwargs)
    except OtdrError as exc:
        return exc


def _name(source: Source) -> str | None:
    if isinstance(source, str | os.PathLike):
        return os.fsdecode(source)
    name = getattr(source, "name", None)
    return name if isinstance(name, str) else None


def _bytes(source: Source) -> bytes:
    if isinstance(source, bytes):
        data = source
    elif isinstance(source, bytearray | memoryview):
        data = bytes(source)
    elif isinstance(source, str | os.PathLike):
        size = os.stat(source).st_size
        if size > MAX_FILE_BYTES:
            raise OtdrError(f"the file is {size} bytes; the reader takes up to "
                            f"{MAX_FILE_BYTES} (16 MiB)")  # fmt: skip
        with open(source, "rb") as f:
            data = f.read(MAX_FILE_BYTES + 1)
    elif hasattr(source, "read"):
        data = source.read(MAX_FILE_BYTES + 1)
        if not isinstance(data, bytes | bytearray):
            raise OtdrError("the file object gave text: open it in binary mode ('rb')")
        data = bytes(data)
    else:
        raise OtdrError(f"read() takes a path, bytes or a binary file, not "
                        f"{type(source).__name__}")  # fmt: skip
    return data
