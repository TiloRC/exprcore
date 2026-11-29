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
    (Rational(5, 2), true, Add(3, x))
"""

from __future__ import annotations

from typing import Callable

from . import logic_rules  # noqa: F401
from ._core import Expr
from .ground_evaluation import ground_evaluated
from .property_steps import apply_property_steps
from .logic import true
from .rewriting import _has_a_value
from .traversal import bottom_up_every_node

__all__ = ["normalise"]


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

    def at_node(head: Expr, args: list[Expr]) -> Expr:
        return _ground_evaluation_and_property_steps_in_turn(head(*args), has_a_value)

    walk = traversal(at_node)

    def holds(condition: Expr) -> bool:
        condition = walk(condition)
        return condition == true or known(condition) is True

    def has_a_value(e: Expr) -> bool:
        return _has_a_value(e, holds)

    return walk(e)


def _ground_evaluation_and_property_steps_in_turn(e: Expr, has_a_value: Callable) -> Expr:
    """Evaluate what is ground in e, apply the property steps to what is left, until neither changes it.

    >>> from exprcore_numbers import Add, Lt, NumberKind, pi
    >>> two, x = NumberKind(2), NumberKind("x")
    >>> in_turn = lambda e: _ground_evaluation_and_property_steps_in_turn(e, lambda arg: True)
    >>> in_turn(Lt(two, pi)), in_turn(Lt(two, NumberKind(3))), in_turn(Add(two, NumberKind(-2)))
    (Lt(2, pi), true, 0)
    >>> in_turn(Add(x, two, pi, NumberKind(-2))), in_turn(Add(pi, NumberKind(0)))
    (Add(pi, x), pi)
    """
    seen_before = set()
    evaluated = ground_evaluated(e)
    if evaluated is None:
        evaluated = e
    while not evaluated.is_atom:
        e = apply_property_steps(evaluated.head, list(evaluated.args), has_a_value)
        evaluated = ground_evaluated(e)
        if evaluated is None:
            return e
        if e in seen_before:
            raise RuntimeError(f"ground evaluation and the steps never stop changing {e!r}")
        seen_before.add(e)
    return evaluated
