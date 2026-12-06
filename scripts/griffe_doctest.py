"""A Griffe extension for the docs build: fence doctest examples in docstrings.

Docstrings carry examples as bare ``>>>`` sessions, which Markdown would read as nested block
quotes. This wraps each session (its ``>>>`` and ``...`` lines and the output after them, up
to a blank line) in a ``pycon`` code fence, so it renders as highlighted code. NumPy
``Examples`` sections are fenced the same way.
"""

from griffe import Extension, Object


def fence(text: str) -> str:
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        stripped = line.lstrip()
        if not inside and stripped.startswith(">>>"):
            indent = line[: len(line) - len(stripped)]
            out.append(f"{indent}```pycon")
            inside = True
        elif inside and not stripped:
            out.append(f"{indent}```")
            inside = False
        out.append(line)
    if inside:
        out.append(f"{indent}```")
    return "\n".join(out)


class DoctestFences(Extension):
    def on_instance(self, *, obj: Object, **kwargs) -> None:
        if obj.docstring is not None and ">>>" in obj.docstring.value:
            obj.docstring.value = fence(obj.docstring.value)
