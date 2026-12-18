"""symbol and symbols make the symbols of a kind.

    >>> from exprcore.assumptions import declare_function, true
    >>> from exprcore.core import accept_plain_values, declare_function_macro, declare_kind, set_operator, symbol, symbols
    >>> from exprcore_numbers import Add, Mul, NumberKind, Rational
    >>> accept_plain_values(NumberKind)
    >>> x = symbol("x", NumberKind)
    >>> x, x.kind, x.is_symbol, symbols("x y z", NumberKind), symbols("x", NumberKind)
    (x, NumberKind, True, (x, y, z), (x,))
    >>> NumberKind("x")
    Traceback (most recent call last):
        ...
    TypeError: NumberKind takes a literal of type int or Fraction, got str: 'x'

Calling a function macro builds its body with the arguments in place of its parameters.

    >>> a, b = symbols("a b", NumberKind)
    >>> Mean = declare_function_macro("Mean", a, b, body=Mul(Add(a, b), Rational(1, 2)))
    >>> Mean, Mean(x, 3), Mean(x, 3).head is Mul
    (Mean, Mul(Add(x, 3), Rational(1, 2)), True)
    >>> Mean(x, x < 3)
    Traceback (most recent call last):
        ...
    TypeError: Mean expects NumberKind, got BoolKind: Lt(x, 3)

A kind called with a value makes a literal, and literal_constant makes the leaf of an expression that holds one.

    >>> from exprcore.core import Many, accepts_plain_values, declare_literal, literal_constant
    >>> Count = declare_kind("Count")
    >>> declare_literal(int, kind=Count)
    >>> Total = declare_function("Total", Many(Count), returns=Count, domain=true)
    >>> three, node, n = Count(3), literal_constant(3, Count), symbol("n", Count)
    >>> three, three.value, three.kind, node, node.head, node.literal, node.args
    (Count(3), 3, Count, 3, Count(3), Count(3), ())
    >>> three == Count(3), node == literal_constant(three), node == three, Total(n, node)
    (True, True, False, Total(n, 3))
    >>> Total(n, three)
    Traceback (most recent call last):
        ...
    TypeError: Total expects Count, got Literal: Count(3); literal_constant(Count(3)) is the expression that holds it
    >>> n.literal
    Traceback (most recent call last):
        ...
    AttributeError: 'Expr' object has no attribute 'literal'

An atom is a symbol or a constant, and a constant is a declared constant or a literal constant.

    >>> [(e.is_atom, e.is_symbol, e.is_constant, e.is_declared_constant, e.is_literal_constant) for e in (n, Total, node)]
    [(True, True, False, False, False), (True, False, True, True, False), (True, False, True, False, True)]
    >>> Total().is_atom, Total(node).is_constant
    (False, False)

A plain value is refused where an expression is expected until accept_plain_values is called with the kind.

    >>> Total(n, 3)
    Traceback (most recent call last):
        ...
    TypeError: Total expects Count, got int: 3; literal_constant(3, Count) is the expression that holds it
    >>> accept_plain_values(Count)
    >>> Total(n, 3), Total(n, 3) == Total(n, node), accepts_plain_values(Count)
    (Total(n, 3), True, True)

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
    Literal,
    LiteralDeclaration,
    Many,
    Symbol,
    _compare_expressions,
    _set_properties,
    accept_plain_values,
    accepts_plain_values,
    declare_constant,
    declare_function,
    declare_function_macro,
    declare_kind,
    declare_kind_family,
    declare_literal,
    literal_constant,
    literal_declarations,
    set_operator,
    symbol,
    symbols,
)
from ._lambdas import Lambda, is_lambda

__all__ = [
    "Expr", "FunctionKind", "FunctionMacro", "Kind", "KindFamily", "Lambda", "Literal", "LiteralDeclaration",
    "Many", "Symbol", "accept_plain_values", "accepts_plain_values", "declare_constant", "declare_function",
    "declare_function_macro", "declare_kind", "declare_kind_family", "declare_literal", "is_lambda",
    "literal_constant", "literal_declarations", "set_operator", "symbol", "symbols",
]
