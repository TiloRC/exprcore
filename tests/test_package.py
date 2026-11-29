import importlib

import exprpy
import exprpy_numbers
from exprpy import functions
from exprpy_numbers import relational

MACHINERY_NAMES = {
    "Expr", "FunctionKind", "Kind", "KindFamily", "Symbol",
    "declare_constant", "declare_function", "declare_kind", "declare_kind_family",
    "set_operator", "Lambda", "is_lambda", "BoolKind", "Many",
}
NUMBER_NAMES = {"NumberKind", "Rational", "Add", "Mul", "Pow", "sin", "Lt", "Eq", "pi", "E", "I"}


def test_import_exprpy_exposes_the_core_and_the_machinery():
    assert set(exprpy.__all__) == MACHINERY_NAMES
    for name in exprpy.__all__:
        assert hasattr(exprpy, name), name
    assert not any(hasattr(exprpy, name) for name in ("function", "kind", "kind_family"))
    assert exprpy.Expr is exprpy._core.Expr
    assert exprpy.Lambda is functions.Lambda and not hasattr(exprpy._core, "Lambda")
    assert not hasattr(exprpy, "Bool")
    assert not any(hasattr(exprpy, name) for name in NUMBER_NAMES)


def test_import_exprpy_numbers_exposes_the_machinery_and_the_numbers():
    assert set(exprpy_numbers.__all__) >= MACHINERY_NAMES | NUMBER_NAMES
    for name in exprpy_numbers.__all__:
        assert hasattr(exprpy_numbers, name), name
    assert all(getattr(exprpy_numbers, name) is getattr(exprpy, name) for name in exprpy.__all__)
    assert exprpy_numbers.Lt is relational.Lt


def test_a_name_in_a_module_all_is_reexported():
    relational.Extra = Extra = object()
    relational.__all__.append("Extra")
    try:
        importlib.reload(exprpy_numbers)
        assert exprpy_numbers.Extra is Extra
        assert "Extra" in exprpy_numbers.__all__
    finally:
        relational.__all__.remove("Extra")
        del relational.Extra
        importlib.reload(exprpy_numbers)
        vars(exprpy_numbers).pop("Extra", None)
    assert "Extra" not in exprpy_numbers.__all__
