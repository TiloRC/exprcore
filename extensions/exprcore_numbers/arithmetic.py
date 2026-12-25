"""
    >>> from exprcore_numbers import Add, Many, NumberKind, accept_plain_values, symbol, symbols
    >>> accept_plain_values(NumberKind)
    >>> x, y = symbols("x y", NumberKind)
    >>> terms = symbol("terms", Many(NumberKind))
    >>> terms.kind, Add.kind
    (Many(NumberKind), FunctionKind((Many(NumberKind),), NumberKind))
    >>> Add(x, y, 1).terms
    (x, y, 1)

Sub, Div and Neg are function macros, so no node is built for them.

    >>> from exprcore_numbers import Div, Neg, Sub
    >>> Sub(x, y), Div(x, y), Neg(x)
    (Add(x, Mul(-1, y)), Mul(x, Pow(y, -1)), Mul(-1, x))
    >>> (x - y, x / y, -x) == (Sub(x, y), Div(x, y), Neg(x))
    True
"""

from exprcore.core import Many, declare_function, literal_constant, symbols
from exprcore.essentials.booleans import true
from exprcore.essentials.functions import declare_function_macro
from exprcore.essentials.registration import register
from exprcore.essentials.syntax import set_operator
from exprcore.normalising import Properties
from exprcore_logic import Or

from ._numbers import add_literals, multiply_literals, raise_literal_to_power
from .kinds import NumberKind
from .relational import Gt, Ne, re

__all__ = ["Add", "Mul", "Pow", "NegativeOne", "Sub", "Div", "Neg"]

zero, one, two, NegativeOne = (literal_constant(value, NumberKind) for value in (0, 1, 2, -1))

base, exponent = symbols("base exp", NumberKind)
terms, factors = symbols("terms factors", Many(NumberKind))
term, factor = symbols("term factor", NumberKind)

Add = declare_function("Add", terms, returns=NumberKind)
Mul = declare_function("Mul", factors, returns=NumberKind)
Pow = declare_function("Pow", base, exponent, returns=NumberKind)

register(
    Add, domain=true, literal_evaluator=add_literals,
    properties=Properties(
        is_associative=True, is_commutative=True, identity_element=zero, repetition=Mul(two, term),
    ),
)
register(
    Mul, domain=true, literal_evaluator=multiply_literals,
    properties=Properties(
        is_associative=True, is_commutative=True, identity_element=one, absorbing_element=zero,
        repetition=Pow(factor, two),
    ),
)
register(Pow, domain=Or(Ne(base, zero), Gt(re(exponent), zero)), literal_evaluator=raise_literal_to_power)

a, b = symbols("a b", NumberKind)

Sub = declare_function_macro("Sub", a, b, body=Add(a, Mul(NegativeOne, b)))
Div = declare_function_macro("Div", a, b, body=Mul(a, Pow(b, NegativeOne)))
Neg = declare_function_macro("Neg", a, body=Mul(NegativeOne, a))

set_operator(Add, "+")
set_operator(Mul, "*")
set_operator(Pow, "**")
set_operator(Sub, "-")
set_operator(Div, "/")
set_operator(Neg, "neg")
