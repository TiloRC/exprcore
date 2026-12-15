"""Python procedures beside the rules, used to sort the mismatches that rules leave by what would fix them.

    >>> from exprcore_numbers import Mul, NumberKind, Pow, Rational, sin
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> distribute(2 * (x + y)), numeric_oracle(Pow(Rational(1, 4), Rational(1, 2)) * x)
    (Add(Mul(2, x), Mul(2, y)), Mul(Rational(1, 2), x))
    >>> integer_exponents(Pow(Mul(2, x, y), 5)), minus_sign(sin(-2 * x))
    (Mul(Pow(2, 5), Pow(x, 5), Pow(y, 5)), Mul(-1, sin(Mul(2, x))))
"""

import sympy

from exprcore_numbers import Add, Mul, NumberKind, Pow, cos, exp, sin
from translate import from_sympy, to_sympy


def _bottom_up(e, at_node):
    if e.is_atom:
        return e
    return at_node(e.head(*(_bottom_up(arg, at_node) for arg in e.args)))


def _is_number(e):
    return e.is_literal and e.kind is NumberKind


def _is_integer(e):
    return _is_number(e) and e.value == int(e.value)


def distribute(e):
    def at_node(e):
        if e.head == Mul and len(e.args) == 2:
            number, other = sorted(e.args, key=lambda arg: not _is_number(arg))
            if _is_number(number) and not other.is_atom and other.head == Add:
                return Add(*(Mul(number, term) for term in other.args))
        return e
    return _bottom_up(e, at_node)


def _symbol_free(e):
    return e.is_atom and not e.is_symbol or not e.is_atom and all(_symbol_free(arg) for arg in e.args)


UNSUPPORTED = (sympy.zoo, sympy.nan, sympy.oo, -sympy.oo)


def numeric_oracle(e):
    if e.is_atom:
        return e
    if _symbol_free(e):
        value = to_sympy(e, evaluate=True)
        if any(value.has(u) for u in UNSUPPORTED):
            return e
        try:
            return from_sympy(value)
        except ValueError:
            return e
    return e.head(*(numeric_oracle(arg) for arg in e.args))


def integer_exponents(e):
    def at_node(e):
        if e.head == Pow and _is_integer(e.args[1]):
            base, n = e.args
            if base.is_atom:
                return e
            if base.head == Pow:
                return Pow(base.args[0], Mul(base.args[1], n))
            if base.head == Mul:
                return Mul(*(Pow(factor, n) for factor in base.args))
            if base.head == exp:
                return exp(Mul(base.args[0], n))
        return e
    return _bottom_up(e, at_node)


def _negative_coefficient(e):
    return not e.is_atom and e.head == Mul and _is_number(e.args[0]) and e.args[0].value < 0


def minus_sign(e):
    def at_node(e):
        if e.head in (sin, cos) and _negative_coefficient(e.args[0]):
            inner = e.args[0]
            positive = Mul(NumberKind(-inner.args[0].value), *inner.args[1:])
            return Mul(-1, sin(positive)) if e.head == sin else cos(positive)
        return e
    return _bottom_up(e, at_node)


PROCEDURES = {
    "distribution of a number over a sum": distribute,
    "numeric evaluation beyond rational arithmetic": numeric_oracle,
    "integer predicate on an exponent": integer_exponents,
    "sign of a numeric coefficient": minus_sign,
}
