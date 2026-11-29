import pytest

from nary import (
    Add, BoolKind, Lt, Many, Mul, NumberKind, Rational, cos, declare_function, log, on_literals,
    pi, sin,
)
from nary.logic import And, Not, Or, false, true
from nary.normalising import normalise
from nary.properties import declare_properties

x = NumberKind("x")
p = BoolKind("p")


def test_literals_are_combined_beside_a_constant_and_a_symbol():
    assert normalise(Add(2, x, pi, 3)) == Add(5, pi, x)


def test_a_product_of_literals_and_a_constant_has_one_literal():
    assert normalise(Mul(2, 3, pi)) == Mul(6, pi)


def test_a_sum_of_a_constant_and_zero_is_the_constant():
    assert normalise(Add(pi, 0)) == pi


def test_literals_that_add_up_to_zero_beside_a_constant_leave_the_constant():
    assert normalise(Add(2, pi, -2)) == pi


def test_literals_that_multiply_to_one_beside_a_constant_leave_the_constant():
    assert normalise(Mul(2, pi, Rational(1, 2))) == pi


def test_a_product_of_zero_and_a_constant_is_zero():
    assert normalise(Mul(0, pi)) == NumberKind(0)


def test_a_ground_argument_without_a_value_is_kept_beside_literals_that_multiply_to_zero():
    assert normalise(Mul(2, 0, log(0))) == Mul(0, log(0))


def test_a_nested_ground_sum_and_the_flat_one_agree():
    assert normalise(Add(Add(2, pi), 3)) == normalise(Add(2, pi, 3)) == Add(5, pi)


def test_a_nested_product_with_a_symbol_and_the_flat_one_agree():
    assert normalise(Mul(Mul(2, pi), x, 3)) == normalise(Mul(2, pi, x, 3)) == Mul(6, pi, x)


def test_a_ground_sum_nested_beside_a_symbol_and_the_flat_one_agree():
    assert normalise(Add(x, Add(3, Add(pi, 2)))) == normalise(Add(x, 3, pi, 2)) == Add(5, pi, x)


def test_evaluate_ground_may_give_an_expression_that_is_not_an_atom():
    Twice = declare_function(
        "GroundTwice", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: Mul(2, e),
    )
    assert normalise(Twice(pi)) == Mul(2, pi)


def test_evaluate_ground_is_not_called_when_an_argument_has_a_symbol():
    Twice = declare_function(
        "GroundTwiceOfSymbol", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: Mul(2, e),
    )
    assert normalise(Twice(x)) == Twice(x)


def test_neighbouring_ground_arguments_of_a_head_that_is_not_commutative_are_evaluated():
    Last = declare_function(
        "GroundLast", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=lambda *args: args[-1],
    )
    declare_properties(Last, is_associative=True)
    assert normalise(Last(2, pi, x, 3, 4)) == Last(pi, x, 4)


def test_a_constant_among_the_arguments_stops_a_function_made_by_on_literals():
    Largest = declare_function(
        "GroundLargest", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=on_literals(max),
    )
    declare_properties(Largest, is_associative=True, is_commutative=True)
    assert normalise(Largest(2, pi, 3)) == Largest(2, 3, pi)


def test_a_ground_argument_that_may_have_no_value_stops_a_function_made_by_on_literals():
    Largest = declare_function(
        "GroundLargestBesideLog", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=on_literals(max),
    )
    declare_properties(Largest, is_associative=True, is_commutative=True)
    assert normalise(Largest(2, log(0), 3)) == Largest(2, 3, log(0))


def test_a_symbol_among_the_arguments_does_not_stop_a_function_made_by_on_literals():
    Largest = declare_function(
        "GroundLargestBesideSymbol", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=on_literals(max),
    )
    declare_properties(Largest, is_associative=True, is_commutative=True)
    assert normalise(Largest(2, x, 3)) == Largest(3, x)


def test_a_constant_between_literals_stops_a_function_made_by_on_literals_that_is_not_commutative():
    Latest = declare_function(
        "GroundLatest", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=on_literals(lambda *values: values[-1]),
    )
    declare_properties(Latest, is_associative=True)
    assert normalise(Latest(2, pi, 3)) == Latest(2, pi, 3)


def test_a_constant_after_neighbouring_literals_stops_a_function_made_by_on_literals():
    Latest = declare_function(
        "GroundLatestOfNeighbours", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=on_literals(lambda *values: values[-1]),
    )
    declare_properties(Latest, is_associative=True)
    assert normalise(Latest(1, 2, pi, 3)) == Latest(1, 2, pi, 3)


def test_a_symbol_after_neighbouring_literals_does_not_stop_a_function_made_by_on_literals():
    Latest = declare_function(
        "GroundLatestBesideSymbol", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=on_literals(lambda *values: values[-1]),
    )
    declare_properties(Latest, is_associative=True)
    assert normalise(Latest(1, 2, x, 3)) == Latest(2, x, 3)


def test_a_function_made_by_on_literals_that_is_not_associative_needs_every_argument_a_literal():
    Larger = declare_function(
        "GroundLarger", NumberKind, NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=on_literals(max),
    )
    assert Larger.evaluate_ground(NumberKind(2), pi) is None


def test_not_true_is_false():
    assert normalise(Not(true)) == false


def test_not_false_is_true():
    assert normalise(Not(false)) == true


def test_not_of_a_comparison_of_literals_is_evaluated():
    assert normalise(Not(Lt(1, 2))) == false


def test_not_of_a_symbol_is_left_alone():
    assert normalise(Not(p)) == Not(p)


def test_evaluate_ground_of_not_gives_none_for_a_ground_expression_that_is_not_true_or_false():
    assert Not.evaluate_ground(Lt(pi, 4)) is None


def test_and_of_true_and_false_is_false():
    assert normalise(And(true, false)) == false


def test_and_of_true_and_true_is_true():
    assert normalise(And(true, true)) == true


def test_or_of_false_and_true_is_true():
    assert normalise(Or(false, true)) == true


def test_or_of_false_and_false_is_false():
    assert normalise(Or(false, false)) == false


def test_and_has_no_evaluate_ground_because_its_properties_already_evaluate_it():
    assert And.evaluate_ground is None


def test_sin_of_pi_is_zero():
    assert normalise(sin(pi)) == NumberKind(0)


def test_sin_of_two_pi_is_zero():
    assert normalise(sin(2 * pi)) == NumberKind(0)


def test_sin_of_a_product_of_integers_and_pi_is_zero():
    assert normalise(sin(Mul(2, 3, pi))) == NumberKind(0)


def test_sin_of_pi_times_an_integer_written_last_is_zero():
    assert normalise(sin(pi * 2)) == NumberKind(0)


def test_sin_of_minus_pi_is_zero():
    assert normalise(sin(-pi)) == NumberKind(0)


def test_sin_of_zero_is_zero():
    assert normalise(sin(0)) == NumberKind(0)


def test_cos_of_pi_is_minus_one():
    assert normalise(cos(pi)) == NumberKind(-1)


def test_cos_of_two_pi_is_one():
    assert normalise(cos(2 * pi)) == NumberKind(1)


def test_cos_of_minus_three_pi_is_minus_one():
    assert normalise(cos(-3 * pi)) == NumberKind(-1)


def test_cos_of_zero_is_one():
    assert normalise(cos(0)) == NumberKind(1)


def test_sin_of_a_symbol_times_pi_is_left_alone():
    assert normalise(sin(x * pi)) == sin(Mul(pi, x))


def test_sin_of_an_integer_is_left_alone():
    assert normalise(sin(2)) == sin(2)


def test_sin_of_pi_inside_a_sum_is_removed():
    assert normalise(Add(sin(pi), x)) == x


@pytest.mark.xfail(strict=True, reason="sin and cos are evaluated at integer multiples of pi only")
def test_sin_of_half_pi_is_one():
    assert normalise(sin(Rational(1, 2) * pi)) == NumberKind(1)


def test_an_evaluate_ground_that_never_stops_changing_its_arguments_raises():
    Swap = declare_function(
        "GroundSwap", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=lambda first, second: Swap(second, first),
    )
    declare_properties(Swap, is_associative=True)
    with pytest.raises(RuntimeError, match="never stop changing"):
        normalise(Swap(pi, 2))
