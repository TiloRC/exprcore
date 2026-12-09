"""symbol and symbols make the symbols of a kind.

    >>> from exprcore.assumptions import declare_function, true
    >>> from exprcore.core import declare_function_macro, declare_kind, set_operator, symbol, symbols
    >>> from exprcore_numbers import Add, Mul, NumberKind, Rational
    >>> x = symbol("x", NumberKind)
    >>> x, x.kind, x.is_symbol, symbols("x y z", NumberKind), symbols("x", NumberKind)
    (x, NumberKind, True, (x, y, z), (x,))
    >>> NumberKind("x")
    Traceback (most recent call last):
        ...
    TypeError: NumberKind takes a literal of type int or Fraction, got str: 'x'; a symbol is made with symbol('x', NumberKind)

Calling a function macro builds its body with the arguments in place of its parameters.

    >>> a, b = symbols("a b", NumberKind)
    >>> Mean = declare_function_macro("Mean", a, b, body=Mul(Add(a, b), Rational(1, 2)))
    >>> Mean, Mean(x, 3), Mean(x, 3).head is Mul
    (Mean, Mul(Add(x, 3), Rational(1, 2)), True)
    >>> Mean(x, x < 3)
    Traceback (most recent call last):
        ...
    TypeError: Mean expects NumberKind, got BoolKind: Lt(x, 3)

set_operator reads the kinds of the two operands from the function or the function macro.

    >>> Vector = declare_kind("Vector")
    >>> v, c = symbol("v", Vector), symbol("c", NumberKind)
    >>> Scale = declare_function("Scale", NumberKind, Vector, returns=Vector, domain=true)
    >>> set_operator(Scale, "*")
    >>> x * v
    Scale(x, v)
    >>> set_operator(declare_function_macro("ScaleOnTheRight", v, c, body=Scale(c, v)), "*")
    >>> v * x, x * x
    (Scale(x, v), Mul(x, x))
"""

from ._compiled import (
    Expr,
    FunctionKind,
    FunctionMacro,
    Kind,
    KindFamily,
    Many,
    Symbol,
    _calling_with_returns,
    _compare_expressions,
    _set_properties,
    declare_constant,
    declare_function,
    declare_function_macro,
    declare_kind,
    declare_kind_family,
    set_operator,
    symbol,
    symbols,
)
from ._lambdas import Lambda, is_lambda

__all__ = [
    "Expr", "FunctionKind", "FunctionMacro", "Kind", "KindFamily", "Lambda", "Many", "Symbol",
    "declare_constant", "declare_function", "declare_function_macro", "declare_kind",
    "declare_kind_family", "is_lambda", "set_operator", "symbol", "symbols",
]
