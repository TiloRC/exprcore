"""A function declared with evaluate_ground is computed where its arguments are ground expressions.

    >>> from nary import Add, Lt, Many, Mul, NumberKind, Pow, declare_function, exp, pi, sin
    >>> from nary.logic import Not, false, true
    >>> from nary.normalising import normalise
    >>> from nary.properties import declare_properties
    >>> two, three, x = NumberKind(2), NumberKind(3), NumberKind("x")

evaluate_ground takes ground expressions and gives a ground expression, or None to leave them.

    >>> sin.evaluate_ground(2 * pi), Not.evaluate_ground(true), Not.evaluate_ground(Lt(pi, 4))
    (0, false, None)
    >>> exp.evaluate_ground is None
    True

on_literals makes one from a function of Python values. It gives None beside any other argument.

    >>> Lt.evaluate_ground(two, three), Lt.evaluate_ground(two, pi)
    (true, None)

normalise calls it when every argument is ground, where e.head is not associative.

    >>> normalise(Lt(Pow(2, 3), 9)), normalise(Lt(x, 9)), normalise(sin(Mul(2, 3, pi)))
    (true, Lt(x, 9), 0)

Where e.head is associative and commutative, it is called with all the ground arguments.

    >>> Add.evaluate_ground(two, pi, three), normalise(Add(2, x, pi, 3))
    (Add(5, pi), Add(5, pi, x))

Where e.head is associative only, it is called with each run of neighbouring ground arguments.

    >>> Last = declare_function(
    ...     "Last", Many(NumberKind), returns=NumberKind, domain=true,
    ...     evaluate_ground=lambda *args: args[-1],
    ... )
    >>> declare_properties(Last, is_associative=True)
    >>> normalise(Last(2, pi, x, 3, 4))
    Last(pi, x, 4)
"""

from __future__ import annotations

from itertools import groupby
from typing import Callable

from ._core import Expr

__all__ = [
    "evaluated_where_every_argument_is_ground",
    "on_literals",
    "with_groups_of_ground_arguments_evaluated",
]


class on_literals:
    """Given to declare_function as evaluate_ground: compute on the values of literals.

    >>> from nary import Many, NumberKind, declare_function, pi
    >>> from nary.logic import true
    >>> from nary.normalising import normalise
    >>> from nary.properties import declare_properties
    >>> two, three, x = NumberKind(2), NumberKind(3), NumberKind("x")
    >>> larger = declare_function(
    ...     "larger", NumberKind, NumberKind, returns=NumberKind, domain=true,
    ...     evaluate_ground=on_literals(max),
    ... )
    >>> larger.evaluate_ground(two, three), larger.evaluate_ground(two, pi)
    (3, None)

    A ground argument that is not a literal stops it, and a symbol does not reach it.

    >>> largest = declare_function(
    ...     "largest", Many(NumberKind), returns=NumberKind, domain=true,
    ...     evaluate_ground=on_literals(max),
    ... )
    >>> declare_properties(largest, is_associative=True, is_commutative=True)
    >>> largest.evaluate_ground(two, pi, three), normalise(largest(2, pi, 3))
    (None, largest(2, 3, pi))
    >>> normalise(largest(2, x, 3))
    largest(3, x)
    """

    def __init__(self, function_of_values: Callable):
        self.function_of_values = function_of_values

    def returning_literals_of(self, kind: Callable) -> Callable:
        def evaluate_ground(*args: Expr) -> Expr | None:
            if not all(arg.is_literal for arg in args):
                return None
            value = self.function_of_values(*(arg.value for arg in args))
            return None if value is None else kind(value)

        return evaluate_ground


def evaluated_where_every_argument_is_ground(head: Expr, args: list[Expr]) -> Expr | None:
    """What head.evaluate_ground gives for args, where head is not associative.

    Args:
        head: A function.
        args: Its arguments, each already normalised.

    Returns:
        A ground expression, or None to leave head(*args) to the property steps.

    >>> from nary import Add, Lt, NumberKind, exp, pi
    >>> two, three, x = NumberKind(2), NumberKind(3), NumberKind("x")
    >>> evaluated_where_every_argument_is_ground(Lt, [two, three])
    true
    >>> [evaluated_where_every_argument_is_ground(Lt, args) for args in ([two, x], [two, pi])]
    [None, None]
    >>> [evaluated_where_every_argument_is_ground(head, [two, three]) for head in (exp, Add)]
    [None, None]
    """
    if head.evaluate_ground is None or head.properties.is_associative:
        return None
    if not all(arg.is_ground for arg in args):
        return None
    return head.evaluate_ground(*args)


def with_groups_of_ground_arguments_evaluated(head: Expr, args: list[Expr]) -> list[Expr]:
    """Replace each group of two or more ground arguments by what head.evaluate_ground gives.

    Args:
        head: A function.
        args: Its arguments, each already normalised.

    Returns:
        The new arguments, with the ground ones first where head.properties.is_commutative.
        args itself where nothing was evaluated or head is not associative.

    >>> from nary import Add, Lt, Many, NumberKind, declare_function, pi
    >>> from nary.logic import true
    >>> from nary.properties import declare_properties
    >>> one, two, four, x = NumberKind(1), NumberKind(2), NumberKind(4), NumberKind("x")
    >>> with_groups_of_ground_arguments_evaluated(Add, [one, two, x, pi, four])
    [7, pi, x]
    >>> with_groups_of_ground_arguments_evaluated(Add, [x, pi, four])
    [x, pi, 4]
    >>> with_groups_of_ground_arguments_evaluated(Lt, [one, two])
    [1, 2]

    Where the result has head as its own head, its arguments take the place of the group.

    >>> Row = declare_function(
    ...     "Row", Many(NumberKind), returns=NumberKind, domain=true,
    ...     evaluate_ground=lambda *args: Row(args[0], pi),
    ... )
    >>> declare_properties(Row, is_associative=True)
    >>> with_groups_of_ground_arguments_evaluated(Row, [one, two, x, four])
    [1, pi, x, 4]
    """
    if head.evaluate_ground is None or not head.properties.is_associative:
        return args
    grouped = args
    if head.properties.is_commutative:
        grouped = sorted(args, key=lambda arg: not arg.is_ground)
    new_args = []
    for is_ground, neighbours in groupby(grouped, key=lambda arg: arg.is_ground):
        neighbours = list(neighbours)
        evaluated = head.evaluate_ground(*neighbours) if is_ground and len(neighbours) > 1 else None
        if evaluated is None:
            new_args += neighbours
        elif not evaluated.is_atom and evaluated.head == head:
            new_args += evaluated.args
        else:
            new_args.append(evaluated)
    return args if new_args == grouped else new_args
