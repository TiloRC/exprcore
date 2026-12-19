from fractions import Fraction

import pytest

from exprcore_numbers import (
    Add, BoolKind, E, Eq, Ge, Gt, Le, Literal, Lt, Mul, Ne, NumberKind, Pow, declare_kind, literal_constant, re, sin,
)
from exprcore.assumptions import evaluate_literals
from exprcore_numbers._numbers import MAX_BITS
from exprcore.core import declare_literal, symbol

true, false = BoolKind(True), BoolKind(False)


def rational(numerator, denominator):
    return NumberKind(Fraction(numerator, denominator))


def numbers(*values):
    return [value if isinstance(value, Literal) else NumberKind(value) for value in values]


def test_a_sum_of_integers():
    assert evaluate_literals(Add, numbers(2, 3, -7)) == NumberKind(-2)


def test_a_sum_of_rationals():
    assert evaluate_literals(Add, numbers(rational(1, 2), rational(1, 3))) == rational(5, 6)


def test_a_sum_of_an_integer_and_a_rational():
    assert evaluate_literals(Add, numbers(3, rational(-1, 2))) == rational(5, 2)


def test_a_sum_of_rationals_that_is_an_integer_is_the_integer_literal():
    result = evaluate_literals(Add, numbers(rational(1, 2), rational(1, 2)))
    assert result == NumberKind(1) and type(result.value) is int


def test_a_sum_of_no_arguments_is_zero():
    assert evaluate_literals(Add, []) == NumberKind(0)


def test_a_sum_of_one_argument_is_that_argument():
    assert evaluate_literals(Add, numbers(rational(1, 2))) == rational(1, 2)


def test_a_product_of_integers():
    assert evaluate_literals(Mul, numbers(2, -3, 4)) == NumberKind(-24)


def test_a_product_of_rationals():
    assert evaluate_literals(Mul, numbers(rational(2, 3), rational(3, 4))) == rational(1, 2)


def test_a_product_of_an_integer_and_a_rational():
    assert evaluate_literals(Mul, numbers(3, rational(1, 2))) == rational(3, 2)


def test_a_product_of_rationals_that_is_an_integer_is_the_integer_literal():
    result = evaluate_literals(Mul, numbers(4, rational(1, 2)))
    assert result == NumberKind(2) and type(result.value) is int


def test_a_product_of_no_arguments_is_one():
    assert evaluate_literals(Mul, []) == NumberKind(1)


def test_a_product_with_zero_is_zero():
    assert evaluate_literals(Mul, numbers(0, rational(1, 2))) == NumberKind(0)


def test_an_integer_to_a_positive_integer_power():
    assert evaluate_literals(Pow, numbers(2, 10)) == NumberKind(1024)


def test_an_integer_to_a_negative_integer_power_is_a_rational():
    assert evaluate_literals(Pow, numbers(2, -1)) == rational(1, 2)


def test_a_negative_integer_to_a_negative_integer_power_has_its_sign_on_the_numerator():
    assert repr(evaluate_literals(Pow, numbers(-2, -1))) == "NumberKind(Fraction(-1, 2))"


def test_a_rational_to_a_positive_integer_power():
    assert evaluate_literals(Pow, numbers(rational(-2, 3), 3)) == rational(-8, 27)


def test_a_rational_to_a_negative_integer_power():
    assert evaluate_literals(Pow, numbers(rational(-2, 3), -3)) == rational(-27, 8)


def test_a_rational_to_a_negative_integer_power_that_is_an_integer_is_the_integer_literal():
    result = evaluate_literals(Pow, numbers(rational(1, 2), -2))
    assert result == NumberKind(4) and type(result.value) is int


def test_a_nonzero_number_to_the_power_zero_is_one():
    assert evaluate_literals(Pow, numbers(rational(7, 2), 0)) == NumberKind(1)


def test_zero_to_a_positive_integer_power_is_zero():
    assert evaluate_literals(Pow, numbers(0, 3)) == NumberKind(0)


def test_zero_to_the_power_zero_has_no_value():
    assert evaluate_literals(Pow, numbers(0, 0)) is None


def test_zero_to_a_negative_integer_power_has_no_value():
    assert evaluate_literals(Pow, numbers(0, -1)) is None


def test_zero_to_a_negative_rational_power_has_no_value():
    assert evaluate_literals(Pow, numbers(0, rational(-1, 2))) is None


def test_a_square_root_that_is_not_rational_is_left_alone():
    assert evaluate_literals(Pow, numbers(2, rational(1, 2))) is None


def test_a_square_root_that_is_rational_is_left_alone_too():
    assert evaluate_literals(Pow, numbers(4, rational(1, 2))) is None


def test_a_rational_power_of_a_rational_is_left_alone():
    assert evaluate_literals(Pow, numbers(rational(4, 9), rational(-3, 2))) is None


def test_the_real_part_of_an_integer():
    assert evaluate_literals(re, numbers(-3)) == NumberKind(-3)


def test_the_real_part_of_a_rational():
    assert evaluate_literals(re, numbers(rational(1, 2))) == rational(1, 2)


def test_equal_numbers_are_equal():
    assert evaluate_literals(Eq, numbers(rational(1, 2), rational(1, 2))) == true


def test_different_numbers_are_not_equal():
    assert evaluate_literals(Eq, numbers(rational(1, 2), rational(1, 3))) == false


def test_ne_of_different_numbers():
    assert evaluate_literals(Ne, numbers(1, rational(1, 2))) == true


def test_ne_of_equal_numbers():
    assert evaluate_literals(Ne, numbers(2, 2)) == false


def test_lt_between_rationals_with_different_denominators():
    assert evaluate_literals(Lt, numbers(rational(1, 3), rational(1, 2))) == true


def test_lt_of_equal_numbers():
    assert evaluate_literals(Lt, numbers(2, 2)) == false


def test_gt_between_a_negative_rational_and_zero():
    assert evaluate_literals(Gt, numbers(rational(-1, 2), 0)) == false


def test_le_of_equal_numbers():
    assert evaluate_literals(Le, numbers(rational(1, 2), rational(1, 2))) == true


def test_ge_between_an_integer_and_a_larger_rational():
    assert evaluate_literals(Ge, numbers(1, rational(3, 2))) == false


def test_rationals_that_differ_only_far_from_the_leading_digits_are_compared_exactly():
    assert evaluate_literals(Lt, numbers(rational(10**30, 10**30 + 1), rational(10**30 + 1, 10**30 + 2))) == true


@pytest.mark.parametrize("argument", [symbol("x", NumberKind), E, Mul(2, 3), literal_constant(2, NumberKind), 2])
def test_an_argument_that_is_not_a_literal_is_refused(argument):
    with pytest.raises(TypeError, match=r"^evaluate_literals of Add expects a literal of NumberKind, got "):
        evaluate_literals(Add, [NumberKind(1), argument])


def test_a_literal_of_another_kind_is_refused():
    message = r"^evaluate_literals of Add expects a literal of NumberKind, got BoolKind\(True\)$"
    with pytest.raises(TypeError, match=message):
        evaluate_literals(Add, [NumberKind(1), BoolKind(True)])


def test_a_literal_of_another_kind_is_refused_before_add_could_evaluate_it():
    Float = declare_kind("FloatForEvaluation")
    declare_literal(float, kind=Float)
    with pytest.raises(TypeError, match=r"^Add expects NumberKind, got FloatForEvaluation: 0.5$"):
        Add(literal_constant(0.5, Float), literal_constant(0.5, Float))


def test_a_head_that_is_not_evaluated_gives_none():
    assert evaluate_literals(sin, numbers(0)) is None


def test_a_power_of_three_arguments_is_refused_before_it_could_be_evaluated():
    with pytest.raises(TypeError, match=r"^Pow takes 2 arguments, got 3$"):
        Pow(2, 3, 4)


def test_a_real_part_of_two_arguments_is_refused_before_it_could_be_evaluated():
    with pytest.raises(TypeError, match=r"^re takes 1 arguments, got 2$"):
        re(1, 2)


def test_a_comparison_of_three_arguments_is_refused_before_it_could_be_evaluated():
    with pytest.raises(TypeError, match=r"^Eq takes 2 arguments, got 3$"):
        Eq(1, 1, 1)


def test_the_largest_power_of_two_that_is_computed():
    assert evaluate_literals(Pow, numbers(2, MAX_BITS)) == NumberKind(2**MAX_BITS)


def test_a_power_above_the_size_limit_is_left_alone():
    assert evaluate_literals(Pow, numbers(2, MAX_BITS + 1)) is None


def test_a_power_with_a_denominator_above_the_size_limit_is_left_alone():
    assert evaluate_literals(Pow, numbers(2, -MAX_BITS - 1)) is None


def test_a_power_of_a_rational_above_the_size_limit_is_left_alone():
    assert evaluate_literals(Pow, numbers(rational(3, 2), MAX_BITS)) is None


def test_a_power_with_an_enormous_exponent_is_left_alone_without_being_computed():
    assert evaluate_literals(Pow, numbers(3, 10**100)) is None


def test_one_to_an_enormous_power_is_one():
    assert evaluate_literals(Pow, numbers(1, 10**100)) == NumberKind(1)


def test_minus_one_to_an_enormous_odd_power_is_minus_one():
    assert evaluate_literals(Pow, numbers(-1, -(10**100) - 1)) == NumberKind(-1)


def test_zero_to_an_enormous_power_is_zero():
    assert evaluate_literals(Pow, numbers(0, 10**100)) == NumberKind(0)


def test_the_largest_product_of_two_powers_of_two_that_is_computed():
    half = MAX_BITS // 2
    assert evaluate_literals(Mul, numbers(2**half, 2**half)) == NumberKind(2**MAX_BITS)


def test_a_product_above_the_size_limit_is_left_alone():
    half = MAX_BITS // 2
    assert evaluate_literals(Mul, numbers(2**half, 2 ** (half + 1))) is None


def test_a_product_with_a_denominator_above_the_size_limit_is_left_alone():
    half = MAX_BITS // 2
    assert evaluate_literals(Mul, numbers(rational(1, 2**half), rational(1, 2 ** (half + 1)))) is None


def test_a_product_of_many_copies_of_a_large_literal_is_left_alone():
    assert evaluate_literals(Mul, numbers(2**13_000) * 4096) is None


def test_the_largest_sum_of_two_powers_of_two_that_is_computed():
    assert evaluate_literals(Add, numbers(2 ** (MAX_BITS - 1), 2 ** (MAX_BITS - 1))) == NumberKind(2**MAX_BITS)


def test_a_sum_above_the_size_limit_is_left_alone():
    assert evaluate_literals(Add, numbers(2**MAX_BITS, 1)) is None


def test_a_sum_with_a_denominator_above_the_size_limit_is_left_alone():
    half = MAX_BITS // 2
    assert evaluate_literals(Add, numbers(rational(1, 2**half + 1), rational(1, 2**half + 3))) is None


def test_a_sum_of_more_integers_than_the_size_limit_is_computed():
    assert evaluate_literals(Add, numbers(1) * (MAX_BITS + 1)) == NumberKind(MAX_BITS + 1)


def test_a_result_at_the_size_limit_still_has_a_repr():
    assert len(repr(evaluate_literals(Pow, numbers(2, MAX_BITS)))) == 4215 + len("NumberKind()")


@pytest.mark.xfail(strict=True, reason="no power with a rational exponent is evaluated")
def test_a_square_root_that_is_rational():
    assert evaluate_literals(Pow, numbers(4, rational(1, 2))) == NumberKind(2)


@pytest.mark.xfail(strict=True, reason="the size of a product is estimated from its factors before they cancel")
def test_a_small_product_of_large_factors_that_cancel():
    large = 2**MAX_BITS
    assert evaluate_literals(Mul, numbers(large, large, rational(1, large))) == NumberKind(large)


@pytest.mark.xfail(strict=True, reason="the size of a sum is estimated as if no denominator divided another")
def test_a_small_sum_of_rationals_with_one_large_denominator():
    large = 2**MAX_BITS
    assert evaluate_literals(Add, numbers(rational(1, large), rational(1, large))) == rational(2, large)
