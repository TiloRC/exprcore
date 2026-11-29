"""A function declared with evaluate_ground is computed where its arguments are ground expressions.

    >>> from exprcore_numbers import Add, Lt, Many, Mul, NumberKind, Pow, declare_function, exp, log, pi, sin
    >>> from exprcore.logic import Not, false, true
    >>> from exprcore.normalising import normalise
    >>> from exprcore.properties import declare_properties
    >>> two, three, x = NumberKind(2), NumberKind(3), NumberKind("x")

evaluate_ground takes ground expressions and gives an expression, or None to leave them.

    >>> sin.evaluate_ground(2 * pi), Not.evaluate_ground(true), Not.evaluate_ground(Lt(pi, 4))
    (0, false, None)
    >>> exp.evaluate_ground is None
    True

Its result is used as it is: it must be normalised and keep an argument that may have no value.

    >>> Same = declare_function(
    ...     "Same", NumberKind, returns=NumberKind, domain=true, evaluate_ground=lambda e: Add(e, 0),
    ... )
    >>> normalise(Same(pi)), Mul.evaluate_ground(NumberKind(0), log(0)), normalise(Mul(2, 0, log(0)))
    (Add(pi, 0), None, Mul(0, log(0)))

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

from functools import partial
from itertools import groupby
from typing import Callable

from ._core import Expr

__all__ = [
    "evaluated_where_every_argument_is_ground",
    "with_ground_arguments_combined",
]


def evaluated_where_every_argument_is_ground(head: Expr, args: list[Expr]) -> Expr | None:
    """What head.evaluate_ground gives for args, where head is not associative.

    Args:
        head: A function.
        args: Its arguments, each already normalised.

    Returns:
        An expression, or None to leave head(*args) to the property steps.

    >>> from exprcore_numbers import Add, Lt, NumberKind, exp, pi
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

    >>> from exprcore_numbers import Add, Lt, NumberKind, pi
    >>> one, two, four, x = NumberKind(1), NumberKind(2), NumberKind(4), NumberKind("x")
    >>> with_ground_arguments_combined(Add, [one, pi, x, two, four])
    [7, pi, x]
    >>> with_ground_arguments_combined(Add, [x, pi, four]), with_ground_arguments_combined(Lt, [one, two])
    ([x, pi, 4], [1, 2])
    """
    if head.evaluate_ground is None or not head.properties.is_associative:
        return args
    combined_pair = partial(_combined_pair, head, set())
    if head.properties.is_commutative:
        ordered = sorted(args, key=lambda arg: not arg.is_ground)
        combine = _combine_with_the_first_earlier_one_it_can
    else:
        ordered, combine = args, _combine_with_the_one_just_before
    new_args = []
    for is_ground, neighbours in groupby(ordered, key=lambda arg: arg.is_ground):
        kept = []
        for arg in neighbours:
            if is_ground:
                combine(kept, arg, combined_pair)
            else:
                kept.append(arg)
        new_args += kept
    return args if new_args == ordered else new_args


def _combine_with_the_one_just_before(kept: list[Expr], arg: Expr, combined_pair: Callable) -> None:
    combined = combined_pair(kept[-1], arg) if kept else None
    if combined is None:
        kept.append(arg)
    else:
        kept[-1] = combined


def _combine_with_the_first_earlier_one_it_can(kept: list[Expr], arg: Expr, combined_pair: Callable) -> None:
    for i, earlier in enumerate(kept):
        combined = combined_pair(earlier, arg)
        if combined is not None:
            kept[i] = combined
            return
    kept.append(arg)


def _combined_pair(head: Expr, declined: set, first: Expr, second: Expr) -> Expr | None:
    if (first, second) not in declined:
        combined = _evaluated(head, [first, second])
        if combined is not None and (combined.is_atom or combined.head != head):
            return combined
        declined.add((first, second))
    return None


def _evaluated(head: Expr, args: list[Expr]) -> Expr | None:
    result = head.evaluate_ground(*args)
    if result is None or isinstance(result, Expr):
        return result
    return head.kind.output(result)
