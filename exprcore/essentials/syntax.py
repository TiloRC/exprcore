"""accept_plain_values lets a plain value stand where an expression of a kind is expected.

    >>> from exprcore.core import Many, declare_function, declare_kind, declare_literal, literal_constant, symbol
    >>> from exprcore.essentials.syntax import accept_plain_values, accepts_plain_values, set_operator
    >>> Count = declare_kind("Count")
    >>> declare_literal(int, kind=Count)
    >>> n = symbol("n", Count)
    >>> Total = declare_function("Total", Many(Count), returns=Count)
    >>> accepts_plain_values(Count)
    False
    >>> accept_plain_values(Count)
    >>> Total(n, 3), Total(n, 3) == Total(n, literal_constant(3, Count)), accepts_plain_values(Count)
    (Total(n, 3), True, True)

The kind expected at each position selects the conversion.

    >>> declare_literal(str, kind=Count, input_only=True, convert=int)
    >>> Hour = declare_kind("Hour")
    >>> declare_literal(int, kind=Hour, convert=lambda n: n % 24, print_literal=lambda h: f"{h}h")
    >>> accept_plain_values(Hour)
    >>> At = declare_function("At", Count, Hour, returns=Count)
    >>> At("25", 25), At(25, 25).args[1].literal
    (At(25, 1h), Hour(1))

set_operator makes an operator build applications of a function, for the kinds of its two arguments.

    >>> n + 3
    Traceback (most recent call last):
        ...
    TypeError: unsupported operand type(s) for +: 'exprcore.Expr' and 'int'
    >>> set_operator(Total, "+")
    >>> n + 3, 3 + n
    (Total(n, 3), Total(3, n))
    >>> Vector = declare_kind("Vector")
    >>> v = symbol("v", Vector)
    >>> set_operator(declare_function("Scale", Count, Vector, returns=Vector), "*")
    >>> n * v, 2 * v
    (Scale(n, v), Scale(2, v))
"""

from exprcore.core import (
    _accept_plain_values as accept_plain_values,
    _accepts_plain_values as accepts_plain_values,
    _set_operator as set_operator,
)

__all__ = [
    "accept_plain_values",
    "accepts_plain_values",
    "set_operator",
]

for _function in (accept_plain_values, accepts_plain_values, set_operator):
    _function.__module__ = __name__
