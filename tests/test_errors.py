import importlib
import inspect
import pkgutil

import pytest

import ictdesigntools
from ictdesigntools import ICTDesignError
from ictdesigntools.errors import ICTDesignError as Base

# The command line's own error, which it turns into exit code 2; not part of the library's API.
NOT_LIBRARY = {"ictdesigntools.cli.InputError"}


def library_errors():
    found = {}
    for info in pkgutil.walk_packages(ictdesigntools.__path__, "ictdesigntools."):
        if info.name.endswith("__main__"):  # importing it runs the command line
            continue
        module = importlib.import_module(info.name)
        for name, obj in vars(module).items():
            if (inspect.isclass(obj) and issubclass(obj, BaseException)
                    and obj.__module__ == info.name):  # fmt: skip
                found[f"{info.name}.{name}"] = obj
    return found


def test_the_base_is_a_value_error_exported_at_the_top():
    assert ICTDesignError is Base and issubclass(ICTDesignError, ValueError)


def test_every_library_error_shares_the_base():
    errors = library_errors()
    assert len(errors) >= 31
    outside = sorted(n for n, cls in errors.items()
                     if not issubclass(cls, ICTDesignError) and n not in NOT_LIBRARY)  # fmt: skip
    assert outside == []


def test_one_module_or_all_of_them():
    from ictdesigntools.copper.interfaces import InterfaceError as CopperInterfaceError
    from ictdesigntools.optical.interfaces import InterfaceError, interface

    with pytest.raises(ICTDesignError) as caught:
        interface("no-such-interface")
    assert isinstance(caught.value, InterfaceError)
    assert not isinstance(caught.value, CopperInterfaceError)
