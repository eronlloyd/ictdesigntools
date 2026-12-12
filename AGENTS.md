# Instructions for coding agents

Follow the coding standard in [docs/contributing.md](docs/contributing.md#coding-standard). It
applies to agents and people alike, and CI enforces its ruff rules on every pull request.

Before you commit:

```sh
uv run ruff check --fix .
uv run ruff format .
uv run python scripts/typecheck.py
uv run pytest -q
```

- Keep the core free of runtime dependencies; import optional ones inside the function.
- Put the unit in every quantity's name (`length_km`, `loss_db`).
- Put reference data in `src/ictdesigntools/data/*.toml`, with a `source` on every row.
- Add tests and a changelog line under *Unreleased* with every change.
- Every code example in the docs must be runnable and correct as a reader would run it: no
  imports from `examples/` or `sys.path` tricks, imports in every `python` block, exact output
  ([documentation](docs/contributing.md#documentation)). `tests/test_docs.py` runs them all.
- End each milestone with a post on the docs blog and an update to the roadmap: see
  [milestone posts](docs/contributing.md#milestone-posts). Every package should have a post
  too ([feature posts](docs/contributing.md#feature-posts)), and every post carries a tag for
  each package it shows ([package tags](docs/contributing.md#package-tags)).
- Cross link: the first mention of a module, data file, guide or post links to it, and related
  posts link both ways ([cross linking](docs/contributing.md#cross-linking)).
- Use American spelling in code, data and docs (*fiber*, *meter*, *color*, *catalog*);
  `tests/test_spelling.py` enforces it.
- Don't silence a ruff finding without a reason: `# noqa: CODE (why)`.
- Keep issues current: after each pull request, tick the boxes it completes in every issue it
  touches, and say in the issue what is still open
  ([issues and pull requests](docs/contributing.md#issues-and-pull-requests)).
