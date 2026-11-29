import ast
import subprocess
import sys
from pathlib import Path

import nary

TESTS = Path(__file__).resolve().parent
MACHINERY_MODULES = sorted(Path(nary.__file__).parent.glob("*.py"))
MAY_IMPORT_NARY_NUMBERS = {}


def imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module


def imports_of_nary_numbers(path):
    return [module for module in imported_modules(path) if module.split(".")[0] == "nary_numbers"]


def test_no_module_of_nary_imports_nary_numbers():
    assert len(MACHINERY_MODULES) == 13
    importing = {
        path.name: imports_of_nary_numbers(path)
        for path in MACHINERY_MODULES if imports_of_nary_numbers(path)
    }
    assert importing == MAY_IMPORT_NARY_NUMBERS


def test_importing_every_module_of_nary_does_not_load_nary_numbers():
    code = (
        "import importlib, pkgutil, sys, nary\n"
        "for info in pkgutil.iter_modules(nary.__path__):\n"
        "    importlib.import_module(f'nary.{info.name}')\n"
        "assert not any(name.split('.')[0] == 'nary_numbers' for name in sys.modules)\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_the_dihedral_group_imports_nothing_from_nary_numbers():
    assert imports_of_nary_numbers(TESTS / "test_dihedral_group.py") == []
    code = (
        "import sys, test_dihedral_group\n"
        "assert not any(name.split('.')[0] == 'nary_numbers' for name in sys.modules)\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True, cwd=TESTS)
