"""And, Not and Or build BoolKind expressions.

    >>> import exprcore_numbers as nr
    >>> from exprcore.assumptions import true
    >>> from exprcore_logic import And, Not, Or
    >>> x, y = nr.NumberKind("x"), nr.NumberKind("y")
    >>> And(x < y, Not(nr.Eq(x, y)), true)
    And(Lt(x, y), Not(Eq(x, y)), true)

A Python bool is not accepted where a BoolKind is required.

    >>> Or(x < y, True)
    Traceback (most recent call last):
        ...
    TypeError: Or expects BoolKind, got bool: True

Calling BoolKind with a Python bool gives true or false.

    >>> nr.BoolKind(True), nr.BoolKind(x == y), Or(x < y, nr.BoolKind(True))
    (true, false, Or(Lt(x, y), true))
"""

from exprcore.assumptions import BoolKind, declare_function, false, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties

__all__ = ["And", "Not", "Or"]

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
