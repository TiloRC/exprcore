"""ExtendedNumberKind takes the literals of NumberKind and three more.

    >>> from fractions import Fraction
    >>> from exprcore.core import accept_plain_values, literal_constant, symbol
    >>> from exprcore_extended_numbers import ExtendedNumberKind, nan, oo, zoo
    >>> accept_plain_values(ExtendedNumberKind)
    >>> oo, zoo, nan, literal_constant(Fraction(1, 2), ExtendedNumberKind)
    (oo, zoo, nan, Rational(1, 2))
    >>> -oo, oo.literal
    (Mul(-1, oo), ExtendedNumberKind(NonFinite.Infinity))

Each function of NumberKind has a counterpart of the same name.

    >>> from exprcore_extended_numbers import Add, I, Pow, log
    >>> import exprcore_numbers
    >>> x = symbol("x", ExtendedNumberKind)
    >>> I * oo, oo + I, x / 0, Add is exprcore_numbers.Add, Add.kind
    (Mul(I, oo), Add(oo, I), Mul(x, Pow(0, -1)), False, FunctionKind((Many(ExtendedNumberKind),), ExtendedNumberKind))

Pow, log and tan have a value everywhere.

    >>> from exprcore.assumptions import domain
    >>> from exprcore_extended_numbers import Lt, Mul, tan
    >>> domain(Pow), domain(log), domain(tan), domain(Lt)
    (true, true, true, And(Eq(re(lhs), lhs), Eq(re(rhs), rhs)))

The properties of Add and Mul are not carried over.

    >>> Add.properties, Mul.properties, exprcore_numbers.Mul.properties.absorbing_element
    (Properties(), Properties(), 0)

A counterpart evaluates where its arguments are literals of NumberKind.

    >>> from exprcore.assumptions import evaluate
    >>> evaluate(Add, [ExtendedNumberKind(1), ExtendedNumberKind(2)]), evaluate(Add, [ExtendedNumberKind(1), oo.literal])
    (ExtendedNumberKind(3), None)
"""

import exprcore_numbers
from exprcore.assumptions import extend_kind, true
from exprcore.core import literal_constant

from .values import NonFinite, place, printed

__all__ = [
    "ExtendedNumberKind", "oo", "zoo", "nan",
    "Add", "Mul", "Pow", "Sub", "Div", "Neg",
    "re", "Eq", "Ne", "Lt", "Gt", "Le", "Ge",
    "sin", "cos", "tan", "exp", "log",
    "pi", "E", "I",
]

ExtendedNumberKind, counterparts = extend_kind(
    "ExtendedNumberKind", exprcore_numbers.NumberKind, NonFinite,
    [getattr(exprcore_numbers, name) for name in exprcore_numbers.__all__],
    domains={exprcore_numbers.Pow: true, exprcore_numbers.log: true, exprcore_numbers.tan: true},
    print_literal=printed, literal_sort_key=place,
)

oo, zoo, nan = (literal_constant(value, ExtendedNumberKind) for value in NonFinite)

Add, Mul, Pow, Sub, Div, Neg = (
    counterparts[getattr(exprcore_numbers, name)] for name in ("Add", "Mul", "Pow", "Sub", "Div", "Neg")
)
re, Eq, Ne, Lt, Gt, Le, Ge = (
    counterparts[getattr(exprcore_numbers, name)] for name in ("re", "Eq", "Ne", "Lt", "Gt", "Le", "Ge")
)
sin, cos, tan, exp, log = (
    counterparts[getattr(exprcore_numbers, name)] for name in ("sin", "cos", "tan", "exp", "log")
)
pi, E, I = (counterparts[getattr(exprcore_numbers, name)] for name in ("pi", "E", "I"))
