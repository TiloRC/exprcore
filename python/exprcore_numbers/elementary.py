from exprcore.domains import declare_function
from exprcore.logic import true

from .arithmetic import Mul
from .constants import pi
from .kinds import NumberKind
from .relational import Ne

__all__ = ["cos", "exp", "log", "sin", "tan"]

x = NumberKind("x")


def _integer_multiple_of_pi(e):
    """The integer n where e is n*pi as normalise writes it, or None.

    >>> from exprcore_numbers import Mul, NumberKind, Rational, pi
    >>> x = NumberKind("x")
    >>> [_integer_multiple_of_pi(e) for e in (NumberKind(0), pi, Mul(-2, pi))]
    [0, 1, -2]
    >>> [_integer_multiple_of_pi(e) for e in (NumberKind(2), Mul(Rational(1, 2), pi), Mul(x, pi))]
    [None, None, None]
    """
    if e == pi:
        return 1
    if e == NumberKind(0):
        return 0
    if e.is_atom or e.head != Mul or len(e.args) != 2:
        return None
    n, constant = e.args
    return n.value if constant == pi and n.is_literal and type(n.value) is int else None


def _sin_of_an_integer_multiple_of_pi(e):
    return None if _integer_multiple_of_pi(e) is None else NumberKind(0)


def _cos_of_an_integer_multiple_of_pi(e):
    n = _integer_multiple_of_pi(e)
    return None if n is None else NumberKind(1 if n % 2 == 0 else -1)


sin = declare_function(
    "sin", x, returns=NumberKind, domain=true, evaluate_ground=_sin_of_an_integer_multiple_of_pi,
)
cos = declare_function(
    "cos", x, returns=NumberKind, domain=true, evaluate_ground=_cos_of_an_integer_multiple_of_pi,
)
tan = declare_function("tan", x, returns=NumberKind, domain=Ne(cos(x), 0))
exp = declare_function("exp", x, returns=NumberKind, domain=true)
log = declare_function("log", x, returns=NumberKind, domain=Ne(x, 0))
