"""symbol and symbols make the symbols of a kind.

    >>> from exprcore.core import symbol, symbols
    >>> from exprcore_numbers import NumberKind
    >>> x = symbol("x", NumberKind)
    >>> x, x.kind, x.is_symbol, symbols("x y z", NumberKind), symbols("x", NumberKind)
    (x, NumberKind, True, (x, y, z), (x,))
    >>> NumberKind("x")
    Traceback (most recent call last):
        ...
    TypeError: NumberKind takes a literal of type int or Fraction, got str: 'x'; a symbol is made with symbol('x', NumberKind)
"""

from ._compiled import (
    Expr,
    FunctionKind,
    Kind,
    KindFamily,
    Many,
    Symbol,
    _calling_with_returns,
    _compare_expressions,
    _set_properties,
    declare_constant,
    declare_function,
    declare_kind,
    declare_kind_family,
    set_operator,
    symbol,
    symbols,
)
from ._lambdas import Lambda, is_lambda

__all__ = [
    "Expr", "FunctionKind", "Kind", "KindFamily", "Lambda", "Many", "Symbol",
    "declare_constant", "declare_function", "declare_kind", "declare_kind_family",
    "is_lambda", "set_operator", "symbol", "symbols",
]
