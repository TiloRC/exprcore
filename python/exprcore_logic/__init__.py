"""And, Not and Or build BoolKind expressions.

    >>> import exprcore_numbers as nr
    >>> from exprcore_logic import And, Not, Or, true
    >>> x, y = nr.NumberKind("x"), nr.NumberKind("y")
    >>> And(x < y, Not(nr.Eq(x, y)), true)
    And(Lt(x, y), Not(Eq(x, y)), true)

true and false are the literals of BoolKind, so a Python bool is accepted where a BoolKind is required.

    >>> true.value, false.value, Or(x < y, True), Or(x < y, x == y)
    (True, False, Or(Lt(x, y), true), Or(Lt(x, y), false))
"""

from exprcore import Lambda, Many, declare_function, declare_kind
from exprcore.properties import declare_properties

__all__ = ["And", "BoolKind", "Not", "Or", "false", "true"]

BoolKind = declare_kind("BoolKind", literals=bool, print_literal=lambda value: "true" if value else "false")
true, false = BoolKind(True), BoolKind(False)

And = declare_function("And", Many(BoolKind), returns=BoolKind, domain=true)
Or = declare_function("Or", Many(BoolKind), returns=BoolKind, domain=true)
Not = declare_function("Not", BoolKind, returns=BoolKind, domain=true)

count, p = BoolKind("count"), BoolKind("p")
declare_properties(
    And, is_associative=True, is_commutative=True, identity_element=true,
    absorbing_element=false, repetition=Lambda((count, p), p),
)
declare_properties(
    Or, is_associative=True, is_commutative=True, identity_element=false,
    absorbing_element=true, repetition=Lambda((count, p), p),
)
