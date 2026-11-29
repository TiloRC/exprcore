"""A function may be declared with evaluate_ground, which computes it on ground expressions.

    >>> from nary import Add, Mul, NumberKind, Pow, exp, pi, sin
    >>> from nary.logic import Not, false, true
    >>> from nary.normalising import normalise
    >>> two, three, five, x = NumberKind(2), NumberKind(3), NumberKind(5), NumberKind("x")
    >>> Add.evaluate_ground(two, three), Add.evaluate_ground(two, pi, three)
    (5, Add(5, pi))
    >>> Add.evaluate_ground(five, pi), Pow.evaluate_ground(NumberKind(0), NumberKind(-1))
    (None, None)
    >>> sin.evaluate_ground(2 * pi), Not.evaluate_ground(true), exp.evaluate_ground
    (0, false, None)
    >>> normalise(Add(2, x, pi, 3)), normalise(sin(Mul(2, 3, pi))), normalise(Not(Not(true)))
    (Add(5, pi, x), 0, true)
"""

from __future__ import annotations

from ._core import Expr
from .grouping import with_groups_replaced

__all__ = ["with_ground_arguments_evaluated"]


def with_ground_arguments_evaluated(head: Expr, args: list[Expr]) -> list[Expr]:
    """Replace each group of ground arguments by what head.evaluate_ground gives for it.

    Args:
        head: A function with head.properties.is_associative.
        args: Its arguments, each already normalised.

    Returns:
        The arguments, or args itself if nothing was evaluated. Ground arguments form
        groups as in with_groups_replaced.

    >>> from nary import Add, NumberKind, pi
    >>> one, two, four, x = NumberKind(1), NumberKind(2), NumberKind(4), NumberKind("x")
    >>> with_ground_arguments_evaluated(Add, [one, two, x, pi, four])
    [7, pi, x]
    """
    if head.evaluate_ground is None:
        return args
    return with_groups_replaced(
        head, args, lambda arg: arg.is_ground, lambda group: head.evaluate_ground(*group),
    )
