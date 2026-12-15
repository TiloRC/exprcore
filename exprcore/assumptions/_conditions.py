from exprcore.core import base_kind, extended_from, is_lambda

from ._booleans import true
from ._domains import domain_of


def _holds(condition, ask):
    """Whether condition is true or ask(condition) returns True.

    >>> from exprcore_numbers import Ne, NumberKind, accept_plain_values, symbol
    >>> accept_plain_values(NumberKind)
    >>> x = symbol("x", NumberKind)
    >>> _holds(true, lambda condition: None), _holds(Ne(x, 0), lambda condition: condition == Ne(x, 0))
    (True, True)
    >>> _holds(Ne(x, 0), lambda condition: None), _holds(Ne(x, 0), lambda condition: 1)
    (False, False)
    """
    return condition == true or ask(condition) is True


def _has_a_value(e, ask):
    """Whether e is known to have a value, given the conditions for which ask returns True.

    >>> from exprcore_numbers import Lambda, Ne, NumberKind, accept_plain_values, literal_constant, log, pi, sin, symbols
    >>> from exprcore_numbers.calculus import Integral
    >>> accept_plain_values(NumberKind)
    >>> x, y = symbols("x y", NumberKind)
    >>> cannot_tell = lambda condition: None
    >>> _has_a_value(x, cannot_tell), _has_a_value(literal_constant(2, NumberKind), cannot_tell), _has_a_value(pi, cannot_tell)
    (True, True, True)

    An application has a value when its arguments do and its domain holds.

    >>> _has_a_value(sin(x), cannot_tell), _has_a_value(log(x), cannot_tell), _has_a_value(sin(log(x)), cannot_tell)
    (True, False, False)
    >>> _has_a_value(log(x), lambda condition: condition == Ne(x, 0))
    True

    It is not known to have one when its head is not declared or has no domain.

    >>> _has_a_value(Lambda(y, y)(x), cannot_tell), _has_a_value(Integral(sin, 0, x), cannot_tell)
    (False, False)

    A function that extended made has a value only at the values of the kind that the first function it comes from is over.

    >>> from enum import Enum
    >>> from exprcore.core import extend_kind, extended
    >>> WithInfinity = extend_kind("WithInfinity", NumberKind, Enum("Unbounded", "infinity"), print_literal=lambda value: value.name)
    >>> Sin, Log = extended(sin, WithInfinity), extended(log, WithInfinity)
    >>> one, infinity = literal_constant(1, WithInfinity), literal_constant(WithInfinity.literals[-1].infinity, WithInfinity)
    >>> _has_a_value(Sin(one), cannot_tell), _has_a_value(Sin(infinity), cannot_tell), _has_a_value(Sin(Sin(one)), cannot_tell)
    (True, False, True)
    >>> [_has_a_value(Log(value), ask) for value in (one, infinity) for ask in (cannot_tell, lambda condition: True)]
    [False, True, False, False]

    It is not known to have one at a symbol.

    >>> _has_a_value(Sin(symbols("z", WithInfinity)[0]), cannot_tell)
    False

    A lambda has a value when its body does.

    >>> _has_a_value(Lambda(y, sin(y)), cannot_tell), _has_a_value(Lambda(y, log(y)), cannot_tell)
    (True, False)
    """
    if e.is_atom:
        return True
    if is_lambda(e):
        return _has_a_value(e.args[-1], ask)
    if not e.head.is_declared_constant:
        return False
    condition = domain_of(e)
    if condition is None:
        return False
    if not all(_is_a_value_the_original_takes(arg, e.head) for arg in e.args):
        return False
    return all(_has_a_value(arg, ask) for arg in e.args) and _holds(condition, ask)


def _first_kind(function):
    """The kind that kind extends, for the first function and kind that extended made function from, or None.

    >>> from enum import Enum
    >>> from exprcore.core import extend_kind, extended
    >>> from exprcore_numbers import NumberKind, sin
    >>> More = extend_kind("More", NumberKind, Enum("Other", "other"))
    >>> Most = extend_kind("Most", More, Enum("Another", "another"))
    >>> _first_kind(sin), _first_kind(extended(sin, More)), _first_kind(extended(sin, Most))
    (None, NumberKind, NumberKind)
    """
    kind = None
    while extended_from(function) is not None:
        function, kind = extended_from(function)
    return base_kind(kind) if kind is not None else None


def _is_a_value_the_original_takes(arg, function):
    origin = extended_from(function)
    if origin is None or arg.kind is not origin[1]:
        return True
    taken = _first_kind(function)
    if arg.is_literal_constant:
        return type(arg.literal.value) in taken.literals
    given = None if arg.is_symbol else _first_kind(arg if arg.is_atom else arg.head)
    while taken is not None and taken is not given:
        taken = base_kind(taken)
    return given is not None and taken is not None
