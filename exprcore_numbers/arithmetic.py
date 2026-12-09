"""
    >>> from exprcore_numbers import Add, Many, NumberKind, symbol, symbols
    >>> x, y = symbols("x y", NumberKind)
    >>> terms = symbol("terms", Many(NumberKind))
    >>> terms.kind, Add.kind
    (Many(NumberKind), FunctionKind((Many(NumberKind),), NumberKind))
    >>> Add(x, y, 1).terms
    (x, y, 1)
"""

from exprcore.assumptions import declare_function, true
from exprcore.core import Many, set_operator, symbols
from exprcore.normalising import declare_properties
from exprcore_logic import Or

from ._numbers import add_literals, multiply_literals, raise_literal_to_power
from .kinds import NumberKind
from .relational import Gt, Ne, re

__all__ = ["Add", "Mul", "Pow", "NegativeOne"]

base, exponent = symbols("base exp", NumberKind)
terms, factors = symbols("terms factors", Many(NumberKind))
term, factor = symbols("term factor", NumberKind)

Add = declare_function("Add", terms, returns=NumberKind, domain=true, evaluate=add_literals)
Mul = declare_function("Mul", factors, returns=NumberKind, domain=true, evaluate=multiply_literals)
Pow = declare_function(
    "Pow", base, exponent, returns=NumberKind,
    domain=Or(Ne(base, 0), Gt(re(exponent), 0)), evaluate=raise_literal_to_power,
)
declare_properties(
    Add, is_associative=True, is_commutative=True, identity_element=0,
    repetition=Mul(2, term),
)
declare_properties(
    Mul, is_associative=True, is_commutative=True, identity_element=1, absorbing_element=0,
    repetition=Pow(factor, 2),
)

NegativeOne = NumberKind(-1)


def _subtract(a, b):
    return Add(a, Mul(NegativeOne, b))


def _divide(a, b):
    return Mul(a, Pow(b, NegativeOne))


def _negate(a):
    return Mul(NegativeOne, a)


set_operator(NumberKind, "+", Add)
set_operator(NumberKind, "*", Mul)
set_operator(NumberKind, "**", Pow)
set_operator(NumberKind, "-", _subtract)
set_operator(NumberKind, "/", _divide)
set_operator(NumberKind, "neg", _negate)
