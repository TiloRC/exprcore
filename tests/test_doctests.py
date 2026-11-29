import doctest
import importlib
import pkgutil

import nary
import nary_matrices
import nary_numbers


def test_docstring_examples_of_every_module():
    packages = [nary, nary_numbers, nary_matrices]
    modules = packages + [
        importlib.import_module(f"{package.__name__}.{info.name}")
        for package in packages
        for info in pkgutil.iter_modules(package.__path__)
    ]
    attempted = 0
    for module in modules:
        result = doctest.testmod(module, optionflags=doctest.ELLIPSIS)
        assert result.failed == 0, module.__name__
        attempted += result.attempted
    assert attempted > 0
