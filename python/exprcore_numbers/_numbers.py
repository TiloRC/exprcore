"""What the number functions give for literals: exact, and None above the size limit.

    >>> from exprcore_numbers import NumberKind, Rational, pi
    >>> zero, two, half, large = NumberKind(0), NumberKind(2), Rational(1, 2), NumberKind(2**MAX_BITS)
    >>> sum_of_two_numbers(two, half), product_of_two_numbers(two, half), real_part_of_a_number(half)
    (Fraction(5, 2), Fraction(1, 1), Rational(1, 2))
    >>> power_of_two_numbers(half, two), power_of_two_numbers(two, NumberKind(-1))
    (Fraction(1, 4), Fraction(1, 2))
    >>> are_equal(half, two), are_different(half, two), is_less(half, two), is_greater(half, two)
    (False, True, True, False)
    >>> is_at_most(two, two), is_at_least(half, two), is_less(two, pi), real_part_of_a_number(pi)
    (True, False, None, None)
    >>> [power_of_two_numbers(zero, exponent) for exponent in (zero, NumberKind(-1))]
    [None, None]
    >>> sum_of_two_numbers(two, pi), product_of_two_numbers(pi, pi), power_of_two_numbers(two, half)
    (None, None, None)
    >>> sum_of_two_numbers(large, two), product_of_two_numbers(large, two)
    (None, None)
    >>> [power_of_two_numbers(base, NumberKind(MAX_BITS + 1)) for base in (two, half)]
    [None, None]
"""

import operator
from fractions import Fraction
from functools import partial

__all__ = [
    "MAX_BITS", "are_different", "are_equal", "is_at_least", "is_at_most", "is_greater", "is_less",
    "power_of_two_numbers", "product_of_two_numbers", "real_part_of_a_number", "sum_of_two_numbers",
]

MAX_BITS = 14_000


def _of_values(function_of_values, *args):
    if all(arg.is_literal for arg in args):
        return function_of_values(*(arg.value for arg in args))
    return None


def _sum(a, b):
    bits_of_denominators = _bits(a.denominator) + _bits(b.denominator)
    if 1 + max(_bits(a.numerator), _bits(b.numerator)) + bits_of_denominators > MAX_BITS:
        return None
    return a + b


def _product(a, b):
    bits_of_numerator = _bits(a.numerator) + _bits(b.numerator)
    bits_of_denominator = _bits(a.denominator) + _bits(b.denominator)
    if max(bits_of_numerator, bits_of_denominator) > MAX_BITS:
        return None
    return a * b


def _power(base, exponent):
    if exponent.denominator != 1 or (base == 0 and exponent <= 0):
        return None
    if abs(exponent) * max(_bits(base.numerator), _bits(base.denominator)) > MAX_BITS:
        return None
    return Fraction(base) ** exponent


def _bits(n):
    """The least b with abs(n) <= 2**b.

    >>> [_bits(n) for n in (0, 1, -2, 3, 4, 5)]
    [0, 0, 1, 2, 2, 3]
    """
    return (abs(n) - 1).bit_length() if n else 0


def real_part_of_a_number(number):
    return number if number.is_literal else None


sum_of_two_numbers = partial(_of_values, _sum)
product_of_two_numbers = partial(_of_values, _product)
power_of_two_numbers = partial(_of_values, _power)
are_equal = partial(_of_values, operator.eq)
are_different = partial(_of_values, operator.ne)
is_less = partial(_of_values, operator.lt)
is_greater = partial(_of_values, operator.gt)
is_at_most = partial(_of_values, operator.le)
is_at_least = partial(_of_values, operator.ge)
