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
    """Build head(*args) with nothing left for normalise to do to it, given arguments that are like that already.

    Args:
        head: A function.
        args: Its arguments, each already normalised.
        has_a_value: Called as has_a_value(arg). An argument is removed only where this
            returns True.

    Returns:
        A number literal where evaluate(head, args) gives one. Otherwise head applied to
        the arguments that are left. If one is left, that argument. If none is left,
        head.properties.identity_element unless that is None.

    >>> from exprcore_numbers import Add, Mul, NumberKind, log, sin
    >>> x, y, zero, two = NumberKind("x"), NumberKind("y"), NumberKind(0), NumberKind(2)
    >>> def at_node(head, args):
    ...     return normalised_application(head, args, lambda arg: _has_a_value(arg, lambda condition: False))
    >>> at_node(Mul, [y, Mul(two, x), NumberKind(1)]), at_node(Add, [two, Add(two, two)])
    (Mul(2, x, y), 6)
    >>> at_node(Mul, [sin(x), zero]), at_node(Mul, [log(x), zero])
    (0, Mul(0, log(x)))
    >>> at_node(Add, [zero, x]), at_node(Add, []), at_node(sin, [x])
    (x, 0, sin(x))
    """
    properties = head.properties
    if properties.is_associative:
        args = [inner for arg in args for inner in _args_if_headed_by(head, arg)]
    literal = evaluate(head, args)
    if literal is not None:
        return literal
    if properties.is_associative or len(args) == 2:
        args = _after_the_steps_until_unchanged(head, args, has_a_value)
        if len(args) == 1:
            return args[0]
        if not args and properties.identity_element is not None:
            return properties.identity_element
    return head(*(sorted(args, key=repr) if properties.is_commutative else args))


def _args_if_headed_by(head: Expr, e: Expr) -> list[Expr]:
    return [e] if e.is_atom or e.head != head else list(e.args)


def _after_the_steps_until_unchanged(head: Expr, args: list[Expr], has_a_value: Callable) -> list[Expr]:
    seen_before = set()
    while True:
        if head.properties.is_commutative:
            args = sorted(args, key=repr)
        if tuple(args) in seen_before:
            raise RuntimeError(f"the steps for {head!r} never stop changing {args!r}")
        seen_before.add(tuple(args))
        args_after_steps = apply_each_step_once(head, args, has_a_value)
        if args_after_steps == args:
            return args
        args = args_after_steps
