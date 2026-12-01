from fractions import Fraction

from exprcore.assumptions import true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Add, Mul, NumberKind, Pow, declare_function, log

x, y = NumberKind("x"), NumberKind("y")
half = Fraction(1, 2)
large = NumberKind(2**13_000)
everything_holds = lambda condition: True


def test_two_literals_beside_a_symbol_are_added():
    assert normalise(Add(1, 2, x)) == Add(3, x)


def test_three_literals_beside_a_symbol_are_added_in_one_run():
    assert normalise(Add(2, 1, 1, x)) == Add(4, x)


def test_three_literals_beside_a_symbol_are_multiplied_in_one_run():
    assert normalise(Mul(2, 2, 4, x)) == Mul(16, x)


def test_multiples_of_a_product_with_two_literal_factors_add_their_folded_counts():
    assert normalise(Add(Mul(2, 3, y), Mul(2, 3, y), Mul(3, 4, y))) == Mul(24, y)


def test_a_copy_written_as_a_literal_is_multiplied_with_the_other_literal():
    assert normalise(Mul(3, Pow(2, half), Pow(2, half))) == NumberKind(6)


def test_literals_that_fold_to_the_identity_element_disappear():
    assert normalise(Add(1, -1, x)) == x


def test_literals_that_fold_to_the_absorbing_element_leave_an_argument_that_may_have_no_value():
    assert normalise(Mul(2, 0, log(x))) == Mul(0, log(x))


def test_literals_that_fold_to_the_absorbing_element_absorb_where_every_argument_has_a_value():
    assert normalise(Mul(2, 0, log(x)), everything_holds) == NumberKind(0)


def test_a_literal_is_not_read_as_a_copy_of_the_base_of_a_power():
    assert normalise(Mul(2, Pow(2, half))) == Mul(2, Pow(2, half))


def test_literals_the_evaluator_refuses_stay_and_are_read_as_copies():
    assert normalise(Mul(large, large, x)) == Mul(Pow(large, 2), x)


def test_copies_written_as_a_literal_the_evaluator_refuses_to_fold_are_read_as_copies_in_the_same_run():
    e = Mul(large, Pow(large, half), Pow(large, half))
    assert normalise(e) == Pow(large, 2)


Hours = declare_kind("HoursToFold", literals=int)
Then = declare_function(
    "ThenToFold", Many(Hours), returns=Hours, domain=true,
    evaluate=lambda *hours: Hours(sum(hour.value for hour in hours) % 12),
)
declare_properties(Then, is_associative=True, is_commutative=True, identity_element=0)


def test_literals_of_another_kind_fold_with_its_own_evaluator():
    assert normalise(Then(Hours(9), Hours("start"), Hours(5))) == Then(Hours(2), Hours("start"))


def test_literals_of_another_kind_that_fold_to_the_identity_element_disappear():
    assert normalise(Then(Hours(9), Hours("start"), Hours(3))) == Hours("start")


Digits = declare_kind("DigitsToFold", literals=int)
Joined = declare_function(
    "JoinedToFold", Many(Digits), returns=Digits, domain=true,
    evaluate=lambda *digits: Digits(int("".join(str(digit.value) for digit in digits))),
)
declare_properties(Joined, is_associative=True)


def test_a_function_whose_arguments_keep_their_order_folds_neighbouring_literals_only():
    w = Digits("w")
    assert normalise(Joined(Digits(1), Digits(2), w, Digits(3), Digits(4))) == Joined(Digits(12), w, Digits(34))


Unevaluated = declare_function("UnevaluatedToFold", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Unevaluated, is_associative=True, is_commutative=True, identity_element=0)


def test_a_function_without_an_evaluator_leaves_its_literals_as_they_are():
    assert normalise(Unevaluated(2, x, 1)) == Unevaluated(1, 2, x)
