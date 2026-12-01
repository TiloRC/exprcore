import importlib
import subprocess
import sys

import exprcore_numbers
from exprcore import assumptions, core, normalising, rewriting
from exprcore.normalising import normal_form
from exprcore_numbers import relational

LAYERS = [core, assumptions, rewriting, normalising]
MACHINERY_NAMES = {
    "Expr", "FunctionKind", "Kind", "KindFamily", "Symbol",
    "declare_constant", "declare_function", "declare_kind", "declare_kind_family",
    "set_operator", "Lambda", "is_lambda", "BoolKind", "Many",
}
NUMBER_NAMES = {"NumberKind", "Rational", "Add", "Mul", "Pow", "sin", "Lt", "Eq", "pi", "E", "I"}
ASSUMPTIONS_NAMES = {
    "BoolKind", "declare_function", "domain", "domain_of", "evaluate", "false", "names_awaiting_a_domain", "true",
}
REWRITING_NAMES = {"Rule", "flat", "is_flat", "is_unordered", "rewrite", "rule", "unordered"}
NORMALISING_NAMES = {"bottom_up", "bottom_up_every_node", "combine_arguments", "declare_properties", "property_rules"}


def test_import_exprcore_exposes_no_name():
    code = "import exprcore\nprint(*sorted(name for name in vars(exprcore) if not name.startswith('__')))"
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert run.stdout.split() == []


def test_each_layer_exports_its_names():
    assert set(assumptions.__all__) == ASSUMPTIONS_NAMES
    assert set(rewriting.__all__) == REWRITING_NAMES
    assert set(normalising.__all__) == NORMALISING_NAMES
    for layer in LAYERS:
        for name in layer.__all__:
            assert hasattr(layer, name), name
        assert not any(hasattr(layer, name) for name in ("function", "kind", "kind_family", "Bool"))
        assert not any(hasattr(layer, name) for name in NUMBER_NAMES)


def test_each_layer_exposes_only_the_names_it_exports_and_normalise_has_its_own_module():
    for layer in LAYERS:
        public = {name for name in dir(layer) if not name.startswith("_")}
        assert public == set(layer.__all__) | ({"normal_form"} if layer is normalising else set()), layer.__name__
    assert normal_form.__all__ == ["normalise"]


def test_no_two_layers_export_the_same_object():
    exported = [getattr(layer, name) for layer in LAYERS for name in layer.__all__]
    assert len({id(value) for value in exported}) == len(exported)


def test_import_exprcore_numbers_exposes_the_machinery_and_the_numbers():
    assert set(exprcore_numbers.__all__) >= MACHINERY_NAMES | NUMBER_NAMES
    for name in exprcore_numbers.__all__:
        assert hasattr(exprcore_numbers, name), name
    for name in MACHINERY_NAMES:
        layer = next(layer for layer in (assumptions, core) if hasattr(layer, name))
        assert getattr(exprcore_numbers, name) is getattr(layer, name), name
    assert exprcore_numbers.declare_function is assumptions.declare_function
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
