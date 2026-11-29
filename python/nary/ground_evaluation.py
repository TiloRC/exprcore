"""A function declared with evaluate_ground is computed where its arguments are ground expressions.

    >>> from nary import Add, Lt, Many, Mul, NumberKind, Pow, declare_function, exp, pi, sin
    >>> from nary.logic import Not, false, true
    >>> from nary.normalising import normalise
    >>> from nary.properties import declare_properties
    >>> two, three, x = NumberKind(2), NumberKind(3), NumberKind("x")

evaluate_ground takes ground expressions and gives an expression, or None to leave them.

    >>> sin.evaluate_ground(2 * pi), Not.evaluate_ground(true), Not.evaluate_ground(Lt(pi, 4))
    (0, false, None)
    >>> exp.evaluate_ground is None
    True

It may give a Python value instead, which becomes a literal of the kind that the function returns.

    >>> Lt.evaluate_ground(two, three), normalise(Lt(2, 3))
    (True, true)

Where e.head is not associative, it is called with e.args when every one of them is ground.

    >>> normalise(Lt(Pow(2, 3), 9)), normalise(Lt(x, 9)), normalise(sin(Mul(2, 3, pi)))
    (true, Lt(x, 9), 0)

Where e.head is associative, it takes two arguments, and the ground ones in e.args are combined.

    >>> Add.evaluate_ground(two, three), Add.evaluate_ground(two, pi)
    (5, None)

Where e.head is commutative too, each ground argument is combined with the first that it can be.

    >>> normalise(Add(2, x, pi, 3)), normalise(Add(pi, 3, x, 2))
    (Add(5, pi, x), Add(5, pi, x))

Otherwise each is combined with the ground argument just before it only.

    >>> def later_number(first, second):
    ...     return second if first.is_literal and second.is_literal else None
    >>> Later = declare_function(
    ...     "Later", Many(NumberKind), returns=NumberKind, domain=true, evaluate_ground=later_number,
    ... )
    >>> declare_properties(Later, is_associative=True)
    >>> normalise(Later(1, 2, pi, 3, x, 4, 5))
    Later(2, pi, 3, x, 5)
"""

from __future__ import annotations

from itertools import groupby
from typing import Callable, Iterable

from ._core import Expr

__all__ = [
    "evaluated_where_every_argument_is_ground",
    "on_values",
    "with_ground_arguments_combined",
]


def on_values(function_of_values: Callable) -> Callable:
    """An evaluate_ground that computes on arg.value where every argument is a literal.

    Args:
        function_of_values: Called with the value of each argument.

    Returns:
        A function of expressions. It gives what function_of_values gives, or None where
        an argument is not a literal.

    >>> from nary import NumberKind, pi
    >>> larger = on_values(max)
    >>> larger(NumberKind(2), NumberKind(3)), larger(NumberKind(2), pi)
    (3, None)
    """
    def evaluate_ground(*args: Expr) -> object:
        if not all(arg.is_literal for arg in args):
            return None
        return function_of_values(*(arg.value for arg in args))

    return evaluate_ground


def evaluated_where_every_argument_is_ground(head: Expr, args: list[Expr]) -> Expr | None:
    """What head.evaluate_ground gives for args, where head is not associative.

    Args:
        head: A function.
        args: Its arguments, each already normalised.

    Returns:
        An expression, or None to leave head(*args) to the property steps.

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
    return _evaluated(head, args)


def with_ground_arguments_combined(head: Expr, args: list[Expr]) -> list[Expr]:
    """Replace two ground arguments by what head.evaluate_ground gives for them, while it can.

    Args:
        head: A function.
        args: Its arguments, each already normalised.

    Returns:
        The new arguments, with the ground ones first where head.properties.is_commutative.
        args itself where nothing was combined or head is not associative.

    >>> from nary import Add, Lt, Many, NumberKind, declare_function, pi
    >>> from nary.logic import true
    >>> from nary.properties import declare_properties
    >>> one, two, four, x = NumberKind(1), NumberKind(2), NumberKind(4), NumberKind("x")
    >>> with_ground_arguments_combined(Add, [one, pi, x, two, four])
    [7, pi, x]
    >>> with_ground_arguments_combined(Add, [x, pi, four]), with_ground_arguments_combined(Lt, [one, two])
    ([x, pi, 4], [1, 2])

    Where head is not commutative, only neighbours are combined, from left to right.

    >>> Row = declare_function(
    ...     "Row", Many(NumberKind), returns=NumberKind, domain=true, evaluate_ground=on_values(max),
    ... )
    >>> declare_properties(Row, is_associative=True)
    >>> with_ground_arguments_combined(Row, [one, pi, two, four, one, x, one, two])
    [1, pi, 4, x, 2]
    """
    if head.evaluate_ground is None or not head.properties.is_associative:
        return args
    commutative = head.properties.is_commutative
    grouped = sorted(args, key=lambda arg: not arg.is_ground) if commutative else args
    new_args = []
    for is_ground, neighbours in groupby(grouped, key=lambda arg: arg.is_ground):
        new_args += _combined(head, neighbours, commutative) if is_ground else neighbours
    return args if new_args == grouped else new_args


def _combined(head: Expr, ground_args: Iterable[Expr], commutative: bool) -> list[Expr]:
    kept = []
    for arg in ground_args:
        tried = range(len(kept)) if commutative else range(len(kept))[-1:]
        for i in tried:
            combined = _evaluated(head, [kept[i], arg])
            if combined is not None and (combined.is_atom or combined.head != head):
                kept[i] = combined
                break
        else:
            kept.append(arg)
    return kept


def _evaluated(head: Expr, args: list[Expr]) -> Expr | None:
    result = head.evaluate_ground(*args)
    if result is None or isinstance(result, Expr):
        return result
    return head.kind.output(result)
