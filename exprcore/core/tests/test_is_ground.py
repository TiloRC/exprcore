import pytest
from exprcore.essentials.booleans import false, true
from exprcore_logic import And
from exprcore_numbers import Add, Lambda, NumberKind, Rational, pi, sin, symbol
from exprcore_numbers.calculus import Integral

x = symbol("x", NumberKind)


def test_a_product_of_a_literal_and_a_constant_is_ground():
    assert (2 * pi).is_ground is True


def test_a_function_of_a_ground_expression_is_ground():
    assert sin(2 * pi).is_ground is True


def test_a_function_of_truth_values_is_ground():
    assert And(true, false).is_ground is True


def test_a_literal_is_ground():
    assert Rational(1, 2).is_ground is True


def test_a_constant_is_ground():
    assert pi.is_ground is True


def test_a_function_name_is_ground():
    assert Add.is_ground is True


def test_a_symbol_is_not_ground():
    assert x.is_ground is False


def test_an_expression_with_a_symbol_is_not_ground():
    assert (x + 1).is_ground is False


def test_a_lambda_is_not_ground():
    assert Lambda(x, x * x).is_ground is False


def test_a_symbol_bound_by_a_lambda_still_makes_an_expression_not_ground():
    assert Integral(Lambda(x, x * x), 0, 1).is_ground is False


def test_is_ground_is_about_how_the_expression_is_written_not_its_value():
    assert (x - x).is_ground is False


def test_is_ground_cannot_be_set():
    with pytest.raises(AttributeError):
        x.is_ground = True
