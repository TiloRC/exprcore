from fractions import Fraction

import pytest

from exprcore import declare_kind
from exprcore_numbers import (
    Add, BoolKind, Lambda, Many, Mul, Ne, NumberKind, Pow, declare_function, log, sin,
)
from exprcore.logic import true
from exprcore.normalising import normalise
from exprcore.properties import declare_properties

x, y = NumberKind("x"), NumberKind("y")
count = NumberKind("count")
half = Fraction(1, 2)
x_is_not_zero = lambda condition: condition == Ne(x, 0)


def test_two_copies_of_a_term_are_twice_the_term():
    assert normalise(Add(x, x)) == Mul(2, x)


def test_a_term_and_twice_the_term_are_three_times_the_term():
    assert normalise(Add(Mul(2, x), x)) == Mul(3, x)


def test_a_term_and_its_negation_cancel():
    assert normalise(Add(x, Mul(-1, x))) == NumberKind(0)


def test_a_term_that_may_have_no_value_and_its_negation_leave_zero_times_the_term():
    assert normalise(Add(log(x), Mul(-1, log(x)))) == Mul(0, log(x))


def test_a_term_that_may_have_no_value_and_its_negation_cancel_where_it_has_one():
    assert normalise(Add(log(x), Mul(-1, log(x))), x_is_not_zero) == NumberKind(0)


def test_multiples_of_a_term_that_may_have_no_value_combine_without_known():
    assert normalise(Add(Mul(2, log(x)), Mul(3, log(x)))) == Mul(5, log(x))


def test_zero_times_a_term_that_may_have_no_value_stays_as_the_absorbing_element_of_mul_leaves_it():
    assert normalise(Mul(0, log(x))) == Mul(0, log(x))
    assert normalise(Add(Mul(0, log(x)), y)) == Add(y, Mul(0, log(x)))


def test_zero_times_a_term_goes_where_it_has_a_value_as_the_absorbing_element_of_mul_takes_it():
    assert normalise(Mul(0, log(x)), x_is_not_zero) == NumberKind(0)
    assert normalise(Add(Mul(0, log(x)), y), x_is_not_zero) == y


def test_two_copies_of_a_factor_are_its_square():
    assert normalise(Mul(x, x)) == Pow(x, 2)


def test_a_square_over_a_factor_that_may_be_zero_stays():
    assert normalise(Mul(Pow(x, 2), Pow(x, -1))) == Mul(Pow(x, -1), Pow(x, 2))


def test_a_square_over_a_factor_known_not_to_be_zero_is_the_factor():
    assert normalise(Mul(Pow(x, 2), Pow(x, -1)), x_is_not_zero) == x


def test_a_factor_over_itself_stays_unless_it_is_known_not_to_be_zero():
    assert normalise(x / x) == Mul(x, Pow(x, -1))
    assert normalise(x / x, x_is_not_zero) == NumberKind(1)


def test_copies_whose_powers_are_defined_combine_beside_one_that_may_not_be():
    assert normalise(Mul(x, x, Pow(x, -1))) == Mul(Pow(x, -1), Pow(x, 2))


def test_square_roots_of_one_factor_combine_into_the_factor():
    assert normalise(Mul(Pow(x, half), Pow(x, half))) == x


def test_the_square_of_a_factor_that_may_have_no_value_needs_its_powers_to_be_defined():
    assert normalise(Mul(log(x), log(x))) == Mul(log(x), log(x))
    assert normalise(Mul(log(x), log(x)), x_is_not_zero) == Pow(log(x), 2)


def test_a_product_of_two_literals_is_evaluated_and_not_written_as_a_power():
    assert normalise(Mul(2, 2)) == NumberKind(4)


def test_a_multiple_of_a_product_keeps_the_product_as_its_base():
    assert normalise(Add(Mul(2, x, y), Mul(3, x, y))) == Mul(5, x, y)
    assert normalise(Add(Mul(x, y), Mul(x, y))) == Mul(2, x, y)


def test_a_function_whose_arguments_keep_their_order_combines_only_neighbours():
    Word = declare_kind("CopiesWord")
    w = Word("w")
    Repeat = declare_function("Repeat", w, count, returns=Word, domain=true)
    Chain = declare_function("Chain", Many(Word), returns=Word, domain=true)
    declare_properties(Chain, is_associative=True, repetition=Lambda((count, w), Repeat(w, count)))
    a, b = Word("a"), Word("b")

    assert normalise(Chain(a, a, b, a)) == Chain(Repeat(a, 2), b, a)
    assert normalise(Chain(Repeat(a, 2), a, b)) == Chain(Repeat(a, 3), b)


class Seven:
    def __init__(self, value):
        self.value = value % 7

    def __add__(self, other):
        return Seven(self.value + other.value)

    def __eq__(self, other):
        return isinstance(other, Seven) and self.value == other.value

    def __hash__(self):
        return hash(self.value)

    def __lt__(self, other):
        return self.value < other.value

    def __repr__(self):
        return f"Seven({self.value})"


def test_seven_copies_vanish_in_a_field_of_seven_elements():
    Field = declare_kind("FieldOfSeven", literals=Seven, whole_numbers=Seven)
    times, t = Field("times"), Field("t")
    Scale = declare_function("ScaleInSeven", times, t, returns=Field, domain=true)
    Sum = declare_function("SumInSeven", Many(Field), returns=Field, domain=true)
    declare_properties(
        Sum, is_associative=True, is_commutative=True, identity_element=Seven(0),
        repetition=Lambda((times, t), Scale(times, t)),
    )
    a = Field("a")

    assert normalise(Sum(*[a] * 7)) == Field(Seven(0))
    assert normalise(Sum(*[a] * 9)) == Scale(Seven(2), a)
    assert normalise(Sum(Scale(Seven(3), a), Scale(Seven(4), a))) == Field(Seven(0))


def test_a_count_of_a_kind_without_whole_numbers_is_refused():
    Plain = declare_kind("PlainForCopies", literals=Seven)
    times, t = Plain("times"), Plain("t")
    Scale = declare_function("ScalePlain", times, t, returns=Plain, domain=true)
    Sum = declare_function("SumPlain", Many(Plain), returns=Plain, domain=true)
    with pytest.raises(TypeError, match="has PlainForCopies, which has no int literals and no whole_numbers"):
        declare_properties(Sum, is_associative=True, repetition=Lambda((times, t), Scale(times, t)))


def test_a_template_of_the_wrong_kind_is_refused_naming_both_kinds():
    Total = declare_function("TotalForCopies", Many(NumberKind), returns=NumberKind, domain=true)
    p = BoolKind("p")
    with pytest.raises(TypeError, match="writes copies of BoolKind as BoolKind, but TotalForCopies returns NumberKind"):
        declare_properties(Total, is_associative=True, repetition=Lambda((count, p), p))


@pytest.mark.parametrize("e", [
    Mul(2, 2, 4, x),
    Add(2, 1, 1, x),
    Mul(3, Pow(2, half), Pow(2, half)),
    Mul(Pow(-1, half), Pow(-1, Fraction(3, 2)), x),
    Mul(Pow(0, half), Pow(0, half), y),
])
@pytest.mark.xfail(strict=True, reason=(
    "a copy of a literal is written as a literal, which evaluate leaves beside the other "
    "literals and which can be the identity or the absorbing element"
))
def test_a_copy_written_as_a_literal_is_combined_with_the_other_literals_only_by_normalising_again(e):
    assert normalise(normalise(e)) == normalise(e)


@pytest.mark.xfail(strict=True, reason=(
    "Mul(2, 3, y) is read as 2 copies of Mul(3, y), but 4 copies are written Mul(3, 4, y), "
    "which is read as 3 copies of Mul(4, y)"
))
def test_a_multiple_of_a_product_with_two_literal_factors_reads_back_as_it_was_written():
    e = Add(Mul(2, 3, y), Mul(2, 3, y), Mul(3, 4, y))
    assert normalise(normalise(e)) == normalise(e)


def test_sine_squared_needs_nothing_known():
    assert normalise(sin(x) * sin(x)) == Pow(sin(x), 2)
