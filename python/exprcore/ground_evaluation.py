"""A function declared with evaluate_ground is computed where its arguments are ground expressions.

    >>> from exprcore_numbers import Add, Lt, Many, Mul, NumberKind, Pow, declare_function, exp, log, pi, sin
    >>> from exprcore.ground_evaluation import ground_evaluated
    >>> from exprcore.logic import Not, false, true
    >>> from exprcore.normalising import normalise
    >>> from exprcore.properties import declare_properties
    >>> two, three, x = NumberKind(2), NumberKind(3), NumberKind("x")

evaluate_ground takes ground expressions and gives an expression, or None to leave them.

    >>> sin.evaluate_ground(2 * pi), Not.evaluate_ground(true), Not.evaluate_ground(Lt(pi, 4))
    (0, false, None)
    >>> exp.evaluate_ground is None
    True

The arguments of its result are used as they are: it must keep one that may have no value.

    >>> SinOfSame = declare_function(
    ...     "SinOfSame", NumberKind, returns=NumberKind, domain=true, evaluate_ground=lambda e: sin(Add(e, 0)),
    ... )
    >>> normalise(SinOfSame(pi)), Mul.evaluate_ground(NumberKind(0), log(0)), normalise(Mul(2, 0, log(0)))
    (sin(Add(pi, 0)), None, Mul(0, log(0)))

It may give a Python value instead, which becomes a literal of the kind that the function returns.

    >>> Lt.evaluate_ground(two, three), normalise(Lt(2, 3))
    (True, true)

ground_evaluated(e) is the one function that calls it: it gives an expression in place of e, or None.

    >>> ground_evaluated(Lt(two, three)), ground_evaluated(Lt(two, x)), ground_evaluated(exp(two))
    (true, None, None)

normalise takes turns at each node: ground_evaluated first, then the property steps on what is left.

    >>> ground_evaluated(Add(two, x, NumberKind(-2))), normalise(Add(2, x, -2)), normalise(Add(pi, 0))
    (Add(0, x), x, pi)

Where e.head is not associative, it is called with e.args when e.is_ground.

    >>> normalise(Lt(Pow(2, 3), 9)), normalise(Lt(x, 9)), normalise(sin(Mul(2, 3, pi)))
    (true, Lt(x, 9), 0)

Where e.head is associative, it takes two arguments, and the ground ones in e.args are combined.

    >>> Add.evaluate_ground(two, three), Add.evaluate_ground(two, pi), ground_evaluated(Add(two, pi, three))
    (5, None, Add(5, pi))

Where e.head is commutative too, each ground argument is combined with the first that it can be.

    >>> ground_evaluated(Add(x, pi, three, two)), normalise(Add(2, x, pi, 3)), normalise(Add(pi, 3, x, 2))
    (Add(5, pi, x), Add(5, pi, x), Add(5, pi, x))

Otherwise each is combined with the ground argument just before it only.

    >>> def later_number(first, second):
    ...     return second if first.is_literal and second.is_literal else None
    >>> Later = declare_function(
    ...     "Later", Many(NumberKind), returns=NumberKind, domain=true, evaluate_ground=later_number,
    ... )
    >>> declare_properties(Later, is_associative=True)
    >>> ground_evaluated(Later(1, 2, pi, 3, x, 4, 5)), ground_evaluated(Later(1, pi, x, 5))
    (Later(2, pi, 3, x, 5), None)
"""

from __future__ import annotations

from functools import partial
from itertools import groupby
from typing import Callable

from ._core import Expr

__all__ = ["ground_evaluated"]


def ground_evaluated(e: Expr) -> Expr | None:
    """What e.head.evaluate_ground makes of the ground expressions among e.args.

    Args:
        e: An expression whose arguments are each already normalised.

    Returns:
        The expression that replaces e, or None where there is nothing to evaluate.

    >>> from exprcore_numbers import Add, Lt, NumberKind, exp, pi, sin
    >>> two, three, x = NumberKind(2), NumberKind(3), NumberKind("x")
    >>> ground_evaluated(Lt(two, three)), ground_evaluated(Add(two, x, three))
    (true, Add(5, x))
    >>> [ground_evaluated(e) for e in (Add(two, x), Lt(two, x), sin(x), exp(two), x, two)]
    [None, None, None, None, None, None]
    >>> ground_evaluated(Add(two, three)), ground_evaluated(Add(x, pi, two))
    (5, None)
    """
    if e.is_atom or e.head.evaluate_ground is None:
        return None
    if e.head.properties.is_associative:
        return _with_pairs_of_ground_arguments_combined(e)
    if not e.is_ground:
        return None
    evaluated = _evaluated(e.head, e.args)
    return None if evaluated == e else evaluated


def _with_pairs_of_ground_arguments_combined(e: Expr) -> Expr | None:
    """
    >>> from exprcore_numbers import Add, NumberKind, pi
    >>> one, two, four, x = NumberKind(1), NumberKind(2), NumberKind(4), NumberKind("x")
    >>> _with_pairs_of_ground_arguments_combined(Add(one, pi, x, two, four))
    Add(7, pi, x)
    >>> _with_pairs_of_ground_arguments_combined(Add(one, two, four))
    7
    >>> _with_pairs_of_ground_arguments_combined(Add(x, pi, four)) is None
    True
    """
    head = e.head
    combined_pair = partial(_combined_pair, head, set())
    if head.properties.is_commutative:
        ordered = sorted(e.args, key=lambda arg: (not arg.is_ground, repr(arg)))
        combine = _combine_with_the_first_earlier_one_it_can
    else:
        ordered, combine = list(e.args), _combine_with_the_one_just_before
    new_args = []
    for is_ground, neighbours in groupby(ordered, key=lambda arg: arg.is_ground):
        kept = []
        for arg in neighbours:
            if is_ground:
                combine(kept, arg, combined_pair)
            else:
                kept.append(arg)
        new_args += kept
    if new_args == ordered:
        return None
    return new_args[0] if len(new_args) == 1 else head(*new_args)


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
