from fractions import Fraction

import pytest

from exprcore.assumptions import true
from exprcore.core import declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Add, Lambda, Many, Mul, Ne, NumberKind, Pow, declare_function, log, sin

x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
count, term = NumberKind("count"), NumberKind("term")
half = Fraction(1, 2)
everything = lambda condition: True
x_is_not_zero = lambda condition: condition == Ne(x, 0)
always = Lambda(count, true)

Total = declare_function("NestedTotal", Many(NumberKind), returns=NumberKind, domain=true)
Scale = declare_function("NestedScale", count, term, returns=NumberKind, domain=true)
declare_properties(
    Total, is_associative=True, is_commutative=True, identity_element=0,
    repetition=Lambda((count, term), Scale(count, term)), regrouping=always,
)
Seq = declare_function("NestedSeq", Many(NumberKind), returns=NumberKind, domain=true)
Rep = declare_function("NestedRep", count, term, returns=NumberKind, domain=true)
declare_properties(Seq, is_associative=True, repetition=Lambda((count, term), Rep(count, term)), regrouping=always)
Plain = declare_function("NestedPlain", Many(NumberKind), returns=NumberKind, domain=true)
Times = declare_function("NestedTimes", count, term, returns=NumberKind, domain=true)
declare_properties(
    Plain, is_associative=True, is_commutative=True, identity_element=0,
    repetition=Lambda((count, term), Times(count, term)),
)


@pytest.mark.parametrize("e, expected", [
    (Pow(x * y, -1) * (x * y), NumberKind(1)),
    (Pow(Pow(x, 3), -1) * Pow(x, 3), NumberKind(1)),
    (x**2 / x**3, Pow(x, -1)),
    (x / (x * y), Pow(y, -1)),
    (Pow(Pow(x, 3), -1), Pow(x, -3)),
    (Pow(Pow(x, -1), -1), x),
])
def test_nested_powers_are_regrouped_where_everything_holds(e, expected):
    assert normalise(e, everything) == expected


@pytest.mark.parametrize("e, expected", [
    (-(x + y) + x + y, NumberKind(0)),
    (2 * (x + y) + (x + y), Add(Mul(3, x), Mul(3, y))),
    (2 * (x + y), Add(Mul(2, x), Mul(2, y))),
    (sin(2 * (x + y)), sin(Add(Mul(2, x), Mul(2, y)))),
    (half * (x + log(y)), Add(Mul(half, x), Mul(half, log(y)))),
    (Pow(Pow(x, 3), 2), Pow(x, 6)),
    (Pow(Pow(x, half), 2), x),
    (Pow(Mul(x, y), 2), Mul(Pow(x, 2), Pow(y, 2))),
    (Pow(Mul(x, y), -1), Mul(Pow(x, -1), Pow(y, -1))),
    (Pow(Mul(2, x), 3), Mul(8, Pow(x, 3))),
    (Mul(z, Pow(Mul(x, y), 2)), Mul(z, Pow(x, 2), Pow(y, 2))),
    (Mul(x, Pow(Mul(x, y), 2)), Mul(Pow(x, 3), Pow(y, 2))),
    (x / (x * y), Mul(x, Pow(x, -1), Pow(y, -1))),
])
def test_nested_copies_are_regrouped_without_asking(e, expected):
    assert normalise(e) == expected


@pytest.mark.parametrize("e", [
    Pow(Pow(x, 2), half),
    Pow(Mul(x, y), half),
    Mul(z, Pow(Mul(x, y), half)),
    Pow(Pow(x, -1), -1),
    Pow(Pow(log(x), 2), 3),
    Pow(Pow(x, y), 2),
    Pow(Add(x, y), 2),
    x * (y + z),
    Mul(2, x, Add(y, z)),
])
def test_what_is_left_as_written(e):
    assert normalise(e) == e


def test_a_power_of_a_power_that_may_have_no_value_is_regrouped_where_it_has_one():
    assert normalise(Pow(Pow(x, -1), -1), x_is_not_zero) == x
    assert normalise(Pow(Pow(log(x), 2), 3), x_is_not_zero) == Pow(log(x), 6)


def test_a_count_beside_a_sum_is_read_the_same_however_the_product_is_bracketed():
    assert normalise(Mul(Mul(9, Add(y, z)), x)) == normalise(Mul(9, x, Add(y, z))) == Mul(9, x, Add(y, z))


@pytest.mark.parametrize("names", [["regrouping"], [("regrouping", Mul)], ["repetition"], ["is_associative"]])
def test_without_a_property_that_regrouping_needs_nested_copies_stay(names):
    assert normalise(Pow(Pow(x, 3), 2), without_properties=names) == Pow(Pow(x, 3), 2)
    assert normalise(Pow(Mul(x, y), 2), without_properties=names).head == Pow


def test_without_is_commutative_a_product_is_not_split_but_copies_of_copies_are_regrouped():
    assert normalise(Pow(Mul(x, y), 2), without_properties=["is_commutative"]) == Pow(Mul(x, y), 2)
    assert normalise(Pow(Pow(x, 3), 2), without_properties=["is_commutative"]) == Pow(x, 6)


def test_only_the_regrouping_of_one_function_can_be_left_out():
    assert normalise(Mul(2, Add(x, Pow(Pow(y, 2), 2))), without_properties=[("regrouping", Add)]) == Mul(2, Add(x, Pow(y, 4)))


@pytest.mark.parametrize("e, expected", [
    (Total(Scale(2, Scale(3, x)), x), Scale(7, x)),
    (Scale(2, Scale(3, x)), Scale(6, x)),
    (Total(Scale(2, Total(x, y)), x), Total(Scale(2, y), Scale(3, x))),
    (Scale(2, Total(x, y)), Total(Scale(2, x), Scale(2, y))),
    (Scale(half, Total(x, Scale(4, y))), Total(Scale(half, x), Scale(2, y))),
    (Seq(Rep(2, Rep(3, x)), x), Rep(7, x)),
    (Rep(2, Rep(3, x)), Rep(6, x)),
    (Rep(2, Seq(x, y)), Rep(2, Seq(x, y))),
    (Seq(Rep(2, Seq(x, y)), x), Seq(Rep(2, Seq(x, y)), x)),
    (Times(2, Times(3, x)), Times(2, Times(3, x))),
    (Times(2, Plain(x, y)), Times(2, Plain(x, y))),
    (Plain(Times(2, Plain(x, y)), x), Plain(x, Times(2, Plain(x, y)))),
])
def test_functions_declared_here_regroup_as_their_properties_say(e, expected):
    assert normalise(e) == expected
    assert normalise(expected) == expected


@pytest.mark.parametrize("e, expected", [
    (Pow(x, 1), x),
    (Pow(log(x), 1), log(x)),
    (Scale(1, x), x),
    (Times(1, x), x),
    (Rep(1, Seq(x, y)), Seq(x, y)),
    (Total(y, Scale(0, x)), y),
    (Scale(0, x), NumberKind(0)),
    (Rep(0, x), Rep(0, x)),
    (Pow(x, 0), Pow(x, 0)),
    (Mul(y, Pow(x, 0)), Mul(y, Pow(x, 0))),
    (Pow(0, 0), Pow(0, 0)),
    (Mul(0, log(x)), Mul(0, log(x))),
])
def test_one_copy_is_the_base_and_no_copies_are_the_identity_element_where_they_have_a_value(e, expected):
    assert normalise(e) == expected


def test_no_copies_of_a_factor_known_not_to_be_zero_are_one():
    assert normalise(Pow(x, 0), x_is_not_zero) == NumberKind(1)
    assert normalise(Mul(y, Pow(x, 0)), x_is_not_zero) == y
    assert normalise(Pow(0, 0), x_is_not_zero) == Pow(0, 0)


def test_counts_of_a_kind_without_plus_are_not_multiplied():
    Tally = declare_kind("NestedTally", literals=int)
    tally, item = Tally("tally"), Tally("item")
    Heap = declare_function("NestedHeap", Many(Tally), returns=Tally, domain=true)
    Lots = declare_function("NestedLots", tally, item, returns=Tally, domain=true)
    declare_properties(
        Heap, is_associative=True, is_commutative=True,
        repetition=Lambda((tally, item), Lots(tally, item)), regrouping=Lambda(tally, true),
    )
    a, b = Tally("a"), Tally("b")
    assert normalise(Lots(2, Lots(3, a))) == Lots(2, Lots(3, a))
    assert normalise(Lots(2, Heap(a, b))) == Heap(Lots(2, a), Lots(2, b))


@pytest.mark.parametrize("properties, message", [
    ({"is_associative": True, "regrouping": always}, "needs a repetition that writes copies as a function"),
    ({"repetition": Lambda((count, term), Mul(count, term)), "regrouping": always}, "needs is_associative=True"),
    (
        {"is_associative": True, "repetition": Lambda((count, term), Mul(count, term)), "regrouping": true},
        "must be a Lambda of a count of NumberKind and a BoolKind condition, got true",
    ),
    (
        {"is_associative": True, "repetition": Lambda((count, term), Mul(count, term)), "regrouping": Lambda(count, Ne(count, x))},
        r"must be true or false for the count 1, got Ne\(1, x\)",
    ),
])
def test_a_regrouping_that_cannot_be_applied_is_refused(properties, message):
    Refused = declare_function("NestedRefused", Many(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(TypeError, match=f"the regrouping of NestedRefused {message}"):
        declare_properties(Refused, **properties)
