"""Add is recorded as unordered and flat, and Pow is not unordered.

    >>> from exprcore.rewriting import is_flat, is_unordered
    >>> from exprcore_numbers import Add, NumberKind, Pow, symbol
    >>> from exprcore_numbers.arithmetic_rules import rules
    >>> is_unordered(Add), is_flat(Add), is_unordered(Pow)
    (True, True, False)

The rule a * 0 -> 0 erases a.

    >>> a = symbol("a", NumberKind)
    >>> [(r, r.erased) for r in rules if r.pattern == a * 0]
    [(Rule(Mul(a, 0), 0, name='mul_absorbing'), (a,))]

"""

from exprcore.normalising import property_rules
from exprcore.rewriting import rule

from .arithmetic import Add, Mul, Pow
from .elementary import exp, log
from .kinds import NumberKind
from .relational import Ne
from exprcore.core import symbol

a = symbol("a", NumberKind)

add = property_rules(Add) + [
    rule(a + a, 2 * a, name="add_self"),
    rule(Add(a, Mul(-1, a)), Add.properties.identity_element, name="add_inverse"),
]
mul = property_rules(Mul) + [
    rule(Mul(a, Pow(a, -1)), Mul.properties.identity_element, when=Ne(a, 0), name="mul_inverse"),
]
power = [
    rule(a ** 1, a, name="pow_one"),
    rule(a ** 0, 1, when=Ne(a, 0), name="pow_zero"),
]
exponential = [
    rule(exp(log(a)), a, when=Ne(a, 0), name="exp_log"),
]

rules = add + mul + power + exponential
