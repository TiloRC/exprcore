"""normalise applies the steps of the properties that act on each head's arguments, from the leaves up.

    >>> from exprcore_numbers import BoolKind, NumberKind, Pow, log, sin
    >>> from exprcore.logic import And, Not, Or, false, true
    >>> from exprcore.normalising import normalise
    >>> x, y, p, q = NumberKind("x"), NumberKind("y"), BoolKind("p"), BoolKind("q")
    >>> normalise(y + (x + 0) + x * 1), normalise(Pow(y * (2 * x) * 1, 1))
    (Add(x, x, y), Pow(Mul(2, x, y), 1))
    >>> normalise(And(q, Or(p, false), q, true)), normalise(Not(Not(p)))
    (And(p, q), Not(Not(p)))
    >>> normalise(sin(x) * 0), normalise(log(x) * 0)
    (0, Mul(0, log(x)))
    >>> normalise(NumberKind(3) / 2 + 1), normalise(Pow(2, 3) < 9), normalise(x + 1 + 2)
    (Rational(5, 2), true, Add(1, 2, x))
"""

from __future__ import annotations

from typing import Callable

from exprcore_numbers._numbers import evaluate

from . import logic_rules  # noqa: F401
from ._core import Expr
from .arranging import flat_and_in_order
from .property_steps import after_the_first_step_that_changes_them, steps_apply_to
from .logic import true
from .rewriting import _has_a_value
from .traversal import bottom_up

__all__ = ["normalise", "normalised_application"]


def normalise(e: Expr, known: Callable[[Expr], object] | None = None) -> Expr:
    """Rewrite e using the properties of the functions in it, such as Add.properties.

    Args:
        e: The expression to rewrite.
        known: Called as known(condition). Where it returns True, an argument that has a
            value only if condition holds may be removed.

    Returns:
        The rewritten expression.

    >>> from exprcore_numbers import Ne, NumberKind, log
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> normalise((y + 0) + (x + y) * 1)
    Add(x, y, y)
    >>> normalise(log(x) * 0), normalise(log(x) * 0, lambda condition: condition == Ne(x, 0))
    (Mul(0, log(x)), 0)
    """
    return _normalise_with(bottom_up, e, known)


def _normalise_with(
    traversal: Callable, e: Expr, known: Callable[[Expr], object] | None = None,
) -> Expr:
    """
    >>> from exprcore_numbers import NumberKind
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> is_associative = lambda head: head.properties.is_associative
    >>> flattening_first = lambda at_node: bottom_up(at_node, flat=is_associative)
    >>> _normalise_with(flattening_first, (y + 0) + x)
    Add(x, y)
    """
    if not isinstance(e, Expr):
        raise TypeError(f"normalise expects an expression, got {e!r}")
    known = known or (lambda condition: False)

    def at_node(head: Expr, args: list[Expr]) -> Expr:
        return normalised_application(head, args, has_a_value)

    walk = traversal(at_node)

    def holds(condition: Expr) -> bool:
        condition = walk(condition)
        return condition == true or known(condition) is True

    def has_a_value(e: Expr) -> bool:
        return _has_a_value(e, holds)

    return walk(e)


def normalised_application(head: Expr, args: list[Expr], has_a_value: Callable) -> Expr:
    """Normalise head(*args), given that each of args is already normalised.

    Args:
        head: A function.
        args: Its arguments.
        has_a_value: Called as has_a_value(arg). An argument is removed only where this
            returns True.

    Returns:
        A number literal where evaluate gives one. Otherwise head applied to the arguments
        that are left when no step changes them. Where head is associative, or a step has
        left them: if one is left, that argument, and if none is left,
        head.properties.identity_element unless that is None.

    >>> from exprcore_numbers import Add, Mul, NumberKind, log, sin
    >>> x, y, zero, two = NumberKind("x"), NumberKind("y"), NumberKind(0), NumberKind(2)
    >>> def at_node(head, args):
    ...     return normalised_application(head, args, lambda arg: _has_a_value(arg, lambda condition: False))
    >>> at_node(Mul, [y, Mul(two, x), NumberKind(1)]), at_node(Add, [two, two])
    (Mul(2, x, y), 4)
    >>> at_node(Mul, [sin(x), zero]), at_node(Mul, [log(x), zero])
    (0, Mul(0, log(x)))
    >>> at_node(Add, [zero, x]), at_node(Add, []), at_node(sin, [x])
    (x, 0, sin(x))
    """
    args = flat_and_in_order(head, args)
    seen_before = []
    while args not in seen_before:
        literal = evaluate(head, args)
        if literal is not None:
            return literal
        if not steps_apply_to(head, args):
            if head.properties.is_associative:
                return _the_one_left_or_the_identity_element_or_the_application(head, args)
            return head(*args)
        seen_before.append(args)
        args = after_the_first_step_that_changes_them(head, args, has_a_value)
        if args == seen_before[-1] or not steps_apply_to(head, args):
            return _the_one_left_or_the_identity_element_or_the_application(head, args)
    raise RuntimeError(f"the steps for {head!r} never stop changing {args!r}")


def _the_one_left_or_the_identity_element_or_the_application(head: Expr, args: list[Expr]) -> Expr:
    if len(args) == 1:
        return args[0]
    if not args and head.properties.identity_element is not None:
        return head.properties.identity_element
    return head(*args)
