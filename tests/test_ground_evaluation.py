import pytest

from itertools import permutations

from exprcore_numbers import (
    Add, BoolKind, E, FunctionKind, Lt, Many, Mul, NumberKind, Rational, cos, declare_function, exp,
    log, pi, sin,
)
from exprcore.ground_evaluation import ground_evaluated
from exprcore.logic import And, Not, Or, false, true
from exprcore.normalising import normalise
from exprcore.properties import declare_properties, declare_property
from exprcore.property_steps import step

x = NumberKind("x")
p = BoolKind("p")


def larger_literal(first, second):
    if first.is_literal and second.is_literal:
        return max(first.value, second.value)
    return None


def later_literal(first, second):
    return second if first.is_literal and second.is_literal else None


Largest = declare_function(
    "GroundLargest", Many(NumberKind), returns=NumberKind, domain=true,
    evaluate_ground=larger_literal,
)
declare_properties(Largest, is_associative=True, is_commutative=True)
Latest = declare_function(
    "GroundLatest", Many(NumberKind), returns=NumberKind, domain=true,
    evaluate_ground=later_literal,
)
declare_properties(Latest, is_associative=True)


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


def test_a_sum_combines_its_numbers_in_every_order_of_arrival():
    for args in permutations([NumberKind(2), pi, NumberKind(3)]):
        assert normalise(Add(*args)) == Add(5, pi)


def test_a_product_combines_its_numbers_in_every_order_of_arrival():
    for args in permutations([NumberKind(2), pi, NumberKind(3)]):
        assert normalise(Mul(*args)) == Mul(6, pi)


def test_evaluate_ground_is_the_function_that_was_declared():
    assert Largest.evaluate_ground is larger_literal


def test_a_python_value_from_evaluate_ground_becomes_a_literal_of_the_kind_the_function_returns():
    assert larger_literal(NumberKind(2), NumberKind(3)) == 3
    assert normalise(Largest(2, 3)) == NumberKind(3)


def test_a_commutative_head_combines_ground_arguments_on_the_two_sides_of_a_constant():
    for args in permutations([NumberKind(2), pi, NumberKind(3)]):
        assert normalise(Largest(*args)) == Largest(3, pi)


def test_a_commutative_head_combines_ground_arguments_beside_one_that_may_have_no_value():
    assert normalise(Largest(2, log(0), 3)) == Largest(3, log(0))


def test_a_commutative_head_combines_ground_arguments_on_the_two_sides_of_a_symbol():
    assert normalise(Largest(2, x, 3)) == Largest(3, x)


def test_a_commutative_head_combines_many_ground_arguments_into_one():
    assert normalise(Largest(4, 1, x, 5, pi, 2)) == Largest(5, pi, x)


def test_a_head_that_is_not_commutative_does_not_combine_across_a_constant():
    assert normalise(Latest(2, pi, 3)) == Latest(2, pi, 3)


def test_a_head_that_is_not_commutative_does_not_combine_across_a_symbol():
    assert normalise(Latest(2, x, 3)) == Latest(2, x, 3)


def test_a_head_that_is_not_commutative_combines_neighbours_before_a_constant():
    assert normalise(Latest(1, 2, pi, 3)) == Latest(2, pi, 3)


def test_a_head_that_is_not_commutative_combines_neighbours_before_a_symbol():
    assert normalise(Latest(1, 2, x, 3)) == Latest(2, x, 3)


def test_a_head_that_is_not_commutative_combines_each_run_of_neighbours_from_left_to_right():
    assert normalise(Latest(1, 2, 3, pi, 4, 5, x, 6, 7)) == Latest(3, pi, 5, x, 7)


def test_a_pair_that_gives_none_is_kept_and_the_next_argument_is_tried_with_the_right_one():
    assert normalise(Latest(1, pi, 2, 3)) == Latest(1, pi, 3)


def test_evaluate_ground_of_a_head_that_is_not_associative_gets_every_argument_at_once():
    Middle = declare_function(
        "GroundMiddle", NumberKind, NumberKind, NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda low, value, high: value,
    )
    assert normalise(Middle(1, pi, 3)) == pi
    assert normalise(Middle(1, x, 3)) == Middle(1, x, 3)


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


def test_a_result_that_has_the_head_of_the_node_leaves_the_two_arguments_as_they_are():
    Swap = declare_function(
        "GroundSwap", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=lambda first, second: Swap(second, first),
    )
    declare_properties(Swap, is_associative=True)
    assert normalise(Swap(pi, 2)) == Swap(pi, 2)


def test_a_head_that_is_not_commutative_combines_only_neighbours_from_left_to_right():
    Row = declare_function(
        "GroundRow", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=larger_literal,
    )
    declare_properties(Row, is_associative=True)
    one, two, four = NumberKind(1), NumberKind(2), NumberKind(4)
    assert ground_evaluated(Row(one, pi, two, four, one, x, one, two)) == Row(one, pi, four, x, two)


def test_there_is_nothing_to_evaluate_when_nothing_is_combined():
    assert ground_evaluated(Add(x, pi, NumberKind(4))) is None


def test_a_commutative_head_asks_once_about_a_pair_that_was_declined():
    asked = []
    Asked = declare_function(
        "GroundAsked", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=lambda first, second: asked.append((first, second)),
    )
    declare_properties(Asked, is_associative=True, is_commutative=True)
    two = NumberKind(2)
    assert ground_evaluated(Asked(pi, pi, pi, two, pi)) is None
    assert asked == [(two, pi), (pi, pi)]


def test_a_head_that_is_not_commutative_asks_once_about_a_pair_that_was_declined():
    asked = []
    Asked = declare_function(
        "GroundAskedInOrder", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=lambda first, second: asked.append((first, second)),
    )
    declare_properties(Asked, is_associative=True)
    two = NumberKind(2)
    assert ground_evaluated(Asked(pi, pi, pi, two, pi, two)) is None
    assert asked == [(pi, pi), (pi, two), (two, pi)]


def test_many_copies_of_a_literal_that_do_not_combine_cost_a_handful_of_calls():
    asked = []

    def counted_product(first, second):
        asked.append((first, second))
        return Mul.evaluate_ground(first, second)

    Product = declare_function(
        "GroundCountedProduct", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=counted_product,
    )
    declare_properties(Product, is_associative=True, is_commutative=True)
    large = NumberKind(2**13_000)
    assert normalise(Product(*[large] * 256)) == Product(*[large] * 256)
    assert set(asked) == {(large, large)} and len(asked) < 10


def test_a_comparison_of_literals_is_evaluated():
    assert ground_evaluated(Lt(NumberKind(2), NumberKind(3))) == true


def test_the_literals_of_a_sum_are_combined_beside_a_symbol():
    assert ground_evaluated(Add(2, x, 3)) == Add(5, x)


def test_ground_arguments_that_combine_into_one_give_that_one():
    assert ground_evaluated(Add(2, 3)) == NumberKind(5)


def test_there_is_nothing_to_evaluate_in_a_sum_of_one_literal_and_a_symbol():
    assert ground_evaluated(Add(2, x)) is None


def test_there_is_nothing_to_evaluate_where_an_argument_has_a_symbol():
    assert ground_evaluated(sin(x)) is None
    assert ground_evaluated(Lt(2, x)) is None


def test_there_is_nothing_to_evaluate_for_a_function_declared_without_evaluate_ground():
    assert ground_evaluated(exp(NumberKind(2))) is None


def test_there_is_nothing_to_evaluate_in_an_atom():
    assert ground_evaluated(x) is None
    assert ground_evaluated(pi) is None
    assert ground_evaluated(NumberKind(2)) is None


def test_a_function_symbol_applied_to_a_literal_is_not_ground_and_is_left_alone():
    f = FunctionKind((NumberKind,), NumberKind)("f")
    assert f(2).is_ground is False
    assert ground_evaluated(f(2)) is None
    assert normalise(f(2)) == f(2)


def test_a_result_that_is_the_node_itself_is_nothing_to_evaluate():
    Kept = declare_function(
        "GroundKept", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: Kept(e),
    )
    assert ground_evaluated(Kept(pi)) is None
    assert normalise(Kept(pi)) == Kept(pi)


def test_the_identity_law_is_still_needed_for_a_ground_sum_that_add_cannot_compute():
    assert Add.evaluate_ground(pi, NumberKind(0)) is None
    assert normalise(Add(pi, 0)) == pi


def test_the_laws_of_and_are_still_needed_for_ground_arguments_because_and_has_no_evaluator():
    assert And.evaluate_ground is None
    assert normalise(And(true, false)) == false


def test_ordering_is_still_needed_for_a_ground_sum_that_add_cannot_compute():
    assert normalise(Add(pi, E)) == normalise(Add(E, pi)) == Add(E, pi)


declare_property("is_recording_its_arguments")
arguments_the_steps_saw = []


@step("is_recording_its_arguments")
def record_the_arguments(head, args):
    arguments_the_steps_saw.append(args)
    return args


Watched = declare_function(
    "GroundWatched", Many(NumberKind), returns=NumberKind, domain=true,
    evaluate_ground=larger_literal,
)
declare_properties(Watched, is_associative=True, is_recording_its_arguments=True)


def test_the_steps_are_not_applied_where_ground_evaluation_gives_an_atom():
    arguments_the_steps_saw.clear()
    assert normalise(Watched(2, 3)) == NumberKind(3)
    assert arguments_the_steps_saw == []


def test_the_steps_are_applied_to_what_ground_evaluation_leaves():
    arguments_the_steps_saw.clear()
    assert normalise(Watched(2, 3, x)) == Watched(3, x)
    assert arguments_the_steps_saw == [[NumberKind(3), x]]


def test_the_steps_are_applied_where_there_is_nothing_to_evaluate():
    arguments_the_steps_saw.clear()
    assert normalise(Watched(2, x)) == Watched(2, x)
    assert arguments_the_steps_saw == [[NumberKind(2), x]]


def test_a_result_that_is_an_atom_is_the_result_of_the_node():
    Middle = declare_function(
        "GroundMiddleAtom", NumberKind, NumberKind, NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda low, value, high: value,
    )
    assert normalise(Middle(1, pi, 3)) == pi
    assert normalise(Middle(1, 0, 3)) == NumberKind(0)


def test_a_result_with_another_head_goes_through_the_steps_of_that_head():
    PlusZero = declare_function(
        "GroundPlusZero", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: Add(0, pi, e),
    )
    assert normalise(PlusZero(E)) == Add(E, pi)


def test_a_result_with_another_head_is_evaluated_in_its_turn():
    PlusTwo = declare_function(
        "GroundPlusTwo", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: Add(e, 2),
    )
    assert normalise(PlusTwo(3)) == NumberKind(5)
    assert normalise(PlusTwo(pi)) == Add(2, pi)


def test_the_arguments_of_a_result_are_used_as_they_are():
    SinOfPlusZero = declare_function(
        "GroundSinOfPlusZero", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: sin(Add(e, 0)),
    )
    assert normalise(SinOfPlusZero(E)) == sin(Add(E, 0))


def test_one_argument_left_after_evaluation_and_the_identity_law_is_that_argument():
    assert ground_evaluated(Add(2, x, -2)) == Add(0, x)
    assert normalise(Add(2, x, -2)) == x


def sum_of_literals_that_are_not_zero(first, second):
    if first.is_literal and second.is_literal and 0 not in (first.value, second.value):
        return first.value + second.value
    return None


def test_no_argument_left_after_evaluation_and_the_identity_law_is_the_identity_element():
    Total = declare_function(
        "GroundTotal", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=sum_of_literals_that_are_not_zero,
    )
    declare_properties(Total, is_associative=True, identity_element=0)
    assert ground_evaluated(Total(0, 1, -1)) == Total(0, 0)
    assert normalise(Total(0, 1, -1)) == NumberKind(0)


def test_arguments_that_a_step_brings_together_are_combined_in_the_next_turn():
    Total = declare_function(
        "GroundTotalInOrder", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=sum_of_literals_that_are_not_zero,
    )
    declare_properties(Total, is_associative=True, identity_element=0)
    assert ground_evaluated(Total(1, 0, 2)) is None
    assert normalise(Total(1, 0, 2)) == NumberKind(3)
    assert normalise(Total(1, 0, 2, x)) == Total(3, x)


def test_a_commutative_head_combines_the_same_pairs_in_every_order_of_arrival():
    Product = declare_function(
        "GroundProductOfDifferent", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate_ground=lambda first, second: None if first == second else Mul.evaluate_ground(first, second),
    )
    declare_properties(Product, is_associative=True, is_commutative=True)
    results = {normalise(Product(*args)) for args in permutations([2, -2, -1])}
    assert results == {Product(2, 2)}


def test_ground_evaluation_and_the_steps_that_undo_each_other_raise():
    Flip = declare_function(
        "GroundFlip", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: Flop(e),
    )
    Flop = declare_function(
        "GroundFlop", NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda e: Flip(e),
    )
    with pytest.raises(RuntimeError, match="never stop changing"):
        normalise(Flip(pi))


def test_an_evaluator_that_reverses_what_ordering_does_raises():
    Reversed = declare_function(
        "GroundReversed", NumberKind, NumberKind, returns=NumberKind, domain=true,
        evaluate_ground=lambda first, second: Reversed(second, first),
    )
    declare_properties(Reversed, is_commutative=True)
    with pytest.raises(RuntimeError, match="never stop changing"):
        normalise(Reversed(E, pi))
