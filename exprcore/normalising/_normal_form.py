"""normalise applies the properties of each head to its arguments, from the leaves up.

    >>> from exprcore.assumptions import false, true
    >>> from exprcore.normalising import normalise
    >>> from exprcore_logic import And, Not, Or
    >>> from exprcore_numbers import BoolKind, NumberKind, Pow, log, sin
    >>> x, y, p, q = NumberKind("x"), NumberKind("y"), BoolKind("p"), BoolKind("q")
    >>> normalise(y + (x + 0) + x * 1), normalise(Pow(y * (2 * x) * 1, 1))
    (Add(y, Mul(2, x)), Pow(Mul(2, x, y), 1))
    >>> normalise(And(q, Or(p, false), q, true)), normalise(Not(Not(p)))
    (And(p, q), Not(Not(p)))
    >>> normalise(sin(x) * 0), normalise(log(x) * 0)
    (0, Mul(0, log(x)))
    >>> normalise(NumberKind(3) / 2 + 1), normalise(Pow(2, 3) < 9), normalise(x + 1 + 2)
    (Rational(5, 2), true, Add(1, 2, x))

A kind declared with convert={int: complex} calls complex on an int wherever the kind is given an int.

    >>> from exprcore.core import declare_kind
    >>> Gaussian = declare_kind("Gaussian", literals=complex, convert={int: complex})
    >>> Gaussian(3), Gaussian(2j)
    ((3+0j), 2j)

normalise adds counts with their own +, assumed to commute and associate, and writes 0 and 1 as convert says.

    >>> from exprcore.assumptions import declare_function
    >>> from exprcore.core import Lambda, Many
    >>> from exprcore.normalising import declare_properties
    >>> z, count = Gaussian("z"), Gaussian("count")
    >>> Turn = declare_function("Turn", count, z, returns=Gaussian, domain=true)
    >>> Sum = declare_function("Sum", Many(Gaussian), returns=Gaussian, domain=true)
    >>> declare_properties(Sum, is_associative=True, repetition=Lambda((count, z), Turn(count, z)))
    >>> normalise(Sum(z, Turn(1j, z))), normalise(Sum(Turn(1j, z), Turn(-1j, z), z))
    (Turn((1+1j), z), z)
"""

from __future__ import annotations

from typing import Callable

from exprcore.assumptions import _holds, evaluate
from exprcore.core import Expr

from ._combining import combine_arguments
from ._properties import _normalise_natively
from ._traversal import bottom_up_every_node

__all__ = ["normalise"]


def normalise(e: Expr, ask: Callable[[Expr], bool | None] | None = None) -> Expr:
    """Rewrite e using the properties of the functions in it, such as Add.properties.

    Args:
        e: The expression to rewrite.
        ask: Called as ask(condition). Returns True if condition holds, False if it does
            not, and None if it cannot tell. Where it returns True, an argument that has a
            value only if condition holds may be removed.

    Returns:
        The rewritten expression.

    >>> from exprcore_numbers import Ne, NumberKind, log
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> normalise((y + 0) + (x + y) * 1)
    Add(x, Mul(2, y))
    >>> normalise(log(x) * 0), normalise(log(x) * 0, lambda condition: condition == Ne(x, 0))
    (Mul(0, log(x)), 0)
    """
    if not isinstance(e, Expr):
        raise TypeError(f"normalise expects an expression, got {e!r}")
    return _normalise_natively(e, ask or None)


def _normalise_with(
    traversal: Callable, e: Expr, ask: Callable[[Expr], bool | None] | None = None,
) -> Expr:
    """
    >>> from exprcore.normalising import bottom_up
    >>> from exprcore_numbers import NumberKind
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> is_associative = lambda head: head.properties.is_associative
    >>> flattening_first = lambda at_node: bottom_up(at_node, flat=is_associative)
    >>> _normalise_with(flattening_first, (y + 0) + x)
    Add(x, y)
    """
    if not isinstance(e, Expr):
        raise TypeError(f"normalise expects an expression, got {e!r}")
    ask = ask or (lambda condition: False)

    def literal_or_combined(head: Expr, args: list[Expr]) -> Expr:
        literal = evaluate(head, args)
        return combine_arguments(head, args, holds, literal_or_combined) if literal is None else literal

    walk = traversal(literal_or_combined)

    def holds(condition: Expr) -> bool:
        return _holds(walk(condition), ask)

    return walk(e)
