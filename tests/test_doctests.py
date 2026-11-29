import doctest
import importlib
import pkgutil

import exprpy
import exprpy_matrices
import exprpy_numbers


def test_docstring_examples_of_every_module():
    packages = [exprpy, exprpy_numbers, exprpy_matrices]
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
