# Contributing

Contributions are welcome through pull requests on
[GitHub](https://github.com/eronlloyd/ictdesigntools).

## Set up

```sh
git clone https://github.com/eronlloyd/ictdesigntools
cd ictdesigntools
uv sync
uv run pytest -q
```

## Coding standard

This standard applies to every contributor, human or agent. Ruff enforces the mechanical part
of it, configured in `pyproject.toml`, and CI runs the same checks on every pull request. Before
you push:

```sh
uv run ruff check .
uv run ruff format .
uv run pytest -q
```

`uv run ruff check --fix .` fixes most findings. Ruff's version is pinned in `uv.lock`, so use
`uv run ruff`, not a global install, or your results can differ from CI's.

### What ruff checks

| Rules | What they catch |
| --- | --- |
| `E`, `W`, `F` | Style errors and real mistakes: unused names, undefined names, shadowing |
| `I` | Import order: standard library, third party, then this package |
| `B`, `PIE`, `SIM`, `C4` | Likely bugs and needless code: mutable defaults, needless `else`, comprehensions |
| `UP` | Syntax older than Python 3.14 |
| `N` | PEP 8 names. Single capitals for notation (`G` for a graph, `L` for a length) are allowed |
| `PT` | pytest style: tuple `parametrize` names, no asserts in `except` |
| `T20` | `print()` in the library. Scripts, examples and tests may print |
| `TID253` | An optional dependency (`ezdxf`, `reportlab`, `networkx`, `numpy`, `sympy`) imported at module level in the library |
| `RUF` | Unused unpacked names, `itertools.pairwise`, unused `noqa`, ambiguous `and`/`or` |

The rules left out, and why, are commented in `pyproject.toml`. Lines are 100 characters.
Code blocks in Markdown are formatted too, so keep `pycon` examples formatter-clean.

### Suppressing a finding

Prefer fixing the code. When a finding is wrong for one line, add `# noqa: CODE` with the
reason after it, such as `# noqa: B008 (the default is immutable)`. Never a bare `# noqa`, and never
a file-wide one. Hand-aligned tables may keep a trailing `# fmt: skip`.

### American spelling

Write American English everywhere: names, docstrings, comments, error messages, data files and
the documentation. One spelling keeps the key terms consistent and searchable, so it is always
*fiber* (not *fibre*), *meter*, *liter*, *center*, *color*, *gray*, *aluminum*, *catalog*,
*neighbor*, *modeled*, *labeled*, and *-ize* verbs (*summarize*, *utilization*).

Ruff has no spelling rule, so `tests/test_spelling.py` checks it with the rest of the tests. It
reads every tracked text file, splits identifiers into words (`fibre_loss_db` and `FibreError`
both give *fibre*) and fails on any British spelling it knows, with the American one to use.
When a British spelling must stay as written, such as the exact title of a published standard
or a name defined by another project, add the line to `ALLOWED` in that test with the reason.
Add a word to its lists when you find one it misses.

### Conventions ruff can't check

These are how the library is already written. Reviewers check them.

- **No runtime dependencies.** The core uses only the standard library. PDF and DXF output,
  and anything else optional, import their dependency inside the function that needs it, and
  raise an `ImportError` that names the extra to install (see `draw/dxf.py`).
- **Units in every name.** `length_km`, `loss_db`, `od_mm`: see
  [units and naming](topics/units.md). Work in metric; imperial is for input and display.
- **Cited data in TOML.** Reference values live in `ictdesigntools/data`, one file per product
  family or published table, with a `source` on every row. Never type a table into a `.py`
  file. See [reference data and citations](topics/data.md).
- **Locality of concern.** A module owns its data file, its errors and its drawing helpers.
  The module that reads a data file is the only one that knows its layout; others call its
  functions. Keep a feature in one module, or one subpackage, rather than spread across
  layers, and put its tests in the matching `tests/test_<module>.py`.
- **Frozen values.** Inputs and results are `@dataclass(frozen=True, slots=True)`. A plain
  `@dataclass` is for a model you build up step by step (`Drawing`, `Layout`, `Rack`).
- **Clear errors.** A module that validates input raises its own subclass of `ValueError`
  (`FiberError`, `GridError`), with a message that says what is wrong and how to fix it.
- **NetBox names.** Racks, ports, cables and their fields follow the NetBox DCIM model.
- **Public API.** A name without a leading underscore is public: give it type hints and a
  docstring. Where a module has `__all__`, keep it grouped by topic.
- **NumPy docstrings.** A one-line summary, then `Parameters`, `Returns`, `Raises` and
  `Examples` as they apply. Examples are `>>>` doctests, run in CI, so their output is exact.
- **Tests and changelog.** Every change adds tests and a line under *Unreleased* in
  `CHANGELOG.md`.

## Data

Cite every row, as described in [reference data and citations](topics/data.md).

## Documentation

The documentation is built with [Zensical](https://zensical.org/) from `docs/` and the
docstrings:

```sh
uv sync --group docs
uv run zensical serve
```

- After adding or removing a module, run `uv run python scripts/docs_reference.py` to update
  the API reference pages and navigation. CI checks that they're up to date.
- Examples in `pycon` code blocks are run as tests, so keep their output exact.
- Images in the docs are drawn by the scripts in `examples/`. After a change that alters a
  drawing, run `uv run python scripts/docs_images.py` to redraw them. The tests fail while any
  image is out of date, and they also run every example script.

## Releases

See [RELEASING.md](https://github.com/eronlloyd/ictdesigntools/blob/main/RELEASING.md).
