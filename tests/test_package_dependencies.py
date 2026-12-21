import ast
import subprocess
import sys
from pathlib import Path

from exprcore import core

ROOT = Path(__file__).resolve().parent.parent
MODULE_COUNTS = {"exprcore": 12, "exprcore_logic": 1, "exprcore_numbers": 10, "exprcore_matrices": 1}
LAYERS = ["exprcore.core", "exprcore.assumptions", "exprcore.rewriting", "exprcore.normalising"]
PACKAGES_ABOVE_EXPRCORE = ["exprcore_logic", "exprcore_numbers", "exprcore_matrices"]
HOOKS_THAT_FILL_IN_THE_CORE_FROM_ABOVE = {
    "exprcore.assumptions._domains": {"_set_function_attribute"},
    "exprcore.normalising._properties": {"_set_function_attribute"},
}
PRIVATE_NAMES_OF_THE_CORE_READ_FROM_ABOVE = {
    "exprcore.assumptions._domains": {"_is_function_declaration"},
}
PRIVATE_NAMES_A_LAYER_GIVES_THE_LAYERS_ABOVE = {
    "exprcore.assumptions": {"_has_a_value", "_holds"},
    "exprcore.rewriting": {"_check_declared_function", "_register_order"},
}
MAY_IMPORT_CALCULUS = {"exprcore_numbers.lean"}


def python_files(folder):
    for path in sorted(folder.iterdir()):
        if path.suffix == ".py":
            yield path
        elif (path / "__init__.py").is_file():
            yield from python_files(path)


def source_path(path):
    extensions = ROOT / "extensions"
    return path.relative_to(extensions if path.is_relative_to(extensions) else ROOT)


def module_name(path):
    parts = source_path(path).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def package_of(path):
    return ".".join(source_path(path).parts[:-1])


def modules_of(package):
    source = ROOT if package == "exprcore" else ROOT / "extensions"
    return {module_name(path): path for path in python_files(source / package)}


def imported_modules(path):
    package = package_of(path).split(".")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module == "exprcore":
            yield from (f"exprcore.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module
        elif isinstance(node, ast.ImportFrom):
            base = ".".join(package[: len(package) - node.level + 1])
            if node.module:
                yield f"{base}.{node.module}"
            else:
                yield from (f"{base}.{alias.name}" for alias in node.names)


def is_inside(module, parent):
    return module == parent or module.startswith(parent + ".")


def imports_inside(parent, package):
    found = {
        name: {module for module in imported_modules(path) if is_inside(module, parent)}
        for name, path in modules_of(package).items()
    }
    return {name: modules for name, modules in found.items() if modules}


def layer_of(module):
    return next((layer for layer in LAYERS if is_inside(module, layer)), None)


def private_names_of_the_core_used(path):
    private = {name for name in dir(core) + dir(core._compiled) if name.startswith("_") and not name.startswith("__")}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.alias):
            used.add(node.name)
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
        elif isinstance(node, ast.Name):
            used.add(node.id)
    return used & private


def loaded_after(code):
    code += "\nprint(*sorted({name.split('.')[0] for name in sys.modules if name.startswith('exprcore')}))"
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    return run.stdout.split()


def test_every_module_is_looked_at():
    for package, count in MODULE_COUNTS.items():
        assert len(modules_of(package)) == count, package


def test_every_module_of_exprcore_is_in_a_layer_except_the_empty_package():
    modules = set(modules_of("exprcore"))
    assert {module for module in modules if layer_of(module) is None} == {"exprcore"}
    assert set(LAYERS) <= modules
    assert (ROOT / "exprcore" / "__init__.py").read_text(encoding="utf-8") == ""
    assert core._compiled.__name__ == "exprcore.core._compiled" and not core._compiled.__file__.endswith(".py")


def test_each_layer_imports_only_from_the_layers_before_it():
    for module, path in modules_of("exprcore").items():
        layer = layer_of(module)
        if layer is None:
            continue
        allowed = LAYERS[: LAYERS.index(layer) + 1]
        imported = {imported for imported in imported_modules(path) if is_inside(imported, "exprcore")}
        assert {layer_of(imported) for imported in imported} <= set(allowed), module


def test_exprcore_imports_no_package_above_it():
    for package in PACKAGES_ABOVE_EXPRCORE:
        assert imports_inside(package, "exprcore") == {}, package
    code = (
        "import importlib, pkgutil, sys, exprcore\n"
        "for info in pkgutil.walk_packages(exprcore.__path__, 'exprcore.'):\n"
        "    importlib.import_module(info.name)"
    )
    assert loaded_after(code) == ["exprcore"]


def test_importing_the_normalising_layer_alone_loads_no_other_package():
    assert loaded_after("import sys, exprcore.normalising") == ["exprcore"]


def test_exprcore_registers_properties_with_the_packages_above_it_made_unimportable():
    code = (
        "import sys\n"
        "sys.modules['exprcore_logic'] = sys.modules['exprcore_numbers'] = sys.modules['exprcore_matrices'] = None\n"
        "from exprcore.assumptions import BoolKind, true\n"
        "from exprcore.core import Many, declare_function\n"
        "from exprcore.normalising import register_properties\n"
        "Both = declare_function('Both', Many(BoolKind), returns=BoolKind)\n"
        "register_properties(Both, is_associative=True, is_commutative=True, identity_element=true)\n"
        "print(Both.properties)"
    )
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert run.stdout == "Properties(is_associative=True, is_commutative=True, identity_element=true)\n"


def test_function_attributes_appear_when_their_layers_load():
    code = (
        "from exprcore.core import declare_function, declare_kind\n"
        "K = declare_kind('K')\n"
        "F = declare_function('F', K, returns=K)\n"
        "assert {'domain', 'literal_evaluator', 'properties'}.isdisjoint(dir(F))\n"
        "import exprcore.assumptions\n"
        "assert F.domain is F.literal_evaluator is None\n"
        "assert not hasattr(F, 'properties')\n"
        "import exprcore.normalising\n"
        "assert not dict(F.properties)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_importing_the_core_loads_no_other_module_of_exprcore_and_no_other_package():
    code = (
        "import sys, exprcore.core\n"
        "print(*sorted(name for name in sys.modules if name.startswith('exprcore')))"
    )
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert run.stdout.split() == ["exprcore", "exprcore.core", "exprcore.core._compiled", "exprcore.core._lambdas"]


def test_a_module_inside_a_layer_is_imported_only_from_inside_that_layer():
    found = set()
    for package in ["exprcore", *PACKAGES_ABOVE_EXPRCORE]:
        for module, path in modules_of(package).items():
            for imported in imported_modules(path):
                layer = layer_of(imported)
                if layer is not None and imported != layer and not is_inside(module, layer):
                    found.add(imported)
    assert found == set()


def test_only_the_listed_hooks_fill_in_the_core_from_above():
    used = {}
    for package in ["exprcore", *PACKAGES_ABOVE_EXPRCORE]:
        for module, path in modules_of(package).items():
            names = private_names_of_the_core_used(path)
            if names and not is_inside(module, "exprcore.core"):
                used[module] = names
    allowed = HOOKS_THAT_FILL_IN_THE_CORE_FROM_ABOVE.copy()
    for module, names in PRIVATE_NAMES_OF_THE_CORE_READ_FROM_ABOVE.items():
        allowed[module] = allowed.get(module, set()) | names
    assert used == allowed


def test_only_the_listed_private_names_pass_from_one_layer_to_the_layers_above():
    given = {}
    for package in ["exprcore", *PACKAGES_ABOVE_EXPRCORE]:
        for module, path in modules_of(package).items():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module in LAYERS[1:] and not is_inside(module, node.module):
                    private = {alias.name for alias in node.names if alias.name.startswith("_")}
                    given.setdefault(node.module, set()).update(private)
    assert {layer: names for layer, names in given.items() if names} == PRIVATE_NAMES_A_LAYER_GIVES_THE_LAYERS_ABOVE


def test_exprcore_logic_imports_only_exprcore():
    assert imports_inside("exprcore_numbers", "exprcore_logic") == {}
    assert imports_inside("exprcore_matrices", "exprcore_logic") == {}
    assert loaded_after("import sys, exprcore_logic") == ["exprcore", "exprcore_logic"]


def test_no_module_of_exprcore_numbers_imports_the_matrices():
    assert imports_inside("exprcore_matrices", "exprcore_numbers") == {}
    code = (
        "import importlib, pkgutil, sys, exprcore_numbers\n"
        "for info in pkgutil.iter_modules(exprcore_numbers.__path__):\n"
        "    importlib.import_module(f'exprcore_numbers.{info.name}')"
    )
    assert loaded_after(code) == ["exprcore", "exprcore_logic", "exprcore_numbers"]


def test_only_the_listed_modules_of_exprcore_numbers_import_calculus():
    assert set(imports_inside("exprcore_numbers.calculus", "exprcore_numbers")) == MAY_IMPORT_CALCULUS
    assert loaded_after("import sys, exprcore_numbers\nprint('exprcore_numbers.calculus' in sys.modules)") == [
        "False", "exprcore", "exprcore_logic", "exprcore_numbers",
    ]
