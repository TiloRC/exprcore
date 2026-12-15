import doctest
import importlib
import pkgutil

import exprcore
import exprcore_extended_numbers
import exprcore_logic
import exprcore_matrices
import exprcore_numbers


def test_docstring_examples_of_every_module():
    packages = [exprcore, exprcore_logic, exprcore_numbers, exprcore_matrices, exprcore_extended_numbers]
    modules = packages + [
        importlib.import_module(info.name)
        for package in packages
        for info in pkgutil.walk_packages(package.__path__, f"{package.__name__}.")
    ]
    attempted = 0
    for module in modules:
        result = doctest.testmod(module, optionflags=doctest.ELLIPSIS)
        assert result.failed == 0, module.__name__
        attempted += result.attempted
    assert attempted > 0
