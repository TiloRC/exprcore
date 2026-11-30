import importlib

import exprcore
import exprcore_logic
import exprcore_numbers
from exprcore import functions
from exprcore_numbers import relational

MACHINERY_NAMES = {
    "Expr", "FunctionKind", "Kind", "KindFamily", "Symbol",
    "declare_constant", "declare_function", "declare_kind", "declare_kind_family",
    "set_operator", "Lambda", "is_lambda", "Many",
}
NUMBER_NAMES = {"NumberKind", "Rational", "Add", "Mul", "Pow", "sin", "Lt", "Eq", "pi", "E", "I"}


def test_import_exprcore_exposes_the_core_and_the_machinery():
    assert set(exprcore.__all__) == MACHINERY_NAMES
    for name in exprcore.__all__:
        assert hasattr(exprcore, name), name
    assert not any(hasattr(exprcore, name) for name in ("function", "kind", "kind_family"))
    assert exprcore.Expr is exprcore._core.Expr
    assert exprcore.Lambda is functions.Lambda and not hasattr(exprcore._core, "Lambda")
    assert not hasattr(exprcore, "Bool") and not hasattr(exprcore, "BoolKind")
    assert not any(hasattr(exprcore, name) for name in NUMBER_NAMES)


def test_import_exprcore_numbers_exposes_the_machinery_and_the_numbers():
    assert set(exprcore_numbers.__all__) >= MACHINERY_NAMES | NUMBER_NAMES
    for name in exprcore_numbers.__all__:
        assert hasattr(exprcore_numbers, name), name
    assert all(getattr(exprcore_numbers, name) is getattr(exprcore, name) for name in exprcore.__all__)
    assert exprcore_numbers.Lt is relational.Lt


def test_import_exprcore_numbers_exposes_bool_kind_from_exprcore_logic():
    assert "BoolKind" in exprcore_numbers.__all__ and exprcore_numbers.BoolKind is exprcore_logic.BoolKind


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
