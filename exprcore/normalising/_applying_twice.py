"""A function declares what applying it twice gives.

    >>> from exprcore.assumptions import declare_function, true
    >>> from exprcore.core import declare_kind
    >>> from exprcore.normalising import declare_properties, normalise
    >>> from exprcore_numbers import Add, NumberKind
    >>> VectorKind = declare_kind("VectorKind")
    >>> v, a, b = VectorKind("v"), NumberKind("a"), NumberKind("b")
    >>> Rotate = declare_function("Rotate", v, NumberKind("angle"), returns=VectorKind, domain=true)
    >>> declare_properties(Rotate, applied_twice={Rotate(Rotate(v, a), b): Rotate(v, Add(a, b))})
    >>> x = NumberKind("x")
    >>> normalise(Rotate(Rotate(v, 1), 2)), normalise(Rotate(Rotate(Rotate(v, x), 2), x))
    (Rotate(v, 3), Rotate(v, Add(2, Mul(2, x))))

Where the inner application has a value and applied_twice_when holds, both sides have a value at the same points and are equal.

    >>> from exprcore_numbers import IsInteger, Ne, Pow, Rational
    >>> Pow.properties.applied_twice, Pow.properties.applied_twice_when
    ({Pow(Pow(base, first), second): Pow(base, Mul(first, second))}, IsInteger(second))
    >>> normalise(Pow(Pow(x, 3), -1)), normalise(Pow(Pow(x, 2), Rational(1, 2)))
    (Pow(x, -3), Pow(Pow(x, 2), Rational(1, 2)))
    >>> normalise(Pow(Pow(x, -1), -1)), normalise(Pow(Pow(x, -1), -1), lambda condition: condition == Ne(x, 0))
    (Pow(Pow(x, -1), -1), Pow(x, 1))
    >>> normalise(Pow(Pow(x, 3), -1), without_properties=["applied_twice"])
    Pow(Pow(x, 3), -1)
"""

from __future__ import annotations

from typing import Callable, Iterator

from exprcore.assumptions import BoolKind, domain_of
from exprcore.core import Expr

from ._traversal import _args_if_headed_by

__all__ = []


def _checked_applied_twice(F: Expr, declared: dict) -> dict:
    """
    >>> from exprcore.assumptions import declare_function, true
    >>> from exprcore_numbers import Add, Lambda, Mul, NumberKind
    >>> x, y, a, b = NumberKind("x"), NumberKind("y"), NumberKind("a"), NumberKind("b")
    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind, domain=true)
    >>> _checked_applied_twice(G, {G(G(x, a), b): G(x, Add(a, b))})
    {G(G(x, a), b): G(x, Add(a, b))}
    >>> _checked_applied_twice(G, Lambda((x, a, b), G(x, Add(a, b))))
    Traceback (most recent call last):
        ...
    TypeError: applied_twice of G must be a dict with one entry, G applied twice and what that gives, got Lambda(x, a, b, G(x, Add(a, b)))
    >>> _checked_applied_twice(G, {G(x, a): G(x, a)})
    Traceback (most recent call last):
        ...
    TypeError: applied_twice of G must be declared for G applied to G once, with a different symbol for every other argument, got G(x, a)
    >>> _checked_applied_twice(G, {G(G(x, a), a): G(x, a)})
    Traceback (most recent call last):
        ...
    TypeError: applied_twice of G must be declared for G applied to G once, with a different symbol for every other argument, got G(G(x, a), a)
    >>> _checked_applied_twice(G, {G(G(x, a), b): G(x, Add(a, y))})
    Traceback (most recent call last):
        ...
    TypeError: applied_twice of G gives G(x, Add(a, y)), but y is not a symbol of G(G(x, a), b)
    >>> _checked_applied_twice(G, {G(G(x, a), b): G(G(x, b), a)})
    Traceback (most recent call last):
        ...
    TypeError: applied_twice of G must give G applied at most once, got G(G(x, b), a)
    """
    if not isinstance(declared, dict) or len(declared) != 1 or not all(
        isinstance(side, Expr) for entry in declared.items() for side in entry
    ):
        raise TypeError(
            f"applied_twice of {F!r} must be a dict with one entry, {F!r} applied twice and what that gives, "
            f"got {declared!r}"
        )
    (twice, once), = declared.items()
    symbols = _symbols_of_twice(F, twice)
    if symbols is None or len(set(symbols)) != len(symbols):
        raise TypeError(
            f"applied_twice of {F!r} must be declared for {F!r} applied to {F!r} once, "
            f"with a different symbol for every other argument, got {twice!r}"
        )
    if once.kind != twice.kind:
        raise TypeError(f"applied_twice of {F!r} gives {once.kind!r}, but {F!r} returns {twice.kind!r}: {once!r}")
    _check_symbols(f"applied_twice of {F!r} gives {once!r}", once, twice, symbols)
    if sum(1 for sub in _subexpressions(once) if not sub.is_atom and sub.head == F) > 1:
        raise TypeError(f"applied_twice of {F!r} must give {F!r} applied at most once, got {once!r}")
    return {twice: once}


def _symbols_of_twice(F: Expr, twice: Expr) -> list[Expr] | None:
    """
    >>> from exprcore_numbers import NumberKind, Pow, log
    >>> x, a, b = NumberKind("x"), NumberKind("a"), NumberKind("b")
    >>> _symbols_of_twice(Pow, Pow(Pow(x, a), b)), _symbols_of_twice(Pow, Pow(a, Pow(b, x)))
    ([x, a, b], [a, b, x])
    >>> [_symbols_of_twice(Pow, e) for e in (Pow(x, a), Pow(Pow(x, a), Pow(x, b)), Pow(Pow(x, 2), b), log(x), x)]
    [None, None, None, None, None]
    """
    if twice.is_atom or twice.head != F:
        return None
    inner = [arg for arg in twice.args if not arg.is_atom and arg.head == F]
    if len(inner) != 1:
        return None
    symbols = [symbol for arg in twice.args for symbol in (arg.args if arg is inner[0] else [arg])]
    return symbols if all(symbol.is_symbol for symbol in symbols) else None


def _subexpressions(e: Expr) -> Iterator[Expr]:
    stack = [e]
    while stack:
        e = stack.pop()
        yield e
        if not e.is_atom:
            stack.extend((e.head, *e.args))


def _check_symbols(what: str, e: Expr, twice: Expr, symbols: list[Expr]) -> None:
    for sub in _subexpressions(e):
        if sub.is_symbol and sub not in symbols:
            raise TypeError(f"{what}, but {sub!r} is not a symbol of {twice!r}")


def _checked_applied_twice_when(F: Expr, declared: dict | None, condition: Expr) -> Expr:
    """
    >>> from exprcore.assumptions import declare_function, true
    >>> from exprcore_numbers import Add, IsInteger, Lambda, NumberKind
    >>> x, y, a, b = NumberKind("x"), NumberKind("y"), NumberKind("a"), NumberKind("b")
    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind, domain=true)
    >>> declared = {G(G(x, a), b): G(x, Add(a, b))}
    >>> _checked_applied_twice_when(G, declared, IsInteger(b))
    IsInteger(b)
    >>> _checked_applied_twice_when(G, None, IsInteger(b))
    Traceback (most recent call last):
        ...
    TypeError: applied_twice_when of G needs applied_twice
    >>> _checked_applied_twice_when(G, declared, Lambda((x, a, b), IsInteger(b)))
    Traceback (most recent call last):
        ...
    TypeError: applied_twice_when of G must be a BoolKind condition, got Lambda(x, a, b, IsInteger(b))
    >>> _checked_applied_twice_when(G, declared, b)
    Traceback (most recent call last):
        ...
    TypeError: applied_twice_when of G must be a BoolKind condition, got b
    >>> _checked_applied_twice_when(G, declared, IsInteger(y))
    Traceback (most recent call last):
        ...
    TypeError: applied_twice_when of G is IsInteger(y), but y is not a symbol of G(G(x, a), b)
    """
    if declared is None:
        raise TypeError(f"applied_twice_when of {F!r} needs applied_twice")
    if not isinstance(condition, Expr) or condition.kind != BoolKind:
        raise TypeError(f"applied_twice_when of {F!r} must be a BoolKind condition, got {condition!r}")
    twice, = declared
    _check_symbols(f"applied_twice_when of {F!r} is {condition!r}", condition, twice, _symbols_of_twice(F, twice))
    return condition


def _applied_once(
    head: Expr, args: list[Expr], known: Callable, normal: Callable, properties_of: Callable,
) -> tuple[list[Expr], Expr | None]:
    """The arguments of head, or what head applied to them gives, where properties_of(head).applied_twice allows.

    >>> from exprcore.assumptions import BoolKind, true
    >>> from exprcore_logic import Not
    >>> from exprcore_numbers import Mul, NumberKind, Pow, Rational
    >>> x, y, p, of_x = NumberKind("x"), NumberKind("y"), BoolKind("p"), lambda function: function.properties
    >>> is_true, applied = lambda condition: condition == true, lambda function, args: function(*args)
    >>> _applied_once(Pow, [Pow(Pow(x, y), 2), NumberKind(3)], lambda condition: True, applied, of_x)
    ([x, Mul(y, 2, 3)], None)
    >>> _applied_once(Pow, [Pow(Pow(x, y), 2), NumberKind(3)], is_true, applied, of_x)
    ([Pow(Pow(x, y), 2), 3], None)
    >>> _applied_once(Pow, [Pow(x, y), Rational(1, 2)], lambda condition: True, applied, of_x)
    ([x, Mul(y, Rational(1, 2))], None)
    >>> _applied_once(Mul, [Mul(x, y), x], lambda condition: True, applied, of_x)
    ([Mul(x, y), x], None)
    >>> _applied_once(Not, [Not(p)], is_true, applied, of_x)
    ([Not(p)], p)
    """
    properties = properties_of(head)
    declared = properties.applied_twice
    if declared is None:
        return args, None
    (twice, once), = declared.items()
    place, = (place for place, arg in enumerate(twice.args) if not arg.is_atom)
    condition = properties.applied_twice_when

    def written(e: Expr) -> Expr:
        if e.is_atom:
            return given.get(e, e)
        return normal(e.head, written_args(e))

    def written_args(e: Expr) -> list[Expr]:
        parts = [written(arg) for arg in e.args]
        if properties_of(e.head).is_associative:
            return [part for arg in parts for part in _args_if_headed_by(e.head, arg)]
        return parts

    while True:
        if len(args) != len(twice.args):
            return args, None
        inner = args[place]
        if inner.is_atom or inner.head != head or len(inner.args) != len(twice.args[place].args):
            return args, None
        given = dict(zip(twice.args[place].args, inner.args))
        given.update((symbol, arg) for symbol, arg in zip(twice.args, args) if symbol.is_symbol)
        if any(symbol.kind != value.kind for symbol, value in given.items()):
            return args, None
        if condition is not None and not known(_replaced(condition, given)):
            return args, None
        if not _is_defined(inner, known):
            return args, None
        if once.is_atom or once.head != head:
            return args, written(once)
        args = written_args(once)


def _is_defined(e: Expr, known: Callable) -> bool:
    condition = domain_of(e)
    return condition is not None and known(condition)


def _replaced(e: Expr, replacements: dict) -> Expr:
    if e.is_symbol:
        return replacements.get(e, e)
    if e.is_atom:
        return e
    return _replaced(e.head, replacements)(*(_replaced(arg, replacements) for arg in e.args))
