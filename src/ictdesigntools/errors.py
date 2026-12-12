"""The library's errors: one base class for every input it can't use.

Every error the library raises for a value it rejects (a fill over its limit, a fiber
category it doesn't know, a record that doesn't parse) is an ``ICTDesignError``. Each module
keeps its own subclass (``pathways`` raises ``FillError``, ``optical.otdr`` raises
``OtdrError``), so a caller can catch one module's errors, or all of the library's at once:

>>> from ictdesigntools.errors import ICTDesignError
>>> from ictdesigntools.optical.media import FiberError, fiber
>>> try:
...     fiber("OM9")
... except ICTDesignError as exc:
...     print(type(exc).__name__, isinstance(exc, FiberError))
FiberError True

``ICTDesignError`` is a ``ValueError``, so ``except ValueError`` keeps working too.
"""

__all__ = ["ICTDesignError"]


class ICTDesignError(ValueError):
    """Input the library can't use. The base of every error it raises for a rejected value;
    the message says what was wrong and, where it can, what is allowed."""
