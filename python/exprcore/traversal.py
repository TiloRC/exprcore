from __future__ import annotations

from collections.abc import Callable, Iterator

from ._core import Expr
from .functions import is_lambda

__all__ = ["arguments_in_order", "arranged", "bottom_up", "bottom_up_every_node"]


def _never(head: Expr) -> bool:
    return False


def bottom_up(
    at_node: Callable[[Expr, list[Expr]], Expr],
    flat: Callable[[Expr], bool] = _never,
) -> Callable[[Expr], Expr]:
    """Return a function walk(e).

    Args:
        at_node: Called as at_node(head, args) for e and for everything inside it that
            has a head, innermost first, skipping lambdas whole. head and args are what
            walk returned for e.head and each of e.args.
        flat: Called as flat(e.head). If true, arguments of e with that same head are
            replaced by their own arguments first, and so on.

    Returns:
        walk, where walk(e) is what at_node returned for e, or e itself if at_node
        was not called for e.

    >>> from exprcore_numbers import Add, Mul, NumberKind, sin
    >>> x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
    >>> def show(head, args):
    ...     print(head, args)
    ...     return head(*args)
    >>> bottom_up(show)(sin(x + y) + z)
    Add [x, y]
    sin [Add(x, y)]
    Add [sin(Add(x, y)), z]
    Add(sin(Add(x, y)), z)
    >>> bottom_up(show)(sin(x) * sin(x))
    sin [x]
    Mul [sin(x), sin(x)]
    Mul(sin(x), sin(x))
    >>> bottom_up(show, flat=lambda head: head == Add)((x + y) + (y + z))
    Add [x, y, y, z]
    Add(x, y, y, z)

    An Add that appears only once at_node has handled the Mul around it is not merged.

    >>> def unwrap(head, args):
    ...     return args[1] if head == Mul and args[0] == NumberKind(1) else head(*args)
    >>> bottom_up(unwrap, flat=lambda head: head == Add)(x + Mul(1, y + z))
    Add(x, Add(y, z))
    """
    done: dict[Expr, Expr] = {}

    def walk(root: Expr) -> Expr:
        results: list[Expr] = []
        stack: list[tuple[Expr | None, Iterator[Expr], list[Expr], Expr | None]] = [
            (None, iter([root]), results, None)
        ]
        while stack:
            node, pending, done_args, run_head = stack[-1]
            for e in pending:
                if run_head is not None and not e.is_atom and e.head == run_head:
                    stack.append((None, iter(e.args), done_args, run_head))
                    break
                if e.is_atom or is_lambda(e):
                    done_args.append(e)
                elif e in done:
                    done_args.append(done[e])
                else:
                    new_run_head = e.head if flat(e.head) else None
                    stack.append((e, iter((e.head, *e.args)), [], new_run_head))
                    break
            else:
                stack.pop()
                if node is not None:
                    head, *args = done_args
                    value = done[node] = at_node(head, args)
                    stack[-1][2].append(value)
        return results[0]

    return walk


def _args_with_those_headed_by_spliced_in(head: Expr, args: tuple[Expr, ...]) -> Iterator[Expr]:
    """
    >>> from exprcore_numbers import Add, Mul, NumberKind
    >>> x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
    >>> list(_args_with_those_headed_by_spliced_in(Add, (Add(y, Add(z, x)), Mul(x, y), Add(), x)))
    [y, z, x, Mul(x, y), x]
    """
    for arg in args:
        if not arg.is_atom and arg.head == head:
            yield from _args_with_those_headed_by_spliced_in(head, arg.args)
        else:
            yield arg


def arguments_in_order(head: Expr, args: list[Expr]) -> list[Expr]:
    """
    >>> from exprcore_numbers import Add, NumberKind, Pow, sin
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> Add.properties.is_commutative, Pow.properties.is_commutative
    (True, False)
    >>> arguments_in_order(Add, [y, sin(x), x, NumberKind(9), NumberKind(10), x])
    [10, 9, sin(x), x, x, y]
    >>> arguments_in_order(Pow, [y, x])
    [y, x]
    """
    return sorted(args, key=repr) if head.properties.is_commutative else args


def arranged(e: Expr) -> Expr:
    """Flatten and order the arguments of e, as far as e.head.properties allows.

    >>> from exprcore_numbers import Add, Many, NumberKind, Pow, declare_function
    >>> from exprcore.logic import true
    >>> from exprcore.properties import declare_properties
    >>> x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
    >>> arranged(Add(z, Add(y, Add(z, x)), Pow(y, x)))
    Add(Pow(y, x), x, y, z, z)
    >>> Chain = declare_function("Chain", Many(NumberKind), returns=NumberKind, domain=true)
    >>> declare_properties(Chain, is_associative=True)
    >>> arranged(Chain(z, Chain(y, x), Add(y, x))), arranged(Pow(Pow(z, y), x))
    (Chain(z, y, x, Add(y, x)), Pow(Pow(z, y), x))
    """
    head, args = e.head, e.args
    if head.properties.is_associative:
        args = _args_with_those_headed_by_spliced_in(head, args)
    return head(*arguments_in_order(head, list(args)))


def _arranged_before_each_round(at_node: Callable[[Expr], Expr], e: Expr) -> Expr:
    """
    >>> from exprcore_numbers import Add, NumberKind, sin
    >>> x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
    >>> def without_z(node):
    ...     print(node)
    ...     return node.head(*(Add(y, x) if arg == z else arg for arg in node.args))
    >>> _arranged_before_each_round(without_z, Add(z, sin(z)))
    Add(sin(z), z)
    Add(sin(z), x, y)
    Add(sin(z), x, y)

    An atom, or another head applied to arguments, is returned as at_node gave it.

    >>> _arranged_before_each_round(lambda node: node.args[0], sin(sin(Add(y, x))))
    Add(y, x)
    >>> _arranged_before_each_round(lambda node: sin(z) if node == sin(x) else sin(x), sin(x))
    Traceback (most recent call last):
        ...
    RuntimeError: the rounds for sin never stop changing [x]
    """
    seen_before = set()
    while True:
        e = arranged(e)
        if e in seen_before:
            raise RuntimeError(f"the rounds for {e.head!r} never stop changing {list(e.args)!r}")
        seen_before.add(e)
        after_a_round = at_node(e)
        if after_a_round.is_atom or after_a_round.head != e.head or after_a_round == e:
            return after_a_round
        e = after_a_round


def bottom_up_every_node(at_node: Callable[[Expr], Expr]) -> Callable[[Expr], Expr]:
    """Return a function walk(e) that calls at_node on each node until at_node returns it as it is.

    Args:
        at_node: Called as at_node(node) for e and for everything inside it that has a
            head, innermost first, skipping lambdas whole. node is arranged(node), first
            of what walk returned for e.head applied to what it returned for each of
            e.args, and then of what at_node returned the time before.

    Returns:
        walk, where walk(e) is the first thing at_node returned for e that is the node
        it was given, an atom, or another head applied to arguments, or e itself if
        at_node was not called for e.

    >>> from exprcore_numbers import Add, Mul, NumberKind, sin
    >>> x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
    >>> def show(node):
    ...     print(node)
    ...     return node
    >>> bottom_up_every_node(show)((z + x) + y)
    Add(x, z)
    Add(x, y, z)
    Add(x, y, z)
    >>> bottom_up_every_node(show)(sin(x) * sin(x))
    sin(x)
    sin(x)
    Mul(sin(x), sin(x))
    Mul(sin(x), sin(x))

    What at_node returns with the same head is arranged and handed to at_node again.

    >>> def without_one(node):
    ...     print(node)
    ...     return node.head(*(arg for arg in node.args if arg != NumberKind(1)))
    >>> bottom_up_every_node(without_one)(x + Mul(z, 1, y + z))
    Add(y, z)
    Mul(1, Add(y, z), z)
    Mul(Add(y, z), z)
    Add(Mul(Add(y, z), z), x)
    Add(Mul(Add(y, z), z), x)
    """
    def walk(e: Expr) -> Expr:
        if e.is_atom or is_lambda(e):
            return e
        return _arranged_before_each_round(at_node, walk(e.head)(*map(walk, e.args)))

    return walk
