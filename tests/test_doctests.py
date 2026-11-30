import doctest
import importlib
import pkgutil

import exprcore
import exprcore_logic
import exprcore_matrices
import exprcore_numbers


def test_docstring_examples_of_every_module():
    packages = [exprcore, exprcore_logic, exprcore_numbers, exprcore_matrices]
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
