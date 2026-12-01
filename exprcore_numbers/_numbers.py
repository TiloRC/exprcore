"""Exact arithmetic on number literals.

    >>> from exprcore_numbers import Add, Lt, Mul, NumberKind, Pow, Rational
    >>> from exprcore.assumptions import evaluate
    >>> half, zero, two, x = Rational(1, 2), NumberKind(0), NumberKind(2), NumberKind("x")
    >>> evaluate(Add, [half, two]), evaluate(Mul, [half, two]), evaluate(Pow, [half, two])
    (Rational(5, 2), 1, Rational(1, 4))
    >>> evaluate(Lt, [half, two]), evaluate(Pow, [two, NumberKind(-1)])
    (true, Rational(1, 2))
    >>> evaluate(Pow, [zero, zero]), evaluate(Pow, [two, half]), evaluate(Mul, [two, x])
    (None, None, None)
    >>> evaluate(Pow, [two, NumberKind(MAX_BITS)]) == NumberKind(2**MAX_BITS)
    True
    >>> evaluate(Pow, [two, NumberKind(MAX_BITS + 1)]) is None
    True
"""

from fractions import Fraction
from math import prod

from exprcore.assumptions import false, true

from .kinds import NumberKind

__all__ = [
    "MAX_BITS", "add_literals", "compare_literals_with", "is_integer_literal", "keep_literal", "multiply_literals",
    "raise_literal_to_power",
]

MAX_BITS = 14_000


def _bits(n):
    """The least b with abs(n) <= 2**b.

    >>> [_bits(n) for n in (0, 1, -2, 3, 4, 5)]
    [0, 0, 1, 2, 2, 3]
    """
    return (abs(n) - 1).bit_length() if n else 0


def add_literals(*terms):
    terms = [term.value for term in terms]
    bits_of_largest_numerator = max((_bits(term.numerator) for term in terms), default=0)
    bits_of_denominators = sum(_bits(term.denominator) for term in terms)
    if _bits(len(terms)) + bits_of_largest_numerator + bits_of_denominators > MAX_BITS:
        return None
    return NumberKind(sum(terms))


def multiply_literals(*factors):
    factors = [factor.value for factor in factors]
    bits_of_numerators = sum(_bits(factor.numerator) for factor in factors)
    bits_of_denominators = sum(_bits(factor.denominator) for factor in factors)
    if max(bits_of_numerators, bits_of_denominators) > MAX_BITS:
        return None
    return NumberKind(prod(factors))


def raise_literal_to_power(base, exponent):
    base, exponent = base.value, exponent.value
    if exponent.denominator != 1 or (base == 0 and exponent <= 0):
        return None
    if abs(exponent) * max(_bits(base.numerator), _bits(base.denominator)) > MAX_BITS:
        return None
    return NumberKind(Fraction(base) ** exponent)


def keep_literal(x):
    return x


def is_integer_literal(x):
    """
    >>> from exprcore.assumptions import evaluate
    >>> from exprcore_numbers import IsInteger, NumberKind, Rational
    >>> evaluate(IsInteger, [NumberKind(-3)]), evaluate(IsInteger, [Rational(1, 2)])
    (true, false)
    """
    return true if x.value.denominator == 1 else false


def compare_literals_with(comparison):
    def compare_literals(lhs, rhs):
        return true if comparison(lhs.value, rhs.value) else false

    return compare_literals
