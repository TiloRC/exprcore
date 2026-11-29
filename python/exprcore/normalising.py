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
from .property_steps import apply_each_step_once
from .logic import true
from .rewriting import _has_a_value
from .traversal import arguments_in_order, bottom_up_every_node

__all__ = ["apply_property_steps", "normalise"]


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
    return _normalise_with(bottom_up_every_node, e, known)


def _normalise_with(
    traversal: Callable, e: Expr, known: Callable[[Expr], object] | None = None,
) -> Expr:
    """
    >>> from exprcore_numbers import NumberKind
    >>> from exprcore.traversal import bottom_up
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> is_associative = lambda head: head.properties.is_associative
    >>> flattening_first = lambda at_node: bottom_up(at_node, flat=is_associative)
    >>> _normalise_with(flattening_first, (y + 0) + x)
    Add(x, y)
    """
    if not isinstance(e, Expr):
        raise TypeError(f"normalise expects an expression, got {e!r}")
    known = known or (lambda condition: False)

    def literal_or_property_steps(head: Expr, args: list[Expr]) -> Expr:
        literal = evaluate(head, args)
        return apply_property_steps(head, args, has_a_value) if literal is None else literal

    walk = traversal(literal_or_property_steps)

    def holds(condition: Expr) -> bool:
        condition = walk(condition)
        return condition == true or known(condition) is True

    def has_a_value(e: Expr) -> bool:
        return _has_a_value(e, holds)

    return walk(e)


def apply_property_steps(head: Expr, args: list[Expr], has_a_value: Callable) -> Expr:
    """Build head(*args), with args in order and changed by the functions that step registered.

    Args:
        head: A function.
        args: Its arguments, each already normalised. Where head.properties.is_associative,
            none of them has head as its own head.
        has_a_value: Called as has_a_value(arg). An argument is removed only where this
            returns True.

    Returns:
        head applied to the arguments that are left. If one is left, that argument.
        If none is left, head.properties.identity_element unless that is None.

    >>> from exprcore_numbers import Add, BoolKind, Mul, NumberKind, log, sin
    >>> from exprcore.logic import And
    >>> x, y, p, q = NumberKind("x"), NumberKind("y"), BoolKind("p"), BoolKind("q")
    >>> has_a_value = lambda e: _has_a_value(e, lambda condition: False)
    >>> apply_property_steps(Mul, [y, x, NumberKind(2), NumberKind(1)], has_a_value)
    Mul(2, x, y)
    >>> apply_property_steps(And, [p, q, p], has_a_value)
    And(p, q)
    >>> zero = NumberKind(0)
    >>> apply_property_steps(Mul, [sin(x), zero], has_a_value)
    0
    >>> apply_property_steps(Mul, [log(x), zero], has_a_value)
    Mul(0, log(x))
    >>> apply_property_steps(Add, [], has_a_value), apply_property_steps(sin, [x], has_a_value)
    (0, sin(x))
    """
    properties = head.properties
    if not properties.is_associative and len(args) != 2:
        return head(*arguments_in_order(head, args))
    seen_before = set()
    while True:
        args = arguments_in_order(head, args)
        if tuple(args) in seen_before:
            raise RuntimeError(f"the steps for {head!r} never stop changing {args!r}")
        seen_before.add(tuple(args))
        args_after_steps = apply_each_step_once(head, args, has_a_value)
        if args_after_steps == args:
            break
        args = args_after_steps
    if len(args) == 1:
        return args[0]
    if not args and properties.identity_element is not None:
        return properties.identity_element
    return head(*args)
