import ast
import subprocess
import sys
from pathlib import Path

import pytest
from exprcore import core, essentials

ROOT = Path(__file__).resolve().parent.parent
MODULES = [
    "exprcore",
    "exprcore.assumptions",
    "exprcore.assumptions._context",
    "exprcore.core",
    "exprcore.definedness",
    "exprcore.definedness._conditions",
    "exprcore.definedness._domains",
    "exprcore.essentials",
    "exprcore.essentials.booleans",
    "exprcore.essentials.functions",
    "exprcore.essentials.registration",
    "exprcore.essentials.syntax",
    "exprcore.evaluating",
    "exprcore.evaluating._evaluators",
    "exprcore.inference",
    "exprcore.normalising",
    "exprcore.normalising._properties",
    "exprcore.rewriting",
    "exprcore.rewriting._matching",
    "exprcore.rewriting._rules",
    "exprcore_logic",
    "exprcore_matrices",
    "exprcore_numbers",
    "exprcore_numbers._numbers",
    "exprcore_numbers.arithmetic",
    "exprcore_numbers.arithmetic_rules",
    "exprcore_numbers.calculus",
    "exprcore_numbers.constants",
    "exprcore_numbers.elementary",
    "exprcore_numbers.kinds",
    "exprcore_numbers.lean",
    "exprcore_numbers.relational",
]
ESSENTIALS = [
    "exprcore.essentials.booleans",
    "exprcore.essentials.functions",
    "exprcore.essentials.registration",
    "exprcore.essentials.syntax",
]
LAYERS = [
    "exprcore.core",
    *ESSENTIALS,
    "exprcore.assumptions",
    "exprcore.inference",
    "exprcore.definedness",
    "exprcore.evaluating",
    "exprcore.rewriting",
    "exprcore.normalising",
]
MAY_IMPORT = {
    "exprcore.core": [],
    "exprcore.essentials": [],
    "exprcore.essentials.booleans": ["exprcore.core"],
    "exprcore.essentials.functions": ["exprcore.core"],
    "exprcore.essentials.registration": ["exprcore.core"],
    "exprcore.essentials.syntax": ["exprcore.core"],
    "exprcore.assumptions": ["exprcore.core", "exprcore.essentials.booleans"],
    "exprcore.inference": ["exprcore.core"],
    "exprcore.definedness": [
        "exprcore.core",
        "exprcore.essentials.booleans",
        "exprcore.essentials.functions",
        "exprcore.essentials.registration",
    ],
    "exprcore.evaluating": ["exprcore.core", "exprcore.essentials.registration"],
    "exprcore.rewriting": [
        "exprcore.core",
        "exprcore.essentials.booleans",
        "exprcore.essentials.functions",
        "exprcore.essentials.registration",
        "exprcore.essentials.syntax",
        "exprcore.definedness",
    ],
    "exprcore.normalising": [
        "exprcore.core",
        "exprcore.essentials.booleans",
        "exprcore.essentials.functions",
        "exprcore.essentials.registration",
        "exprcore.essentials.syntax",
        "exprcore.definedness",
        "exprcore.rewriting",
    ],
    "exprcore_logic": LAYERS,
    "exprcore_numbers": [*LAYERS, "exprcore_logic"],
    "exprcore_matrices": [*LAYERS, "exprcore_logic", "exprcore_numbers"],
}
PACKAGES_ABOVE_EXPRCORE = ["exprcore_logic", "exprcore_numbers", "exprcore_matrices"]
PACKAGES = ["exprcore", *PACKAGES_ABOVE_EXPRCORE]
HOOKS_THAT_FILL_IN_THE_CORE_FROM_ABOVE = {
    "exprcore.assumptions._context": [
        "_register_argument_type",
    ],
    "exprcore.essentials.functions": [
        "_FunctionMacro",
        "_declare_function_macro",
    ],
    "exprcore.essentials.registration": [
        "_set_function_attribute",
    ],
    "exprcore.essentials.syntax": [
        "_accept_plain_values",
        "_set_operator",
    ],
}
PRIVATE_NAMES_OF_THE_CORE_READ_FROM_ABOVE = {
    "exprcore.essentials.registration": [
        "_is_function_declaration",
    ],
    "exprcore.essentials.syntax": [
        "_accepts_plain_values",
    ],
    "exprcore.inference": [
        "_BackwardChaining",
        "_Implication",
        "_Lookup",
    ],
}
PRIVATE_NAMES_A_LAYER_GIVES_THE_LAYERS_ABOVE = {
    "exprcore.essentials.registration": {"_is_declared_function"},
    "exprcore.definedness": {"_has_a_value", "_holds", "_subexpressions", "_substitute"},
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


def files_of(package):
    source = ROOT if package == "exprcore" else ROOT / "extensions"
    return list(python_files(source / package))


def modules_of(package):
    return {module_name(path): path for path in files_of(package)}


def import_statements(path):
    package = package_of(path).split(".")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((alias.name, []) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            yield ".".join([*base, node.module] if node.module else base), [alias.name for alias in node.names]


def imported_modules(path):
    for module, names in import_statements(path):
        submodules = {name for name in names if f"{module}.{name}" in MODULES}
        yield from (f"{module}.{name}" for name in submodules)
        if not names or set(names) - submodules:
            yield module


def is_inside(module, parent):
    return module == parent or module.startswith(parent + ".")


def imports_inside(parent, package):
    found = {
        name: {module for module in imported_modules(path) if is_inside(module, parent)}
        for name, path in modules_of(package).items()
    }
    return {name: modules for name, modules in found.items() if modules}


def imports_of_layer(layer, parent):
    found = imports_inside(parent, "exprcore")
    return {module for module in found if is_inside(module, layer)}


def layer_of(module):
    return max((layer for layer in MAY_IMPORT if is_inside(module, layer)), key=len, default=None)


def modules_above_the_empty_package():
    for package in PACKAGES:
        yield from ((module, path) for module, path in modules_of(package).items() if module != "exprcore")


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


def modules_loaded_after(code):
    code += "\nimport sys\nprint(*sorted(name for name in sys.modules if name.startswith('exprcore')))"
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    return run.stdout.split()


def packages_loaded_after(code):
    return sorted({module.split(".")[0] for module in modules_loaded_after(code)})


def test_the_modules_are_the_listed_ones():
    assert sorted(module_name(path) for package in PACKAGES for path in files_of(package)) == sorted(MODULES)


def test_every_module_is_in_a_layer_except_the_empty_package():
    assert {module for module in MODULES if layer_of(module) is None} == {"exprcore"}
    assert {module for module in MODULES if layer_of(module) == "exprcore.essentials"} == {"exprcore.essentials"}
    assert set(MAY_IMPORT) <= set(MODULES)
    assert (ROOT / "exprcore" / "__init__.py").read_text(encoding="utf-8") == ""
    assert core._compiled.__name__ == "exprcore.core._compiled" and not core._compiled.__file__.endswith(".py")


def test_each_layer_may_import_only_layers_listed_before_it():
    before = set()
    for layer, allowed in MAY_IMPORT.items():
        assert set(allowed) <= before, layer
        before.add(layer)


def test_each_layer_imports_only_from_the_layers_it_may_import():
    for module, path in modules_above_the_empty_package():
        layer = layer_of(module)
        imported = {name for name in imported_modules(path) if name.split(".")[0] in PACKAGES}
        assert {layer_of(name) for name in imported} <= {layer, *MAY_IMPORT[layer]}, module


@pytest.mark.parametrize("layer", MAY_IMPORT)
def test_importing_a_layer_alone_loads_only_the_layers_it_may_import(layer):
    loaded = {layer_of(module) for module in modules_loaded_after(f"import {layer}")} - {None}
    packages_around_them = {module.rpartition(".")[0] for module in loaded}
    assert layer in loaded
    assert loaded <= {layer, *MAY_IMPORT[layer], *packages_around_them}


def test_the_assumptions_and_the_inference_engines_do_not_import_each_other():
    for layer, other in (("exprcore.assumptions", "exprcore.inference"), ("exprcore.inference", "exprcore.assumptions")):
        assert other not in MAY_IMPORT[layer]
        assert imports_of_layer(layer, other) == set()
        assert not any(is_inside(module, other) for module in modules_loaded_after(f"import {layer}"))


def test_rewriting_imports_neither_the_assumptions_nor_the_inference_engines():
    loaded = modules_loaded_after("import exprcore.rewriting")
    for other in ("exprcore.assumptions", "exprcore.inference"):
        assert other not in MAY_IMPORT["exprcore.rewriting"]
        assert imports_of_layer("exprcore.rewriting", other) == set()
        assert not any(is_inside(module, other) for module in loaded)


def test_only_essentials_imports_a_module_by_its_name():
    found = {name for package in PACKAGES for name in imports_inside("importlib", package)}
    assert found == {"exprcore.essentials"}
    assert [f"exprcore.essentials.{submodule}" for submodule in essentials._NAMES_IN] == ESSENTIALS


@pytest.mark.parametrize("submodule", [submodule for submodule, names in essentials._NAMES_IN.items() if names])
def test_importing_names_from_essentials_loads_what_importing_their_submodule_loads(submodule):
    loaded = modules_loaded_after(f"from exprcore.essentials import {', '.join(essentials._NAMES_IN[submodule])}")
    assert loaded == modules_loaded_after(f"import exprcore.essentials.{submodule}")


def test_importing_bool_kind_from_essentials_loads_only_the_booleans_and_the_core():
    loaded = modules_loaded_after("from exprcore.essentials import BoolKind")
    assert {layer_of(module) for module in loaded} == {
        None, "exprcore.core", "exprcore.essentials", "exprcore.essentials.booleans",
    }


def test_exprcore_imports_no_package_above_it():
    for package in PACKAGES_ABOVE_EXPRCORE:
        assert imports_inside(package, "exprcore") == {}, package
    code = (
        "import importlib, pkgutil, sys, exprcore\n"
        "for info in pkgutil.walk_packages(exprcore.__path__, 'exprcore.'):\n"
        "    importlib.import_module(info.name)"
    )
    assert packages_loaded_after(code) == ["exprcore"]


def test_importing_the_normalising_layer_alone_loads_no_other_package():
    assert packages_loaded_after("import sys, exprcore.normalising") == ["exprcore"]


def test_exprcore_registers_properties_with_the_packages_above_it_made_unimportable():
    code = (
        "import sys\n"
        "sys.modules['exprcore_logic'] = sys.modules['exprcore_numbers'] = sys.modules['exprcore_matrices'] = None\n"
        "from exprcore.core import Many, declare_function\n"
        "from exprcore.essentials.booleans import BoolKind, true\n"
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
        "import exprcore.essentials.registration\n"
        "assert {'domain', 'literal_evaluator', 'properties'}.isdisjoint(dir(F))\n"
        "import exprcore.definedness\n"
        "assert F.domain is None\n"
        "assert not hasattr(F, 'literal_evaluator')\n"
        "import exprcore.evaluating\n"
        "assert F.literal_evaluator is None\n"
        "assert not hasattr(F, 'properties')\n"
        "import exprcore.normalising\n"
        "assert not dict(F.properties)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_the_core_alone_has_no_operators_no_plain_values_and_no_function_attributes():
    code = (
        "from exprcore.core import declare_function, declare_kind, declare_literal, literal_constant, symbols\n"
        "K = declare_kind('K')\n"
        "declare_literal(int, kind=K)\n"
        "x, y = symbols('x y', K)\n"
        "f = declare_function('f', K, returns=K)\n"
        "def error_of(action):\n"
        "    try:\n"
        "        action()\n"
        "    except (TypeError, AttributeError) as error:\n"
        "        return f'{type(error).__name__}: {error}'\n"
        "print(f(x), f(literal_constant(2, K)))\n"
        "for action in (lambda: x + y, lambda: f(2), lambda: f.domain, lambda: f.properties):\n"
        "    print(error_of(action))"
    )
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert run.stdout.splitlines() == [
        "f(x) f(2)",
        "TypeError: unsupported operand type(s) for +: 'exprcore.Expr' and 'exprcore.Expr'",
        "TypeError: f expects K, got int: 2; literal_constant(2, K) is the expression that holds it",
        "AttributeError: 'Expr' object has no attribute 'domain'",
        "AttributeError: 'Expr' object has no attribute 'properties'",
    ]


def test_importing_the_core_loads_no_other_module_of_exprcore_and_no_other_package():
    assert modules_loaded_after("import exprcore.core") == [
        "exprcore",
        "exprcore.core",
        "exprcore.core._compiled",
    ]


def test_a_module_inside_a_layer_is_imported_only_from_inside_that_layer():
    found = set()
    for module, path in modules_above_the_empty_package():
        for imported in imported_modules(path):
            layer = layer_of(imported)
            if layer in LAYERS and imported != layer and layer_of(module) != layer:
                found.add(imported)
    assert found == set()


def test_only_the_listed_hooks_fill_in_the_core_from_above():
    used = {}
    for module, path in modules_above_the_empty_package():
        names = private_names_of_the_core_used(path)
        if names and layer_of(module) != "exprcore.core":
            used[module] = names
    allowed = {}
    for table in (HOOKS_THAT_FILL_IN_THE_CORE_FROM_ABOVE, PRIVATE_NAMES_OF_THE_CORE_READ_FROM_ABOVE):
        for module, names in table.items():
            allowed[module] = allowed.get(module, set()) | set(names)
    assert used == {module: names for module, names in allowed.items() if names}


def test_only_the_listed_private_names_pass_from_one_layer_to_the_layers_above():
    given = {}
    for module, path in modules_above_the_empty_package():
        for imported, names in import_statements(path):
            layer = layer_of(imported)
            if layer in LAYERS[1:] and layer_of(module) != layer:
                given.setdefault(layer, set()).update(name for name in names if name.startswith("_"))
    assert {layer: names for layer, names in given.items() if names} == PRIVATE_NAMES_A_LAYER_GIVES_THE_LAYERS_ABOVE


def test_exprcore_logic_imports_only_exprcore():
    assert imports_inside("exprcore_numbers", "exprcore_logic") == {}
    assert imports_inside("exprcore_matrices", "exprcore_logic") == {}
    assert packages_loaded_after("import sys, exprcore_logic") == ["exprcore", "exprcore_logic"]


def test_no_module_of_exprcore_numbers_imports_the_matrices():
    assert imports_inside("exprcore_matrices", "exprcore_numbers") == {}
    code = (
        "import importlib, pkgutil, sys, exprcore_numbers\n"
        "for info in pkgutil.iter_modules(exprcore_numbers.__path__):\n"
        "    importlib.import_module(f'exprcore_numbers.{info.name}')"
    )
    assert packages_loaded_after(code) == ["exprcore", "exprcore_logic", "exprcore_numbers"]


def test_only_the_listed_modules_of_exprcore_numbers_import_calculus():
    assert set(imports_inside("exprcore_numbers.calculus", "exprcore_numbers")) == MAY_IMPORT_CALCULUS
    assert packages_loaded_after("import sys, exprcore_numbers\nprint('exprcore_numbers.calculus' in sys.modules)") == [
        "False", "exprcore", "exprcore_logic", "exprcore_numbers",
    ]
