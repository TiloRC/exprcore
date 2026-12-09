import pytest

import exprcore_numbers as nr
from exprcore.core import literal_constant

x, y, z = nr.symbols("x y z", nr.NumberKind)
p, q = nr.symbols("p q", nr.BoolKind)


def test_new_operators_build_their_functions():
    assert x ** y == nr.Pow(x, y)
    assert (x > y) == nr.Gt(x, y)
    assert (x <= y) == nr.Le(x, y)
    assert (x >= y) == nr.Ge(x, y)
    assert (x > y).kind is nr.BoolKind


def test_a_kind_without_the_operators_does_not_support_them():
    with pytest.raises(TypeError):
        p ** q
    with pytest.raises(TypeError, match="'>=' not supported between instances"):
        p >= q


def test_pow_with_a_modulus_is_a_type_error():
    with pytest.raises(TypeError, match="modulus"):
        pow(x, y, z)


def test_subtraction_division_and_negation_are_built_from_add_mul_and_pow():
    assert repr(x - y) == "Add(x, Mul(-1, y))"
    assert x - y == nr.Add(x, nr.Mul(nr.NegativeOne, y))
    assert repr(x / y) == "Mul(x, Pow(y, -1))"
    assert repr(-x) == "Mul(-1, x)"
    assert (x - y).kind is (x / y).kind is (-x).kind is nr.NumberKind


def test_negative_one_is_a_literal_constant():
    assert nr.NegativeOne == literal_constant(-1, nr.NumberKind) and nr.NegativeOne.is_literal_constant
    assert repr(nr.NegativeOne) == "-1" and nr.NegativeOne.kind is nr.NumberKind


def test_a_kind_without_minus_or_divide_does_not_support_them():
    with pytest.raises(TypeError, match="unsupported operand"):
        p - q
    with pytest.raises(TypeError, match="unsupported operand"):
        p / q
    with pytest.raises(TypeError, match="bad operand type for unary -"):
        -p


def test_a_python_function_is_not_accepted_as_an_operator():
    message = r"^set_operator expects an expression of a function kind or a function macro, got <built-in function divmod>$"
    with pytest.raises(TypeError, match=message):
        nr.set_operator(divmod, "-")
