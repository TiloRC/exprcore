"""And, Not and Or build BoolKind expressions.

    >>> import exprcore_numbers as nr
    >>> from exprcore.essentials.booleans import true
    >>> from exprcore_logic import And, Not, Or
    >>> x, y = nr.symbols("x y", nr.NumberKind)
    >>> And(x < y, Not(nr.Eq(x, y)), true)
    And(Lt(x, y), Not(Eq(x, y)), true)

A Python bool is not accepted where a BoolKind is required, and neither is a literal.

    >>> Or(x < y, True)
    Traceback (most recent call last):
        ...
    TypeError: Or expects BoolKind, got bool: True; literal_constant(True, BoolKind) is the expression that holds it
    >>> Or(x < y, nr.BoolKind(True))
    Traceback (most recent call last):
        ...
    TypeError: Or expects BoolKind, got Literal: BoolKind(True); literal_constant(BoolKind(True)) is the expression that holds it

true and false are the literal constants that hold the literals of BoolKind.

    >>> true.literal, nr.literal_constant(nr.BoolKind(x == y)), true == nr.BoolKind(True)
    (BoolKind(True), false, False)
"""

from exprcore.core import Many, declare_function
from exprcore.definedness import register_domain
from exprcore.essentials.booleans import BoolKind, false, true
from exprcore.normalising import register_properties

__all__ = ["And", "Not", "Or"]

And = declare_function("And", Many(BoolKind), returns=BoolKind)
Or = declare_function("Or", Many(BoolKind), returns=BoolKind)
Not = declare_function("Not", BoolKind, returns=BoolKind)

register_domain(And, true)
register_domain(Or, true)
register_domain(Not, true)

register_properties(
    And, is_associative=True, is_commutative=True, identity_element=true,
    absorbing_element=false, is_idempotent=True,
)
register_properties(
    Or, is_associative=True, is_commutative=True, identity_element=false,
    absorbing_element=true, is_idempotent=True,
)
