from __future__ import annotations

from ._core import Expr

__all__ = ["flat_and_in_order", "in_order"]


def flat_and_in_order(head: Expr, args: list[Expr]) -> list[Expr]:
    """Write args the one way normalise leaves the arguments of head.

    >>> from exprcore_numbers import Add, NumberKind, Pow
    >>> x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
    >>> Add.properties.is_associative, Add.properties.is_commutative
    (True, True)
    >>> flat_and_in_order(Add, [z, Add(y, Add(z, x)), Pow(y, x)])
    [Pow(y, x), x, y, z, z]
    >>> Pow.properties.is_associative, Pow.properties.is_commutative
    (False, False)
    >>> flat_and_in_order(Pow, [Pow(z, y), x])
    [Pow(z, y), x]
    """
    properties = head.properties
    while properties.is_associative and any(_has_head(arg, head) for arg in args):
        args = [inner for arg in args for inner in (arg.args if _has_head(arg, head) else [arg])]
    return in_order(args) if properties.is_commutative else args


def _has_head(e: Expr, head: Expr) -> bool:
    return not e.is_atom and e.head == head


def in_order(args: list[Expr]) -> list[Expr]:
    """
    >>> from exprcore_numbers import NumberKind, sin
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> in_order([y, sin(x), x, NumberKind(9), NumberKind(10), x])
    [10, 9, sin(x), x, x, y]
    """
    return sorted(args, key=repr)
