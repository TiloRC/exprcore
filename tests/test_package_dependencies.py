import ast
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
PYTHON = TESTS.parent / "python"
MODULE_COUNTS = {"exprpy": 13, "exprpy_numbers": 10, "exprpy_matrices": 1}
MAY_IMPORT_CALCULUS = {"lean.py"}


def imported_modules(path, package=None):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield f"{package}.{node.module}"
        elif isinstance(node, ast.ImportFrom):
            yield from (f"{package}.{alias.name}" for alias in node.names)


def is_inside(module, parent):
    return module == parent or module.startswith(parent + ".")


def modules_importing(parent, package):
    return {
        path.name
        for path in (PYTHON / package).glob("*.py")
        if any(is_inside(module, parent) for module in imported_modules(path, package))
    }


def loaded_after(code, cwd=None):
    code += "\nprint(*sorted({name.split('.')[0] for name in sys.modules if name.startswith('exprpy')}))"
    run = subprocess.run([sys.executable, "-c", code], check=True, cwd=cwd, capture_output=True, text=True)
    return run.stdout.split()


def test_every_module_is_looked_at():
    for package, count in MODULE_COUNTS.items():
        assert len(list((PYTHON / package).glob("*.py"))) == count, package


def test_no_module_of_exprpy_imports_the_numbers_or_the_matrices():
    assert modules_importing("exprpy_numbers", "exprpy") == set()
    assert modules_importing("exprpy_matrices", "exprpy") == set()
    code = (
        "import importlib, pkgutil, sys, exprpy\n"
        "for info in pkgutil.iter_modules(exprpy.__path__):\n"
        "    importlib.import_module(f'exprpy.{info.name}')"
    )
    assert loaded_after(code) == ["exprpy"]


def test_no_module_of_exprpy_numbers_imports_the_matrices():
    assert modules_importing("exprpy_matrices", "exprpy_numbers") == set()
    code = (
        "import importlib, pkgutil, sys, exprpy_numbers\n"
        "for info in pkgutil.iter_modules(exprpy_numbers.__path__):\n"
        "    importlib.import_module(f'exprpy_numbers.{info.name}')"
    )
    assert loaded_after(code) == ["exprpy", "exprpy_numbers"]


def test_only_the_listed_modules_of_exprpy_numbers_import_calculus():
    importing = modules_importing("exprpy_numbers.calculus", "exprpy_numbers")
    assert importing == MAY_IMPORT_CALCULUS
    assert loaded_after("import sys, exprpy_numbers\nprint('exprpy_numbers.calculus' in sys.modules)") == [
        "False", "exprpy", "exprpy_numbers",
    ]


def test_the_dihedral_group_imports_only_from_exprpy():
    imported = {module.split(".")[0] for module in imported_modules(TESTS / "test_dihedral_group.py")}
    assert imported == {"itertools", "typing", "pytest", "exprpy"}
    assert loaded_after("import sys, test_dihedral_group", cwd=TESTS) == ["exprpy"]
