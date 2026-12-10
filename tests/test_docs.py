"""The documentation stays true: its examples run, and the API reference is complete."""

import doctest
import importlib.util
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = sorted((ROOT / "docs").rglob("*.md"))
PYCON = re.compile(r"```pycon\n(.*?)```", re.S)


PYTHON = re.compile(r"^( *)```python\n(.*?)^\1```", re.S | re.M)
SNIPPET = re.compile(r'^--8<-- "([^":]+):(\w+)"$', re.M)
DOWNLOADS = ROOT / "docs" / "blog" / "files"


def reader_folder(tmp_path: Path, monkeypatch) -> None:
    """Run an example where a reader would: in a folder of their own, holding the files the
    docs offer to download, not in a clone of the repository."""
    for f in DOWNLOADS.iterdir():
        (tmp_path / f.name).symlink_to(f)
    monkeypatch.chdir(tmp_path)


def snippet(match: re.Match) -> str:
    text = (ROOT / match.group(1)).read_text()
    name = match.group(2)
    return text.split(f"# --8<-- [start:{name}]\n")[1].split(f"# --8<-- [end:{name}]")[0]


@pytest.mark.parametrize("page", [p for p in PAGES if "```pycon" in p.read_text()],
                         ids=lambda p: str(p.relative_to(ROOT)))  # fmt: skip
def test_examples_in_the_docs_run(page, tmp_path, monkeypatch):
    reader_folder(tmp_path, monkeypatch)
    text = "\n".join(PYCON.findall(page.read_text()))
    parser = doctest.DocTestParser()
    test = parser.get_doctest(text, {}, page.name, str(page), 0)
    runner = doctest.DocTestRunner(optionflags=doctest.ELLIPSIS)
    runner.run(test)
    assert runner.failures == 0, f"{runner.failures} example(s) failed in {page.name}"


@pytest.mark.parametrize("page", [p for p in PAGES if "```python" in p.read_text()],
                         ids=lambda p: str(p.relative_to(ROOT)))  # fmt: skip
def test_python_blocks_in_the_docs_run(page, tmp_path, monkeypatch):
    """Every python block, with its snippets filled in, runs on its own as a reader would
    paste it; blocks of another library (schemdraw, compared on a topic page) are left out."""
    reader_folder(tmp_path, monkeypatch)
    blocks = [textwrap.dedent(m.group(2)) for m in PYTHON.finditer(page.read_text())]
    ours = [b for b in blocks if "ictdesigntools" in b and "schemdraw" not in b]
    assert ours or blocks, "No python block found"
    for block in ours:
        code = SNIPPET.sub(snippet, block)
        exec(compile(code, f"{page.name} python block", "exec"), {"__name__": "__docs__"})


def test_api_reference_is_up_to_date():
    script = ROOT / "scripts" / "docs_reference.py"
    result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True,
                            text=True)  # fmt: skip
    assert result.returncode == 0, result.stdout


def test_release_notes_come_from_the_changelog():
    sys.path.insert(0, str(ROOT / "scripts"))
    from release_notes import notes

    text = "# Changelog\n\n## 0.2.0 (2026-01-02)\n\n### Added\n- B\n\n## 0.1.0 (2026-01-01)\n- A\n"
    assert notes("v0.2.0", text) == "### Added\n- B\n"
    assert notes("0.1.0", text) == "- A\n"
    with pytest.raises(SystemExit):
        notes("0.3.0", text)
    assert notes("0.3.1").strip()  # the real changelog has every released version


def test_docs_images_are_up_to_date():
    """The images in the docs are what the example scripts draw now
    (``python scripts/docs_images.py`` rewrites them)."""
    spec = importlib.util.spec_from_file_location("docs_images", ROOT / "scripts/docs_images.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0


@pytest.mark.parametrize(
    "script",
    [
        "channel/draw_channel.py",
        "racks/cabinet_views.py",
        "floor/data_hall.py",
        "catalog/make_catalog.py",
        "blog/milestones.py",
        "blog/splice_diagrams.py",
        "blog/assemblies.py",
        "blog/drawing_engine.py",
        "blog/layers.py",
        "schematic/single_line.py",
        "schematic/from_models.py",
        "schematic/feeder.py",
        "schematic/gallery.py",
        "schematic/class3.py",
        "schematic/bonding.py",
        "schematic/backbone.py",
        "schematic/network.py",
        "schematic/crossconnect.py",
        "schematic/ai_fabric.py",
        "capacity/plan.py",
        "charts/charts.py",
        "blog/visual_diff.py",
        "blog/storing_drawings.py",
    ],
)
def test_examples_run(script, tmp_path, monkeypatch):
    import runpy

    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    argv = [script, str(out / "channel.svg")] if "channel" in script else [script, str(out)]
    if "catalog" in script:
        argv = [script, str(ROOT / "examples/catalog/skus.toml"), str(out)]
    out.mkdir()
    monkeypatch.setattr("sys.argv", argv)
    code = None
    try:
        runpy.run_path(str(ROOT / "examples" / script), run_name="__main__")
    except SystemExit as exc:
        code = exc.code
    assert not code
    assert any(out.iterdir())


def test_class3_layers():
    """The Class 3 downloads show layers: a cabling view with bonding and notes switched off,
    and one PDF whose two pages share a switch per layer."""
    import importlib.util

    file = ROOT / "examples/schematic/class3.py"
    spec = importlib.util.spec_from_file_location("class3", file)
    class3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(class3)
    cabling = class3.drawings()["class3-telecom-cabling.svg"]
    assert not cabling.layer("power").visible and not cabling.layer("notes").visible
    assert cabling.layer("cabling").visible and cabling.items == class3.telecom().drawing().items
    pytest.importorskip("reportlab")
    pdf = class3.pdf()
    assert pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page ") == 2
    assert b"(Bonding)" in pdf and b"(Power)" in pdf


def _undocumented() -> set[str]:
    """Public modules, classes and functions with no docstring of their own."""
    import importlib
    import inspect
    import pkgutil

    import ictdesigntools as pkg

    found = set()
    for info in pkgutil.walk_packages(pkg.__path__, "ictdesigntools."):
        if any(p.startswith("_") for p in info.name.split(".")):
            continue
        m = importlib.import_module(info.name)
        if not (m.__doc__ or "").strip():
            found.add(info.name)
        for n in getattr(m, "__all__", None) or [n for n in vars(m) if not n.startswith("_")]:
            o = getattr(m, n, None)
            if not (inspect.isclass(o) or inspect.isfunction(o)) or o.__module__ != m.__name__:
                continue
            doc = (o.__doc__ or "").strip()
            if not doc or (inspect.isclass(o) and doc.startswith(o.__name__ + "(")):
                found.add(f"{m.__name__}.{n}")  # a dataclass's generated signature is not one
    return found


def test_public_objects_have_docstrings():
    """Every public module, class and function has a docstring. tests/docstring_baseline.txt
    lists the ones written before this check: document them and take them off the list, never
    add to it."""
    baseline = set((ROOT / "tests/docstring_baseline.txt").read_text().split())
    missing = _undocumented()
    new = sorted(missing - baseline)
    assert not new, "Add a docstring to: " + ", ".join(new)
    done = sorted(baseline - missing)
    assert not done, "Documented now; remove from tests/docstring_baseline.txt: " + ", ".join(done)


POSTS = sorted((ROOT / "docs/blog/posts").glob("*.md"))


def _front(post: Path) -> str:
    return post.read_text().split("---")[1]


def _milestone(post: Path) -> bool:
    return "  - Milestones" in _front(post)


@pytest.mark.parametrize("post", POSTS, ids=lambda p: p.name)
def test_posts_have_an_author_an_excerpt_code_and_a_category(post):
    """Every post names its authors, marks its excerpt, shows code that runs (checked above)
    and is a milestone, new feature or research post (see the contributing guide)."""
    text, front = post.read_text(), _front(post)
    authors = (ROOT / "docs/blog/.authors.yml").read_text()
    names = re.findall(r"^\s+- (\S+)$", front.split("authors:")[1].split("categories:")[0], re.M)
    assert names, "Name the post's authors in its front matter"
    assert all(f"\n  {n}:" in authors for n in names), "Add the author to docs/blog/.authors.yml"
    assert "<!-- more -->" in text, "Mark the end of the excerpt with <!-- more -->"
    assert "```pycon" in text or "```console\n$ ictutils" in text, "Show sample code that runs"
    assert re.search(r"^  - (Milestones|New features|Research)$", front, re.M), (
        "Categorize the post"
    )


def test_post_categories_are_allowed():
    """Every category a post uses is one zensical.toml allows, and every allowed one is used."""
    allowed = re.search(r"categories_allowed = \[(.*?)\]", (ROOT / "zensical.toml").read_text())
    allowed = set(re.findall(r'"([^"]+)"', allowed[1]))
    used = set()
    for post in POSTS:
        block = _front(post).split("categories:")[1]
        for line in block.splitlines()[1:]:
            if not line.startswith("  - "):
                break
            used.add(line[4:].strip())
    assert used <= allowed, f"Allow these categories in zensical.toml: {used - allowed}"
    assert allowed <= used, f"No post uses these categories: {allowed - used}"


@pytest.mark.parametrize("post", [p for p in POSTS if _milestone(p)], ids=lambda p: p.name)
def test_milestone_posts_cover_what_they_should(post):
    """A milestone post gives its objectives, what it added, sample code and drawings."""
    text = post.read_text()
    for heading in ("## Objectives", "## Sample code", "## Graphical results"):
        assert f"\n{heading}\n" in text, f"Add a {heading!r} section"
    assert re.search(r"\n## What's (in it|new)", text), "Add a section on what the milestone added"
    assert re.search(r"!\[[^\]]+\]\([^)]+\.svg\)", text), "Show a drawing made with the library"


@pytest.mark.parametrize("post", [p for p in POSTS if not _milestone(p)], ids=lambda p: p.name)
def test_feature_posts_link_to_the_documentation(post):
    """A new feature post ends with where to learn more, linking into the reference docs."""
    text = post.read_text()
    assert "\n## Learn more\n" in text, "End with a 'Learn more' section"
    learn = text.split("\n## Learn more\n")[1]
    assert re.search(r"\]\(\.\./\.\./reference/", learn), "Link to the reference documentation"


CONSOLE = re.compile(r"```console\n(.*?)```", re.S)


@pytest.mark.parametrize("post", [p for p in POSTS if "```console" in p.read_text()],
                         ids=lambda p: p.name)  # fmt: skip
def test_commands_in_the_posts_print_what_they_show(post, monkeypatch):
    """Each `$ ictutils ...` in a post's console blocks prints what the post shows (``...``
    stands for lines left out), and `$ echo $?` gives its exit code."""
    import contextlib
    import io
    import shlex

    from ictdesigntools.cli import main

    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("COLUMNS", "100")
    checker = doctest.OutputChecker()
    code = None
    for block in CONSOLE.findall(post.read_text()):
        for command in re.split(r"^(?=\$ )", block, flags=re.M):
            if not command.strip():
                continue
            line, _, expected = command.partition("\n")
            argv = shlex.split(line.removeprefix("$ "))
            if argv == ["echo", "$?"]:
                got = f"{code}\n"
            else:
                assert argv[0] == "ictutils", f"Only ictutils commands are run: {line}"
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(argv[1:], out=out, err=err)
                got = out.getvalue() + err.getvalue()
            assert checker.check_output(expected, got, doctest.ELLIPSIS), (
                f"{line}\n--- expected ---\n{expected}--- got ---\n{got}"
            )


def test_every_milestone_has_a_post():
    """Each released minor version (x.y.0) ends a milestone, and has a post on the blog."""
    released = re.findall(
        r"^## (\d+)\.(\d+)\.0 \(\d{4}-", (ROOT / "CHANGELOG.md").read_text(), re.M
    )
    slugs = {
        re.search(r"^slug: (\S+)$", p.read_text(), re.M).group(1) for p in POSTS if _milestone(p)
    }
    missing = [f"{a}.{b}" for a, b in released if not any(s.startswith(f"{a}-{b}-") for s in slugs)]
    assert not missing, f"Write a milestone post for {', '.join(missing)} in docs/blog/posts/"


LINK = re.compile(r"\]\(([^)\s]+)\)")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_internal_links_resolve(page):
    """Every relative link in a hand-written page points at a file that exists (the strict docs
    build also checks anchors)."""
    text = re.sub(r"```.*?```", "", page.read_text(), flags=re.S)
    broken = []
    for target in LINK.findall(text):
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            continue
        path = target.split("#")[0]
        if path and not (page.parent / path).exists():
            broken.append(target)
    assert not broken, f"Broken links: {', '.join(broken)}"


def _tags(post: Path) -> list[str]:
    front = _front(post)
    if "\ntags:\n" not in front:
        return []
    return re.findall(r"^  - (\S+)$", front.split("\ntags:\n")[1], re.M)


PACKAGES = sorted(
    [p.name for p in (ROOT / "src/ictdesigntools").iterdir() if (p / "__init__.py").exists()]
    + ["cli"]
)


@pytest.mark.parametrize("post", POSTS, ids=lambda p: p.name)
def test_posts_are_tagged_with_their_packages(post):
    """Every post carries a tag for each package it shows, named as the package is."""
    tags = _tags(post)
    assert tags, "Tag the post with the packages it's about (see the contributing guide)"
    unknown = sorted(set(tags) - set(PACKAGES))
    assert not unknown, f"Not a package: {', '.join(unknown)}; tags are {', '.join(PACKAGES)}"


def test_every_package_has_a_post_or_is_on_the_list():
    """docs/blog/tags.md lists the packages without a post; a package leaves that list with its
    first post, and zensical.toml allows exactly the packages as tags."""
    tagged = {t for p in POSTS for t in _tags(p)}
    page = (ROOT / "docs/blog/tags.md").read_text()
    listed = set(re.findall(r"^\| `(\w+)` \|", page.split("## Still to write")[1], re.M))
    assert not listed & tagged, f"Has a post now; take off the list: {sorted(listed & tagged)}"
    missing = sorted(set(PACKAGES) - tagged - listed)
    assert not missing, f"No post: add to the 'Still to write' list: {', '.join(missing)}"
    allowed = re.search(r"tags_allowed = \[(.*?)\]", (ROOT / "zensical.toml").read_text(), re.S)
    assert sorted(re.findall(r'"(\w+)"', allowed.group(1))) == PACKAGES


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_snippets_are_intact(page):
    """A formatter can split `--8<--` in a python block; keep such blocks in fmt:off/on."""
    assert "--8 <" not in page.read_text(), "Restore '--8<--' and wrap the block in fmt:off/on"
