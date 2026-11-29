import importlib

import nary
import nary_numbers
from nary import functions
from nary_numbers import relational

MACHINERY_NAMES = {
    "Expr", "FunctionKind", "Kind", "KindFamily", "Symbol",
    "declare_constant", "declare_function", "declare_kind", "declare_kind_family",
    "set_operator", "Lambda", "is_lambda", "BoolKind", "Many",
}
NUMBER_NAMES = {"NumberKind", "Rational", "Add", "Mul", "Pow", "sin", "Lt", "Eq", "pi", "E", "I"}


def test_import_nary_exposes_the_core_and_the_machinery():
    assert set(nary.__all__) == MACHINERY_NAMES
    for name in nary.__all__:
        assert hasattr(nary, name), name
    assert not any(hasattr(nary, name) for name in ("function", "kind", "kind_family"))
    assert nary.Expr is nary._core.Expr
    assert nary.Lambda is functions.Lambda and not hasattr(nary._core, "Lambda")
    assert not hasattr(nary, "Bool")
    assert not any(hasattr(nary, name) for name in NUMBER_NAMES)


def test_import_nary_numbers_exposes_the_machinery_and_the_numbers():
    assert set(nary_numbers.__all__) >= MACHINERY_NAMES | NUMBER_NAMES
    for name in nary_numbers.__all__:
        assert hasattr(nary_numbers, name), name
    assert all(getattr(nary_numbers, name) is getattr(nary, name) for name in nary.__all__)
    assert nary_numbers.Lt is relational.Lt


def test_a_name_in_a_module_all_is_reexported():
    relational.Extra = Extra = object()
    relational.__all__.append("Extra")
    try:
        importlib.reload(nary_numbers)
        assert nary_numbers.Extra is Extra
        assert "Extra" in nary_numbers.__all__
    finally:
        relational.__all__.remove("Extra")
        del relational.Extra
        importlib.reload(nary_numbers)
        vars(nary_numbers).pop("Extra", None)
    assert "Extra" not in nary_numbers.__all__
