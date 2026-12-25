from exprcore.essentials.booleans import true
from exprcore.essentials.functions import is_lambda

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
    return all(_has_a_value(arg, ask) for arg in e.args) and _holds(condition, ask)
