import ast
import subprocess
import sys
from pathlib import Path

PYTHON = Path(__file__).resolve().parent.parent / "python"
MODULE_COUNTS = {"exprpy": 12, "exprpy_numbers": 10, "exprpy_matrices": 1}
THE_MACHINERY_STILL_IMPORTS = {"normalising.py": {"exprpy_numbers._numbers"}}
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
    code += "\nprint(*sorted({name.split('.')[0] for name in sys.modules if name.startswith('exprpy')}))"
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    return run.stdout.split()


def test_every_module_is_looked_at():
    for package, count in MODULE_COUNTS.items():
        assert len(list((PYTHON / package).glob("*.py"))) == count, package


def test_only_the_listed_modules_of_exprpy_import_the_numbers_and_none_the_matrices():
    assert imports_inside("exprpy_numbers", "exprpy") == THE_MACHINERY_STILL_IMPORTS
    assert imports_inside("exprpy_matrices", "exprpy") == {}
    code = (
        "import importlib, pkgutil, sys, exprpy\n"
        f"listed = {sorted(THE_MACHINERY_STILL_IMPORTS)}\n"
        "for info in pkgutil.iter_modules(exprpy.__path__):\n"
        "    if info.name + '.py' not in listed:\n"
        "        importlib.import_module(f'exprpy.{info.name}')"
    )
    assert loaded_after(code) == ["exprpy"]


def test_no_module_of_exprpy_numbers_imports_the_matrices():
    assert imports_inside("exprpy_matrices", "exprpy_numbers") == {}
    code = (
        "import importlib, pkgutil, sys, exprpy_numbers\n"
        "for info in pkgutil.iter_modules(exprpy_numbers.__path__):\n"
        "    importlib.import_module(f'exprpy_numbers.{info.name}')"
    )
    assert loaded_after(code) == ["exprpy", "exprpy_numbers"]


def test_only_the_listed_modules_of_exprpy_numbers_import_calculus():
    assert set(imports_inside("exprpy_numbers.calculus", "exprpy_numbers")) == MAY_IMPORT_CALCULUS
    assert loaded_after("import sys, exprpy_numbers\nprint('exprpy_numbers.calculus' in sys.modules)") == [
        "False", "exprpy", "exprpy_numbers",
    ]
