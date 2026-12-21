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

from exprcore.assumptions import register_domain, register_literal_evaluator, true
from exprcore.core import Many, declare_function, declare_function_macro, literal_constant, set_operator, symbols
from exprcore.normalising import register_properties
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

register_domain(Add, true)
register_domain(Mul, true)
register_domain(Pow, Or(Ne(base, zero), Gt(re(exponent), zero)))

register_literal_evaluator(Add, add_literals)
register_literal_evaluator(Mul, multiply_literals)
register_literal_evaluator(Pow, raise_literal_to_power)

register_properties(
    Add, is_associative=True, is_commutative=True, identity_element=zero,
    repetition=Mul(two, term),
)
register_properties(
    Mul, is_associative=True, is_commutative=True, identity_element=one, absorbing_element=zero,
    repetition=Pow(factor, two),
)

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
