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

from itertools import groupby

from ._core import Expr
from .traversal import _args_if_headed_by

__all__ = ["with_ground_arguments_evaluated"]


def with_ground_arguments_evaluated(head: Expr, args: list[Expr]) -> list[Expr]:
    """Replace ground arguments next to each other, or anywhere where head.is_commutative.

    Args:
        head: A function with head.is_associative.
        args: Its arguments, each already normalised.

    Returns:
        The arguments, with each group of ground ones replaced by what head.evaluate_ground
        gives for it, or args itself if that changed nothing.

    >>> from nary import Add, Many, NumberKind, declare_function, on_literals, pi
    >>> from nary.logic import true
    >>> from nary.properties import declare_properties
    >>> one, two, four, x = NumberKind(1), NumberKind(2), NumberKind(4), NumberKind("x")
    >>> with_ground_arguments_evaluated(Add, [one, two, x, pi, four])
    [7, pi, x]
    >>> Last = declare_function(
    ...     "Last", Many(NumberKind), returns=NumberKind, domain=true,
    ...     evaluate_ground=on_literals(lambda *values: values[-1], returns=NumberKind),
    ... )
    >>> declare_properties(Last, is_associative=True)
    >>> with_ground_arguments_evaluated(Last, [one, two, x, four])
    [2, x, 4]
    """
    evaluate_ground = head.evaluate_ground
    if evaluate_ground is None:
        return args
    ground_together = (
        sorted(args, key=lambda arg: not arg.is_ground) if head.is_commutative else args
    )
    new_args = []
    for is_ground, neighbours in groupby(ground_together, key=lambda arg: arg.is_ground):
        neighbours = list(neighbours)
        evaluated = evaluate_ground(*neighbours) if is_ground and len(neighbours) > 1 else None
        new_args += neighbours if evaluated is None else _args_if_headed_by(head, evaluated)
    return args if new_args == ground_together else new_args
