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
uv run python scripts/typecheck.py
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
| `TID253` | An optional dependency (`ezdxf`, `matplotlib`, `PIL`, `reportlab`, `networkx`, `numpy`, `sympy`) imported at module level in the library |
| `RUF` | Unused unpacked names, `itertools.pairwise`, unused `noqa`, ambiguous `and`/`or` |

The rules left out, and why, are commented in `pyproject.toml`. Lines are 100 characters.
Code blocks in Markdown are formatted too, so keep `pycon` examples formatter-clean.

### Type checking

The package ships `py.typed`, so its annotations are a promise to anyone who type-checks
against it. CI runs mypy, configured in `pyproject.toml`, through `scripts/typecheck.py`, which
compares each file's errors with `scripts/mypy_baseline.txt`. The baseline counts the errors
in code written before the check, and it may only shrink:

- A new type error fails CI. Fix it; don't add it to the baseline.
- A fixed one fails too, until you lower the baseline in the same pull request with
  `uv run python scripts/typecheck.py --update`.

`uv run mypy` lists the errors themselves. Annotate every public function's parameters and
return value.

### Private names

A name that starts with `_` is private to its package (`spaces`, `draw`, `cabling`, …). Modules
of the same package may share it; another package may not import it, and
`tests/test_imports.py` fails if one does. When another package needs a helper, make it public,
with a docstring, where it belongs: plan geometry is in `geometry.plan`, for example.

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

### Clean room: OTDR files

The `.sor` reader is built clean room ([#153](https://github.com/eronlloyd/ictdesigntools/issues/153)).
A researcher writes `data/sor.toml` from allowed inputs only; the
implementer codes `optical/otdr/` against the merged table, never the researcher's notes.

- **Allowed:** OpenSOD and OTDRFile (Apache-2.0), sor-format (CC BY 4.0), Wikipedia, vendor
  manuals and knowledge-base pages, the bytes of sample files, what Fiberizer or another vendor
  program shows, and other parsers' output run as black boxes outside the repository.
- **Forbidden:** SR-4731 itself and any summary of it; the source, tests and issue threads of
  pyOTDR, cljotdr, pubOTDR, otdrs and otdrparser; code from a project whose license is not
  Apache-2.0 compatible.
- A row is `confirmed` only when two independent sources agree and one of them is file bytes.
- Every commit that touches `data/sor.toml` or `optical/otdr/` ends with a
  `Clean-room-inputs:` trailer listing what was read.

## Visual tests

`tests/test_draw_visual.py` draws a set of reference drawings (every shape, text, components,
layers, a theme, charts, a network, a sheet and a revision diff) as small PNGs and compares
them with the golden images in `tests/visual/`. A case fails when more than 0.2% of its pixels
change; the failure names the image it drew and an overlay of the two (gray in both, blue only
in the golden image, red only in the new one).

When a change is meant to alter how drawings look, regenerate the golden images, look at them,
and commit them with the change so the review shows the difference:

```sh
ICTDESIGNTOOLS_UPDATE_GOLDEN=1 uv run pytest tests/test_draw_visual.py
```

Add a case there for a new shape, output feature or look.

## Documentation

The documentation is built with [Zensical](https://zensical.org/) from `docs/` and the
docstrings:

```sh
uv sync --group docs
uv run zensical serve
```

- After adding or removing a module, run `uv run python scripts/docs_reference.py` to update
  the API reference pages and navigation. CI checks that they're up to date.
- Every code example in the docs must run as a reader would run it, and be correct: in a
  folder of their own with the package installed, not in a clone of the repository. Import
  only from `ictdesigntools` and its dependencies, never from `examples/` or through
  `sys.path`, and name a file the docs offer to download by its bare name (`hall-rev-A.json`),
  as it lands in the reader's folder. A `python` block runs on its own, so give it its
  imports, including around a `--8<--` snippet. Show output exactly as Python prints it.
- The tests run them: `pycon` sessions page by page, and `python` blocks one at a time (with
  their snippets filled in), each in an empty folder holding the files in
  `docs/blog/files/`. A block that shows another library (schemdraw, on its topic page) is
  left out.
- Images in the docs are drawn by the scripts in `examples/`. After a change that alters a
  drawing, run `uv run python scripts/docs_images.py` to redraw them. The tests fail while any
  image is out of date, and they also run every example script.

## Milestone posts

Every milestone ends with a post on the [blog](blog/index.md), so people who might use the
library can see what it does and where it's going. Write it as part of the milestone's
release (a progress update is welcome while a long milestone is under way):

- Put it in `docs/blog/posts/`, named `<date>-<version>-<topic>.md`, with front matter giving
  its `date`, `authors` (from `docs/blog/.authors.yml`), `categories` (`Milestones`, plus
  `Progress` for an update before the release) and a `slug`. Put `<!-- more -->` after the
  opening paragraph, which is the excerpt on the blog's index.
- Cover four things, each under its own heading: the milestone's **objectives**, the
  **functionality** it added, **sample code** with its output, and **graphical results**:
  drawings or charts made with the library.
- Write sample code as `pycon` sessions. Like every page in the docs, they're run as tests,
  so the output shown must be what the library returns.
- Draw the images with the library, from a function in `examples/blog/milestones.py` (or
  another example script) listed in `scripts/docs_images.py`, so they're redrawn when the code
  changes. Reusing an image from another page is fine.
- Update the [roadmap](roadmap.md) and its tracking issue
  ([#149](https://github.com/eronlloyd/ictdesigntools/issues/149)) to match.

## Cross linking

Link generously, as Django's documentation does, so a reader can always go one step deeper or
one step back:

- The first mention of a module, data file, guide or post on a page links to it: a module to
  its reference page, a data file to its page under *Data files*.
- A blog post links to the reference pages, how-to guides and tutorial it draws on, and to
  related posts; a guide or tutorial links back to the post that introduces its feature.
- Posts that build on each other link both ways, and every post ends with links to read on
  (**What's next** or **Learn more**).
- Use relative links to the `.md` file (`../../reference/cabling/splices.md`), so the build
  checks them: `tests/test_docs.py` fails on a link to a missing page, and the strict build on
  a missing anchor.

## Feature posts

Every package of the library (`pathways`, `cabling`, `optical`, `copper`, `spaces`, `network`,
`draw`, `parts`, `geometry`, `data`, and the `ictutils` command line, `cli`) should have at
least one post on the blog. Key features, chosen by the maintainer, get a *New features* post
of their own: what the feature is for, and enough code and output for a reader to understand
it. Name it `<date>-<feature>.md`, with the category `New features`, and:

- Open with the feature's purpose: the problem it solves and for whom. Credit and link any
  standard, proposal or prior work it follows.
- Walk through it in `pycon` sessions, as in a tutorial, explaining what each step shows.
- When it shows off the drawing engine, show its output: images drawn by an example script
  listed in `scripts/docs_images.py`, and any PDF it makes, written by the same script into
  `docs/blog/files/`.
- End with a **Learn more** section linking to the reference pages and guides for it.
- Show command-line use as `console` blocks: each `$ ictutils ...` line is run as a test and
  must print what the block shows (`...` stands for lines left out), and `$ echo $?` shows
  the exit code.

### Research posts

A *Research* post takes the library past a single feature, to a worked design problem from
practice: a drawing set, a study or a comparison, built from published sources and the
library's own models. Name it `<date>-<topic>.md`, with the category `Research`, and:

- Open with the question or brief, and cite and link the standards, vendor guides and other
  sources it relies on, saying which facts come from them and which are assumed.
- Show how the library answers it, in `pycon` sessions where code helps, and its output:
  images and any PDF drawn by an example script listed in `scripts/docs_images.py`.
- Say plainly where it stops: what is invented, unverified or left to a designer.
- End with a **Learn more** section, as a feature post does.

### Package tags

Tag every post, milestone posts included, with the packages it's about, by their names under
`src/ictdesigntools` (`cli` for the command line):

```yaml
tags:
  - spaces
  - draw
```

Tag a package only when the post shows it in code or drawings, not when it's just mentioned.
[Posts by package](blog/tags.md) lists the posts under each tag, and a table of the packages
still without one: take a package off that table when its first post goes up, and update the
proposed next post for it on the [roadmap](roadmap.md#blog-posts). `tests/test_docs.py` checks
that every post has a tag, that each tag is a package, and that every package has a post or is
on the table; the build rejects a tag missing from `tags_allowed` in `zensical.toml`.

### Living posts

A feature that keeps growing, such as `ictutils`, gets a *living post*: one post updated as
the feature grows, rather than a new post each time. Give it `date: created:` and `updated:`
in its front matter, say near the top that it's kept up to date, and end it with an
**Updates** list, newest first, noting what was added and when. Bump `updated` with each
change.

## Issues and pull requests

Issues track many small details, and they get lost unless the checklists stay current:

- A pull request names the issues it works on (`for #41`, or `closes #51` when it finishes one).
- When it merges, tick the boxes it completes in each of those issues. Tick an item only when
  it is on `main`, not when it is planned.
- Where a pull request finishes most of an issue, say in the issue what is still open, as a
  short checklist, rather than leaving the reader to work it out.
- Close an issue once every box is ticked, or move what is left to a new issue or a later
  milestone.

## Releases

See [RELEASING.md](https://github.com/eronlloyd/ictdesigntools/blob/main/RELEASING.md).
