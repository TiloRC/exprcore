"""normalise applies the properties of each head to its arguments, from the leaves up.

    >>> from exprcore.assumptions import false, true
    >>> from exprcore.normalising import normalise
    >>> from exprcore_logic import And, Not, Or
    >>> from exprcore_numbers import BoolKind, NumberKind, Pow, log, sin
    >>> x, y, p, q = NumberKind("x"), NumberKind("y"), BoolKind("p"), BoolKind("q")
    >>> normalise(y + (x + 0) + x * 1), normalise(Pow(y * (2 * x) * 1, 1))
    (Add(y, Mul(2, x)), Pow(Mul(2, x, y), 1))
    >>> normalise(And(q, Or(p, false), q, true)), normalise(Not(Not(p)))
    (And(p, q), Not(Not(p)))
    >>> normalise(sin(x) * 0), normalise(log(x) * 0)
    (0, Mul(0, log(x)))
    >>> normalise(NumberKind(3) / 2 + 1), normalise(Pow(2, 3) < 9), normalise(x + 1 + 2)
    (Rational(5, 2), true, Add(3, x))

A kind declared with convert={int: complex} calls complex on an int wherever the kind is given an int.

    >>> from exprcore.core import declare_kind
    >>> Gaussian = declare_kind("Gaussian", literals=complex, convert={int: complex})
    >>> Gaussian(3), Gaussian(2j)
    ((3+0j), 2j)

normalise adds counts with their own +, assumed to commute and associate, and writes 0 and 1 as convert says.

    >>> from exprcore.assumptions import declare_function
    >>> from exprcore.core import Lambda, Many
    >>> from exprcore.normalising import declare_properties
    >>> z, count = Gaussian("z"), Gaussian("count")
    >>> Turn = declare_function("Turn", count, z, returns=Gaussian, domain=true)
    >>> Sum = declare_function("Sum", Many(Gaussian), returns=Gaussian, domain=true)
    >>> declare_properties(Sum, is_associative=True, repetition=Lambda((count, z), Turn(count, z)))
    >>> normalise(Sum(z, Turn(1j, z))), normalise(Sum(Turn(1j, z), Turn(-1j, z), z))
    (Turn((1+1j), z), z)
"""

from __future__ import annotations

from typing import Callable, Iterable

from exprcore.assumptions import _holds, evaluate
from exprcore.core import Expr

from ._choosing import _Choice, _choice
from ._combining import combine_arguments
from ._properties import _properties_of
from ._traversal import bottom_up_every_node

__all__ = ["normalise"]


def normalise(
    e: Expr,
    ask: Callable[[Expr], bool | None] | None = None,
    *,
    only_properties: Iterable | None = None,
    without_properties: Iterable | None = None,
    only_functions: Iterable | None = None,
    without_functions: Iterable | None = None,
) -> Expr:
    """Rewrite e using the properties of the functions in it, such as Add.properties.

    Args:
        e: The expression to rewrite.
        ask: Called as ask(condition). Returns True if condition holds, False if it does
            not, and None if it cannot tell. Where it returns True, an argument that has a
            value only if condition holds may be removed.
        only_properties: The names of the properties to apply, such as "repetition", or
            ("repetition", Add, Mul) for that property of those functions only. "evaluate"
            is given like a property name: no function is evaluated unless it is given.
        without_properties: The names of the properties not to apply, in the same form.
            "evaluate" is given like a property name.
        only_functions: The functions whose properties and evaluate to apply, such as Add,
            or (Mul, "absorbing_element", "evaluate") for those of that function only.
        without_functions: The functions whose properties and evaluate not to apply, in the
            same form.

    Returns:
        The rewritten expression.

    >>> from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, log
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> normalise((y + 0) + (x + y) * 1)
    Add(x, Mul(2, y))
    >>> normalise(log(x) * 0), normalise(log(x) * 0, lambda condition: condition == Ne(x, 0))
    (Mul(0, log(x)), 0)
    >>> normalise(Add(y, x, x, 0), only_properties=["is_associative", "identity_element"])
    Add(y, x, x)
    >>> normalise(Add(y, x, x, 0), without_properties=["repetition"])
    Add(x, x, y)
    >>> normalise(Mul(y, Mul(x, x), 2, 3), only_functions=[Mul], without_properties=["is_commutative"])
    Mul(y, Pow(x, 2), 6)
    >>> normalise(Add(Mul(2, 3), Mul(x, 0)), without_functions=[(Mul, "absorbing_element")])
    Add(6, Mul(0, x))
    >>> e = Add(y, Mul(2, 3), x, 1, 2, x)
    >>> normalise(e), normalise(e, without_properties=["evaluate"])
    (Add(9, y, Mul(2, x)), Add(1, 2, Mul(2, 3), y, Mul(2, x)))
    >>> normalise(e, without_properties=[("evaluate", Mul)]), normalise(e, without_functions=[(Mul, "evaluate")])
    (Add(3, Mul(2, 3), y, Mul(2, x)), Add(3, Mul(2, 3), y, Mul(2, x)))
    >>> normalise(e, only_properties=["is_associative", "evaluate"]), normalise(e, only_properties=["is_associative"])
    (Add(y, 6, x, 3, x), Add(y, Mul(2, 3), x, 1, 2, x))
    >>> normalise(Add(Add(1, 2), Mul(2, 3)), only_functions=[(Add, "evaluate")])
    Add(3, Mul(2, 3))
    """
    choice = _choice(only_properties, without_properties, only_functions, without_functions)
    return _normalise_with(bottom_up_every_node, e, ask, choice)


def _normalise_with(
    traversal: Callable, e: Expr, ask: Callable[[Expr], bool | None] | None = None, choice: _Choice | None = None,
) -> Expr:
    """
    >>> from exprcore.normalising import bottom_up
    >>> from exprcore_numbers import NumberKind
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> _normalise_with(bottom_up, (y + 0) + x)
    Add(x, y)
    """
    if not isinstance(e, Expr):
        raise TypeError(f"normalise expects an expression, got {e!r}")
    ask = ask or (lambda condition: False)

    def walk_applying(properties_of: Callable, evaluates: Callable) -> Callable:
        def literal_or_combined(head: Expr, args: list[Expr]) -> Expr:
            literal = evaluate(head, args) if evaluates(head) else None
            if literal is None:
                return combine_arguments(head, args, holds, literal_or_combined, properties_of, evaluates)
            return literal

        return traversal(literal_or_combined, lambda head: properties_of(head).is_associative)

    walk_with_every_property = walk_applying(_properties_of, _every_function)
    walk = walk_with_every_property if choice is None else walk_applying(choice.properties_of, choice.evaluates)

    def holds(condition: Expr) -> bool:
        return _holds(walk_with_every_property(condition), ask)

    return walk(e)


def _every_function(head: Expr) -> bool:
    return True
