"""Add is recorded as unordered and flat, and Pow is not unordered.

    >>> from exprcore.rewriting import is_flat, is_unordered
    >>> from exprcore_numbers import Add, NumberKind, Pow, accept_plain_values, symbol
    >>> from exprcore_numbers.arithmetic_rules import rules
    >>> accept_plain_values(NumberKind)
    >>> is_unordered(Add), is_flat(Add), is_unordered(Pow)
    (True, True, False)

The rule a * 0 -> 0 erases a.

    >>> a = symbol("a", NumberKind)
    >>> [(r, r.erased) for r in rules if r.pattern == a * 0]
    [(Rule(Mul(a, 0), 0, name='mul_absorbing'), (a,))]

"""

from exprcore.normalising import property_rules
from exprcore.rewriting import rule

from .arithmetic import Add, Mul, NegativeOne, Pow, one, two, zero
from .elementary import exp, log
from .kinds import NumberKind
from .relational import Ne
from exprcore.core import symbol

a = symbol("a", NumberKind)

add = property_rules(Add) + [
    rule(a + a, two * a, name="add_self"),
    rule(Add(a, Mul(NegativeOne, a)), Add.properties.identity_element, name="add_inverse"),
]
mul = property_rules(Mul) + [
    rule(Mul(a, Pow(a, NegativeOne)), Mul.properties.identity_element, when=Ne(a, zero), name="mul_inverse"),
]
power = [
    rule(a ** one, a, name="pow_one"),
    rule(a ** zero, one, when=Ne(a, zero), name="pow_zero"),
]
exponential = [
    rule(exp(log(a)), a, when=Ne(a, zero), name="exp_log"),
]

rules = add + mul + power + exponential
