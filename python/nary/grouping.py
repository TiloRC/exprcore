from __future__ import annotations

from itertools import groupby
from typing import Callable

from ._core import Expr

__all__ = ["with_groups_replaced"]


def with_groups_replaced(
    head: Expr, args: list[Expr], is_in_a_group: Callable, replacement: Callable,
) -> list[Expr]:
    """Replace each group of two or more arguments by one expression.

    Args:
        head: A function with head.properties.is_associative.
        args: Its arguments.
        is_in_a_group: Called as is_in_a_group(arg). The arguments it is true for form one
            group where head.properties.is_commutative, and one for each run of neighbours
            otherwise.
        replacement: Called as replacement(group). It returns an expression, or None to
            keep the group. Where the expression has head as its own head, its arguments
            take the place of the group.

    Returns:
        The arguments with each group replaced, or args itself if none was.

    >>> from nary import Add, Many, NumberKind, declare_function
    >>> from nary.logic import true
    >>> from nary.properties import declare_properties
    >>> one, two, four, x = NumberKind(1), NumberKind(2), NumberKind(4), NumberKind("x")
    >>> is_literal, first = lambda arg: arg.is_literal, lambda group: group[0]
    >>> with_groups_replaced(Add, [one, two, x, four], is_literal, first)
    [1, x]
    >>> Row = declare_function("Row", Many(NumberKind), returns=NumberKind, domain=true)
    >>> declare_properties(Row, is_associative=True)
    >>> with_groups_replaced(Row, [one, two, x, four], is_literal, first)
    [1, x, 4]
    >>> with_groups_replaced(Row, [one, two, x], is_literal, lambda group: Row(*group, four))
    [1, 2, 4, x]
    """
    together = args
    if head.properties.is_commutative:
        together = sorted(args, key=lambda arg: not is_in_a_group(arg))
    new_args = []
    for in_a_group, neighbours in groupby(together, key=is_in_a_group):
        neighbours = list(neighbours)
        replaced = replacement(neighbours) if in_a_group and len(neighbours) > 1 else None
        if replaced is None:
            new_args += neighbours
        elif replaced.is_atom or replaced.head != head:
            new_args.append(replaced)
        else:
            new_args += replaced.args
    return args if new_args == together else new_args
