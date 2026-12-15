"""extend_kind makes a kind that takes the literals of another kind and more.

    >>> from enum import Enum
    >>> from fractions import Fraction
    >>> from exprcore.core import base_kind, extend_kind, extended, extended_from, literal_constant, symbol
    >>> import exprcore_numbers as numbers
    >>> class Unbounded(Enum):
    ...     infinity = "infinity"
    >>> WithInfinity = extend_kind("WithInfinity", numbers.NumberKind, Unbounded, print_literal=lambda value: value.value)
    >>> WithInfinity.literals == (int, Fraction, Unbounded), base_kind(WithInfinity), base_kind(numbers.NumberKind)
    (True, NumberKind, None)
    >>> infinity, half = literal_constant(Unbounded.infinity, WithInfinity), literal_constant(Fraction(2, 4), WithInfinity)
    >>> infinity, half
    (infinity, Rational(1, 2))

extended gives the function over the new kind that is based on a function over the old one.

    >>> Add, sin = extended(numbers.Add, WithInfinity), extended(numbers.sin, WithInfinity)
    >>> Add, Add.kind, Add is numbers.Add, Add is extended(numbers.Add, WithInfinity)
    (Add, FunctionKind((Many(WithInfinity),), WithInfinity), False, True)
    >>> extended_from(Add) == (numbers.Add, WithInfinity), extended_from(numbers.Add)
    (True, None)
    >>> sin(infinity), extended(numbers.pi, WithInfinity).kind
    (sin(infinity), WithInfinity)

The operators of the old kind build the functions based on its own.

    >>> x = symbol("x", WithInfinity)
    >>> x + infinity, (x - infinity).head is Add, x < infinity
    (Add(x, infinity), True, Lt(x, infinity))

An expression over the old kind is written over the new one, and what does not mention the old kind stays as it is.

    >>> from exprcore_logic import Not
    >>> y = symbol("y", numbers.NumberKind)
    >>> written = extended(numbers.log(y + literal_constant(Fraction(1, 2), numbers.NumberKind)) < y, WithInfinity)
    >>> written, written.args[1].kind, extended(Not, WithInfinity) is Not
    (Lt(log(Add(y, Rational(1, 2))), y), WithInfinity, True)

Neither kind takes an expression of the other, and the old kind and its functions stay as they are.

    >>> x + y
    Traceback (most recent call last):
        ...
    TypeError: Add expects WithInfinity, got NumberKind: y
    >>> numbers.sin(infinity)
    Traceback (most recent call last):
        ...
    TypeError: sin expects NumberKind, got WithInfinity: infinity
"""

from functools import cmp_to_key

from ._compiled import (
    Expr,
    FunctionKind,
    FunctionMacro,
    Kind,
    Symbol,
    _compare_expressions,
    _operators_of,
    declare_constant,
    declare_function,
    declare_function_macro,
    declare_kind,
    literal_constant,
    set_operator,
    symbol,
)
from ._lambdas import Lambda, is_lambda

__all__ = ["base_kind", "extend_kind", "extended", "extended_from"]

_base_kinds = {}
_extended = {}
_origins = {}


def extend_kind(name, kind, literals, print_literal=None, literal_sort_key=None):
    if not isinstance(kind, Kind):
        raise TypeError(f"extend_kind expects a kind to extend, got {kind!r}")
    added = literals if isinstance(literals, tuple) else (literals,)
    for literal_type in added:
        if literal_type in kind.literals:
            raise ValueError(f"{name}: {literal_type.__name__} is already a literal type of {kind!r}")
    new = declare_kind(
        name,
        literals=kind.literals + added,
        literal_sort_key=_sort_key(kind, literal_sort_key),
        convert={literal_type: lambda value: kind(value).value for literal_type in kind.literals},
        print_literal=_printer(kind, print_literal),
    )
    _base_kinds[new] = kind
    for operator, function in _operators_of(kind):
        set_operator(extended(function, new), operator)
    return new


def base_kind(kind):
    """The kind that kind was made from by extend_kind, or None."""
    return _base_kinds.get(kind)


def extended_from(function):
    """The function and the kind that extended made function from, or None."""
    return _origins.get(function) if isinstance(function, (Expr, FunctionMacro)) else None


def extended(e, kind):
    """The function, function macro or expression e, written over kind in place of the kind that kind extends."""
    base = base_kind(kind) if isinstance(kind, Kind) else None
    if base is None:
        raise TypeError(f"extended expects a kind made by extend_kind, got {kind!r}")
    if not isinstance(e, (Expr, FunctionMacro)):
        raise TypeError(f"extended expects an expression or a function macro, got {e!r}")
    if base_kind(base) is not None:
        e = extended(e, base)
    return _over(e, base, kind)


def _swap(k, base, kind):
    if k is base:
        return kind
    if k.inputs is not None:
        return FunctionKind(tuple(_swap(i, base, kind) for i in k.inputs), _swap(k.output, base, kind))
    if k.family is not None:
        return k.family(*(_swap(p, base, kind) for p in k.params))
    return k


def _made_once(e, kind, make):
    if (e, kind) not in _extended:
        _extended[e, kind] = made = make()
        _origins[made] = (e, kind)
    return _extended[e, kind]


def _over(e, base, kind):
    def over(part):
        return _over(part, base, kind)

    def swap(k):
        return _swap(k, base, kind)

    if isinstance(e, FunctionMacro):
        if all(swap(part.kind) is part.kind for part in (*e.params, e.body)):
            return e
        return _made_once(e, kind, lambda: declare_function_macro(e.name, *map(over, e.params), body=over(e.body)))
    if e.is_symbol:
        return symbol(e.name, swap(e.kind))
    if e.is_literal_constant:
        return literal_constant(e.literal.value, kind) if e.kind is base else e
    if e.is_declared_constant:
        if swap(e.kind) is e.kind:
            return e
        if e.kind.inputs is None:
            return _made_once(e, kind, lambda: declare_constant(e.name, swap(e.kind)))
        parameters = [Symbol(swap(p.kind)) if isinstance(p, Symbol) else swap(p) for p in e.params]
        return _made_once(
            e, kind, lambda: declare_function(e.name, *parameters, returns=swap(e.kind.output), names=e.names),
        )
    if is_lambda(e):
        return Lambda(tuple(map(over, e.args[:-1])), over(e.args[-1]))
    return over(e.head)(*map(over, e.args))


def _sort_key(kind, literal_sort_key):
    in_order_of_kind = cmp_to_key(
        lambda a, b: _compare_expressions(literal_constant(a, kind), literal_constant(b, kind))
    )

    def sort_key(value):
        if type(value) in kind.literals:
            return (0, in_order_of_kind(value))
        return (1, value if literal_sort_key is None else literal_sort_key(value))

    return sort_key


def _printer(kind, print_literal):
    def printed(value):
        if type(value) in kind.literals:
            return repr(literal_constant(value, kind))
        return repr(value) if print_literal is None else print_literal(value)

    return printed
