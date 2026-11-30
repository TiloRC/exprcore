import ast
import subprocess
import sys
from pathlib import Path

PYTHON = Path(__file__).resolve().parent.parent / "python"
MODULE_COUNTS = {"exprcore": 12, "exprcore_numbers": 10, "exprcore_matrices": 1}
MAY_IMPORT_CALCULUS = {"lean.py"}


def imported_modules(path, package):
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


def imports_inside(parent, package):
    found = {
        path.name: {module for module in imported_modules(path, package) if is_inside(module, parent)}
        for path in (PYTHON / package).glob("*.py")
    }
    return {name: modules for name, modules in found.items() if modules}


def loaded_after(code):
    code += "\nprint(*sorted({name.split('.')[0] for name in sys.modules if name.startswith('exprcore')}))"
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    return run.stdout.split()


def test_every_module_is_looked_at():
    for package, count in MODULE_COUNTS.items():
        assert len(list((PYTHON / package).glob("*.py"))) == count, package


def test_no_module_of_exprcore_imports_the_numbers_or_the_matrices():
    assert imports_inside("exprcore_numbers", "exprcore") == {}
    assert imports_inside("exprcore_matrices", "exprcore") == {}
    code = (
        "import importlib, pkgutil, sys, exprcore\n"
        "for info in pkgutil.iter_modules(exprcore.__path__):\n"
        "    importlib.import_module(f'exprcore.{info.name}')"
    )
    assert loaded_after(code) == ["exprcore"]


def test_exprcore_normalises_with_the_numbers_and_the_matrices_made_unimportable():
    code = (
        "import sys\n"
        "sys.modules['exprcore_numbers'] = sys.modules['exprcore_matrices'] = None\n"
        "from exprcore.logic import And, BoolKind, true\n"
        "from exprcore.normalising import normalise\n"
        "p = BoolKind('p')\n"
        "print(normalise(And(p, true, p)))"
    )
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert run.stdout == "p\n"


def test_no_module_of_exprcore_numbers_imports_the_matrices():
    assert imports_inside("exprcore_matrices", "exprcore_numbers") == {}
    code = (
        "import importlib, pkgutil, sys, exprcore_numbers\n"
        "for info in pkgutil.iter_modules(exprcore_numbers.__path__):\n"
        "    importlib.import_module(f'exprcore_numbers.{info.name}')"
    )
    assert loaded_after(code) == ["exprcore", "exprcore_numbers"]


def test_only_the_listed_modules_of_exprcore_numbers_import_calculus():
    assert set(imports_inside("exprcore_numbers.calculus", "exprcore_numbers")) == MAY_IMPORT_CALCULUS
    assert loaded_after("import sys, exprcore_numbers\nprint('exprcore_numbers.calculus' in sys.modules)") == [
        "False", "exprcore", "exprcore_numbers",
    ]
