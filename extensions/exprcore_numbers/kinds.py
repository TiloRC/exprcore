from fractions import Fraction

from exprcore.core import declare_kind, declare_literal, literal_constant

__all__ = ["NumberKind", "Rational"]


def _turn_whole_fraction_into_int(value):
    """
    >>> _turn_whole_fraction_into_int(Fraction(4, 2)), _turn_whole_fraction_into_int(Fraction(1, 2))
    (2, Fraction(1, 2))
    """
    return value.numerator if value.denominator == 1 else value


def _write_as_rational(value):
    """
    >>> _write_as_rational(Fraction(-1, 2))
    'Rational(-1, 2)'
    """
    return f"Rational({value.numerator!r}, {value.denominator!r})"


NumberKind = declare_kind("NumberKind")
declare_literal(int, kind=NumberKind)
declare_literal(
    Fraction, kind=NumberKind, convert=_turn_whole_fraction_into_int, print_literal=_write_as_rational,
)


def Rational(numerator, denominator):
    """
    Args:
        numerator: An int.
        denominator: An int that is not 0.

    Returns:
        The literal constant of NumberKind whose value is Fraction(numerator, denominator).

    >>> Rational(2, 4), Rational(4, 2), Rational(1, -2)
    (Rational(1, 2), 2, Rational(-1, 2))
    >>> Rational(1, 2).literal
    NumberKind(Fraction(1, 2))
    """
    return literal_constant(Fraction(numerator, denominator), NumberKind)
