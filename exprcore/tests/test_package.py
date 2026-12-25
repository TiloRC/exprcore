import importlib
import subprocess
import sys

import exprcore_numbers
import pytest
from exprcore import assumptions, core, essentials, normalising, rewriting
from exprcore.essentials import booleans, context, functions, registration, syntax
from exprcore_numbers import arithmetic, constants, elementary, kinds, relational

LAYERS = [core, essentials, assumptions, rewriting, normalising]
ESSENTIALS = [booleans, context, functions, registration, syntax]
REEXPORTS = {
    "exprcore.assumptions.BoolKind": "exprcore.essentials.booleans.BoolKind",
    "exprcore.assumptions.false": "exprcore.essentials.booleans.false",
    "exprcore.assumptions.true": "exprcore.essentials.booleans.true",
}
NAMES_ESSENTIALS_LEAVES_IN_THEIR_SUBMODULE = {
    "exprcore.essentials.context.extend",
    "exprcore.essentials.context.map",
}
MACHINERY_NAMES = {
    "Expr", "FunctionKind", "FunctionMacro", "Kind", "KindFamily", "Literal", "LiteralDeclaration", "Symbol",
    "accept_plain_values", "accepts_plain_values", "declare_constant", "declare_function",
    "declare_function_macro", "declare_kind", "declare_kind_family", "declare_literal", "literal_constant",
    "literal_declarations",
    "set_operator", "symbol", "symbols", "Lambda", "is_lambda", "BoolKind", "Many",
}
NUMBER_NAMES = {"NumberKind", "Rational", "Add", "Mul", "Pow", "sin", "Lt", "Eq", "pi", "E", "I"}
ESSENTIALS_NAMES = {
    booleans: {"BoolKind", "false", "true"},
    context: {"CExpr", "Context", "extend", "map"},
    functions: {"FunctionMacro", "Lambda", "declare_function_macro", "is_lambda"},
    registration: {"declare_function_attribute", "register", "registration_handler"},
    syntax: {"accept_plain_values", "accepts_plain_values", "set_operator"},
}
ASSUMPTIONS_NAMES = {
    "BoolKind", "domain_of", "evaluate_literals", "false",
    "register_domain", "register_literal_evaluator", "true",
}
REWRITING_NAMES = {"Rule", "flat", "is_flat", "is_unordered", "rewrite", "rule", "unordered"}
NORMALISING_NAMES = {"Properties", "property_rules", "register_properties"}


def test_import_exprcore_exposes_no_name():
    code = "import exprcore\nprint(*sorted(name for name in vars(exprcore) if not name.startswith('__')))"
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert run.stdout.split() == []


def test_each_layer_exports_its_names():
    assert {module: set(module.__all__) for module in ESSENTIALS} == ESSENTIALS_NAMES
    assert set(assumptions.__all__) == ASSUMPTIONS_NAMES
    assert set(rewriting.__all__) == REWRITING_NAMES
    assert set(normalising.__all__) == NORMALISING_NAMES
    for layer in LAYERS:
        for name in layer.__all__:
            assert hasattr(layer, name), name
        assert not any(hasattr(layer, name) for name in ("function", "kind", "kind_family", "Bool"))
        assert not any(hasattr(layer, name) for name in NUMBER_NAMES)


def test_each_layer_exposes_only_the_names_it_exports():
    for layer in LAYERS:
        public = {name for name in dir(layer) if not name.startswith("_")}
        assert public == set(layer.__all__), layer.__name__


def test_only_the_listed_names_are_exported_by_two_layers():
    first, again = {}, {}
    for layer in [core, *ESSENTIALS, assumptions, rewriting, normalising]:
        assert len(set(layer.__all__)) == len(layer.__all__), layer.__name__
        for name in layer.__all__:
            path = f"{layer.__name__}.{name}"
            home = first.setdefault(id(getattr(layer, name)), path)
            if home != path:
                again[path] = home
    assert again == REEXPORTS


def test_essentials_exports_the_names_of_its_submodules_as_the_same_objects():
    exported = [(module, name) for module in ESSENTIALS for name in module.__all__]
    paths = {f"{module.__name__}.{name}" for module, name in exported}
    assert NAMES_ESSENTIALS_LEAVES_IN_THEIR_SUBMODULE <= paths
    given = [
        (module, name) for module, name in exported
        if f"{module.__name__}.{name}" not in NAMES_ESSENTIALS_LEAVES_IN_THEIR_SUBMODULE
    ]
    assert sorted(essentials.__all__) == sorted(name for module, name in given)
    for module, name in given:
        assert getattr(essentials, name) is getattr(module, name), name


def test_essentials_has_no_other_attribute():
    with pytest.raises(AttributeError, match=r"^module 'exprcore\.essentials' has no attribute 'Missing'$"):
        essentials.Missing


def test_import_exprcore_numbers_exposes_the_machinery_and_the_numbers():
    names_of_modules = {
        name for module in (arithmetic, constants, elementary, kinds, relational) for name in module.__all__
    }
    assert set(exprcore_numbers.__all__) == MACHINERY_NAMES | names_of_modules
    assert names_of_modules >= NUMBER_NAMES
    for name in exprcore_numbers.__all__:
        assert hasattr(exprcore_numbers, name), name
    for name in MACHINERY_NAMES:
        layer = next(layer for layer in LAYERS if hasattr(layer, name))
        assert getattr(exprcore_numbers, name) is getattr(layer, name), name
    assert exprcore_numbers.BoolKind is assumptions.BoolKind is booleans.BoolKind
    assert exprcore_numbers.declare_function is core.declare_function
    assert exprcore_numbers.Lt is relational.Lt


def test_a_name_in_a_module_all_is_reexported():
    relational.Extra = Extra = object()
    relational.__all__.append("Extra")
    try:
        importlib.reload(exprcore_numbers)
        assert exprcore_numbers.Extra is Extra
        assert "Extra" in exprcore_numbers.__all__
    finally:
        relational.__all__.remove("Extra")
        del relational.Extra
        importlib.reload(exprcore_numbers)
        vars(exprcore_numbers).pop("Extra", None)
    assert "Extra" not in exprcore_numbers.__all__
