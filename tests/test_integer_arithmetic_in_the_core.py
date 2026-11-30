import pytest

from exprcore.normalising import _normalise_in_python, normalise
from exprcore_numbers import Add, Mul, Rational, sin
from exprcore_numbers._numbers import MAX_BITS

big = 2**62
cases = [
    Add(),
    Mul(),
    Add(1, 2, 3),
    Mul(-4, 5, -6),
    Add(2**63 - 1, 2**63 - 1, -(2**63)),
    Mul(2**63 - 1, 2**63 - 1, 2**63 - 1),
    Mul(-(2**63), -(2**63)),
    Add(2**63, 1),
    Mul(0, *[big] * 300),
    Mul(*[big] * 3, 0),
    Mul(*[2] * MAX_BITS),
    Mul(*[2] * (MAX_BITS + 1)),
    Add(*[big] * 1000),
    Add(Rational(1, 2), 1),
    Mul(Rational(4, 2), 3),
    Mul(sin(1), 2),
    Add(Mul(3, 4), Mul(-12, 1)),
]


def kinds_of_values(e):
    if e.is_literal:
        return type(e.value)
    return None if e.is_atom else [kinds_of_values(arg) for arg in e.args]


@pytest.mark.parametrize("e", cases, ids=range(len(cases)))
def test_integer_arithmetic_gives_what_python_gives(e):
    rust, python = normalise(e), _normalise_in_python(e)
    assert (repr(rust), kinds_of_values(rust)) == (repr(python), kinds_of_values(python))
