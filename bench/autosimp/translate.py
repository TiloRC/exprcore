"""to_sympy and from_sympy translate between exprcore numbers and SymPy without simplifying.

    >>> import sympy
    >>> from exprcore_numbers import NumberKind, Rational, I, pi, sin
    >>> x = NumberKind("x")
    >>> to_sympy(sin(pi) * Rational(1, 2) + I), to_sympy(sin(pi) * Rational(1, 2) + I, evaluate=True)
    (sin(pi)*(1/2) + I, I)
    >>> from_sympy(sympy.parse_expr("x + x/2 + sin(pi)", evaluate=False))
    Add(x, Mul(x, Pow(2, -1)), sin(pi))
"""

from fractions import Fraction

import sympy

from exprcore_numbers import E, I, Add, Mul, NumberKind, Pow, cos, exp, log, pi, sin

HEADS = {Add: sympy.Add, Mul: sympy.Mul, Pow: sympy.Pow, sin: sympy.sin, cos: sympy.cos, exp: sympy.exp, log: sympy.log}
CONSTANTS = {pi: sympy.pi, E: sympy.E, I: sympy.I}
SYMPY_HEADS = {v: k for k, v in HEADS.items()}
SYMPY_CONSTANTS = {v: k for k, v in CONSTANTS.items()}


def to_sympy(e, evaluate=False):
    if e.is_symbol:
        return sympy.Symbol(e.name)
    if e.is_literal:
        value = Fraction(e.value)
        return sympy.Rational(value.numerator, value.denominator)
    if e.is_constant:
        return CONSTANTS[e]
    args = [to_sympy(arg, evaluate) for arg in e.args]
    return HEADS[e.head](*args, evaluate=evaluate)


def from_sympy(s):
    if s.is_Symbol:
        return NumberKind(s.name)
    if s.is_Integer:
        return NumberKind(int(s))
    if s.is_Rational:
        return NumberKind(Fraction(int(s.p), int(s.q)))
    if s in SYMPY_CONSTANTS:
        return SYMPY_CONSTANTS[s]
    head = SYMPY_HEADS.get(type(s)) or SYMPY_HEADS.get(s.func)
    if head is None:
        raise ValueError(f"no translation for {s!r} of type {type(s).__name__}")
    return head(*(from_sympy(arg) for arg in s.args))
