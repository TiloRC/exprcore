from fractions import Fraction

import pytest
from exprcore.assumptions import declare_function, true
from exprcore.normalising import declare_properties, normalise
from exprcore_logic import And
from exprcore_numbers import Eq, I, Lambda, Mul, Ne, NumberKind, Pow, log, re

a, b, count = NumberKind("a"), NumberKind("b"), NumberKind("count")
x = NumberKind("x")
both_real = And(Eq(re(a), a), Eq(re(b), b))
anything_holds = lambda condition: True
x_is_not_zero = lambda condition: condition == Ne(x, 0)

Scale = declare_function("DomainsScale", count, a, returns=NumberKind, domain=true)

RealIdempotent = declare_function("RealIdempotent", a, b, returns=NumberKind, domain=both_real)
declare_properties(RealIdempotent, is_commutative=True, repetition=Lambda((count, a), a))

RealScaled = declare_function("RealScaled", a, b, returns=NumberKind, domain=both_real)
declare_properties(
    RealScaled, is_commutative=True, identity_element=0, absorbing_element=9,
    repetition=Lambda((count, a), Scale(count, a)),
)

Apart = declare_function("Apart", a, b, returns=NumberKind, domain=Ne(a, b))
declare_properties(Apart, is_commutative=True, identity_element=0)

TotalScaled = declare_function("TotalScaled", a, b, returns=NumberKind, domain=true)
declare_properties(TotalScaled, is_commutative=True, repetition=Lambda((count, a), Scale(count, a)))

Ratio = declare_function(
    "Ratio", a, b, returns=NumberKind, domain=Ne(b, 0),
    evaluate=lambda a, b: NumberKind(Fraction(a.value, b.value)),
)


def test_copies_of_the_imaginary_unit_stay_under_an_idempotent_function_defined_on_reals():
    assert normalise(RealIdempotent(I, I)) == RealIdempotent(I, I)


def test_copies_of_a_symbol_stay_under_an_idempotent_function_defined_on_reals():
    assert normalise(RealIdempotent(x, x)) == RealIdempotent(x, x)


def test_copies_under_an_idempotent_function_collapse_where_its_domain_is_known_to_hold():
    assert normalise(RealIdempotent(I, I), anything_holds) == I


def test_two_copies_written_by_the_template_stay_where_the_function_may_have_no_value():
    assert normalise(RealScaled(I, I)) == RealScaled(I, I)


def test_copies_whose_counts_add_to_one_stay_where_the_function_may_have_no_value():
    assert normalise(RealScaled(Scale(2, I), Scale(-1, I))) == RealScaled(Scale(-1, I), Scale(2, I))


def test_copies_whose_counts_add_to_zero_stay_where_the_function_may_have_no_value():
    assert normalise(RealScaled(I, Scale(-1, I))) == RealScaled(I, Scale(-1, I))


def test_copies_whose_counts_add_to_zero_leave_the_identity_where_the_domain_holds():
    assert normalise(RealScaled(x, Scale(-1, x)), anything_holds) == NumberKind(0)


def test_the_identity_stays_beside_an_argument_where_the_function_may_have_no_value():
    assert normalise(RealScaled(I, 0)) == RealScaled(0, I)


def test_the_absorbing_element_stays_where_the_function_may_have_no_value():
    assert normalise(RealScaled(I, 9)) == RealScaled(9, I)


def test_the_absorbing_element_takes_a_real_argument():
    assert normalise(RealScaled(NumberKind(2), 9)) == NumberKind(9)


def test_an_argument_beside_the_identity_stays_where_they_may_be_equal():
    assert normalise(Apart(x, 0)) == Apart(0, x)


def test_an_argument_beside_the_identity_is_left_where_they_are_known_to_differ():
    assert normalise(Apart(x, 0), x_is_not_zero) == x


def test_two_identities_stay_under_a_function_with_no_value_there():
    assert normalise(Apart(0, 0)) == Apart(0, 0)


def test_copies_whose_counts_add_to_zero_stay_under_a_function_with_two_arguments_and_no_identity():
    assert normalise(TotalScaled(x, Scale(-1, x))) == TotalScaled(x, Scale(-1, x))


def test_literals_outside_the_domain_are_not_given_to_the_evaluator():
    assert normalise(Ratio(1, 0)) == Ratio(1, 0)


def test_literals_inside_the_domain_are_evaluated():
    assert normalise(Ratio(1, 2)) == NumberKind(Fraction(1, 2))


@pytest.mark.xfail(strict=True, reason="copies combine only where the template is defined at each count")
def test_two_reciprocals_combine_into_a_reciprocal_square_without_ask():
    assert normalise(Mul(Pow(x, -1), Pow(x, -1))) == Pow(x, -2)


@pytest.mark.xfail(strict=True, reason="copies combine only where the template is defined at each count")
def test_two_copies_of_a_logarithm_combine_into_its_square_without_ask():
    assert normalise(Mul(log(x), log(x))) == Pow(log(x), 2)
