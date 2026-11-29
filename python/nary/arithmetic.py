"""
    >>> from nary import Add, Many, NumberKind
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> terms = Many(NumberKind)("terms")
    >>> terms.kind, Add.kind
    (Many(NumberKind), FunctionKind((Many(NumberKind),), NumberKind))
    >>> Add(x, y, 1).terms
    (x, y, 1)
"""

from ._core import set_operator
from ._numbers import exact_power, exact_product, exact_sum
from .domains import declare_function
from .ground_evaluation import on_literals
from .kinds import Many, NumberKind
from .logic import Or, true
from .properties import declare_properties
from .relational import Gt, Ne, re

__all__ = ["Add", "Mul", "Pow", "NegativeOne"]

base, exponent = NumberKind("base"), NumberKind("exp")
terms, factors = Many(NumberKind)("terms"), Many(NumberKind)("factors")


def _sum_with_its_numbers_added(*terms):
    """
    >>> from nary import Add, NumberKind, pi
    >>> two, three, five = NumberKind(2), NumberKind(3), NumberKind(5)
    >>> Add.evaluate_ground(two, pi, three), Add.evaluate_ground(two, three)
    (Add(5, pi), 5)
    >>> Add.evaluate_ground(five, pi) is None
    True
    """
    return _with_literals_combined(Add, exact_sum, terms)


def _product_with_its_numbers_multiplied(*factors):
    """
    >>> from nary import Mul, NumberKind, log, pi
    >>> two, three, zero = NumberKind(2), NumberKind(3), NumberKind(0)
    >>> Mul.evaluate_ground(two, pi, three), Mul.evaluate_ground(two, zero, log(zero))
    (Mul(6, pi), Mul(0, log(0)))
    >>> Mul.evaluate_ground(two, pi) is None
    True
    """
    return _with_literals_combined(Mul, exact_product, factors)


def _with_literals_combined(sum_or_product, exact_sum_or_product, args):
    values = [arg.value for arg in args if arg.is_literal]
    others = [arg for arg in args if not arg.is_literal]
    if others and len(values) < 2:
        return None
    combined = exact_sum_or_product(*values)
    if combined is None:
        return None
    return sum_or_product(combined, *others) if others else NumberKind(combined)


Add = declare_function(
    "Add", terms, returns=NumberKind, domain=true, evaluate_ground=_sum_with_its_numbers_added,
)
declare_properties(Add, is_associative=True, is_commutative=True, identity_element=0)
Mul = declare_function(
    "Mul", factors, returns=NumberKind, domain=true,
    evaluate_ground=_product_with_its_numbers_multiplied,
)
declare_properties(
    Mul, is_associative=True, is_commutative=True, identity_element=1, absorbing_element=0
)
Pow = declare_function(
    "Pow", base, exponent, returns=NumberKind,
    domain=Or(Ne(base, 0), Gt(re(exponent), 0)),
    evaluate_ground=on_literals(exact_power),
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
