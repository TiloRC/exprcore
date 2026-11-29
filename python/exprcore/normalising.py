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
from .traversal import bottom_up_every_node

__all__ = ["normalise", "one_round_at_one_node"]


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
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> def showing_each_round(at_node):
    ...     return bottom_up_every_node(lambda node: print(node) or at_node(node))
    >>> _normalise_with(showing_each_round, (y + 0) + x)
    Add(0, y)
    Add(y)
    Add(x, y)
    Add(x, y)
    """
    if not isinstance(e, Expr):
        raise TypeError(f"normalise expects an expression, got {e!r}")
    known = known or (lambda condition: False)

    walk = traversal(lambda e: one_round_at_one_node(e, has_a_value))

    def holds(condition: Expr) -> bool:
        condition = walk(condition)
        return condition == true or known(condition) is True

    def has_a_value(e: Expr) -> bool:
        return _has_a_value(e, holds)

    return walk(e)


def one_round_at_one_node(e: Expr, has_a_value: Callable) -> Expr:
    """Evaluate e if its arguments are number literals, or else apply once each function that step registered.

    Args:
        e: A function applied to arguments, each already normalised, flattened and in
            order as arranged(e) leaves them.
        has_a_value: Called as has_a_value(arg). An argument is removed only where this
            returns True.

    Returns:
        e.head applied to the arguments that are left. Where the steps change nothing:
        if one argument is left, that argument, and if none is left,
        e.head.properties.identity_element unless that is None.

    >>> from exprcore_numbers import Add, BoolKind, Mul, NumberKind, log, sin
    >>> from exprcore.logic import And
    >>> x, y, p, q = NumberKind("x"), NumberKind("y"), BoolKind("p"), BoolKind("q")
    >>> one, two, zero = NumberKind(1), NumberKind(2), NumberKind(0)
    >>> def one_round(e):
    ...     return one_round_at_one_node(e, lambda arg: _has_a_value(arg, lambda condition: False))
    >>> one_round(Mul(one, x, y)), one_round(Add(one, two)), one_round(And(p, p, q)), one_round(And(p, q, p))
    (Mul(x, y), 3, And(p, q), And(p, q, p))
    >>> one_round(Mul(zero, sin(x))), one_round(Mul(zero, log(x)))
    (Mul(0), Mul(0, log(x)))
    >>> one_round(Add(zero, x)), one_round(Add(x)), one_round(Add()), one_round(sin(x))
    (Add(x), x, 0, sin(x))
    """
    head, args = e.head, list(e.args)
    literal = evaluate(head, args)
    if literal is not None:
        return literal
    properties = head.properties
    if not properties.is_associative and len(args) != 2:
        return e
    args_after_steps = apply_each_step_once(head, args, has_a_value)
    if properties.is_associative and args_after_steps != args:
        return head(*args_after_steps)
    if len(args_after_steps) == 1:
        return args_after_steps[0]
    if not args_after_steps and properties.identity_element is not None:
        return properties.identity_element
    return head(*args_after_steps)
