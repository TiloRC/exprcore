"""The symmetries of a square, as its author would write them once issue 98 is done."""

import math
from itertools import product
from typing import NamedTuple

import pytest

from nary import (
    BoolKind, Eq, NumberKind, declare_function, declare_kind, declare_kind_family, set_operator,
)
from nary.logic import And, true
from nary.normalising import normalise
from nary.properties import declare_properties
from nary.rewriting import rewrite
from nary.rules import rule

CORNERS = 4


class Element(NamedTuple):
    rotations: int
    flipped: bool

    def __repr__(self):
        turned = {0: "", 1: "r"}.get(self.rotations, f"r^{self.rotations}")
        return turned + "s" * self.flipped or "1"


def element(rotations, flipped):
    return Element(rotations % CORNERS, bool(flipped))


DihedralKind = declare_kind("DihedralKind", literals=(Element,))
identity, r, s = map(DihedralKind, [element(0, False), element(1, False), element(0, True)])
ELEMENTS = [
    DihedralKind(element(rotations, flipped))
    for flipped in (False, True)
    for rotations in range(CORNERS)
]


def composed(first, second):
    first, second = first.value, second.value
    turn = -second.rotations if first.flipped else second.rotations
    return element(first.rotations + turn, first.flipped ^ second.flipped)


Compose = declare_function(
    "Compose", DihedralKind, DihedralKind, returns=DihedralKind, domain=true,
    evaluate_ground=composed,
)
Inverse = declare_function("Inverse", DihedralKind, returns=DihedralKind, domain=true)
Power = declare_function("Power", DihedralKind, NumberKind, returns=DihedralKind, domain=true)
set_operator(DihedralKind, "*", Compose)
set_operator(DihedralKind, "**", Power)

half_turn = DihedralKind(element(CORNERS // 2, False))

declare_properties(
    Compose,
    is_associative=True,
    identity_element=identity,
    inverse_function=Inverse,
    power_function=Power,
    copies_that_make_the_identity=math.lcm(CORNERS, 2),
    central_elements=(identity, half_turn),
)

Same = declare_function(
    "Same", DihedralKind, DihedralKind, returns=BoolKind, domain=true,
    evaluate_ground=lambda first, second: first == second,
)
IsFlip = declare_function(
    "IsFlip", DihedralKind, returns=BoolKind, domain=true,
    evaluate_ground=lambda e: e.value.flipped,
)
IsRotation = declare_function(
    "IsRotation", DihedralKind, returns=BoolKind, domain=true,
    evaluate_ground=lambda e: not e.value.flipped,
)

a, b = DihedralKind("a"), DihedralKind("b")
RULES = [
    rule(a**2, identity, when=IsFlip(a)),
    rule(Inverse(a), a, when=IsFlip(a)),
    rule(Compose(a, b, a), Inverse(b), when=And(IsFlip(a), IsRotation(b))),
    rule(Same(a, a), true),
]


def simplify(e, facts=()):
    def known(condition):
        condition = normalise(condition)
        parts = condition.args if not condition.is_atom and condition.head == And else [condition]
        return condition == true or all(part in facts for part in parts)

    while True:
        simpler = normalise(rewrite(normalise(e, known), RULES, known), known)
        if simpler == e:
            return e
        e = simpler


x, y, z = DihedralKind("x"), DihedralKind("y"), DihedralKind("z")
k = NumberKind("k")


def missing(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


def test_every_pair_of_elements_composes_as_composed_says_in_a_loop():
    for first, second in product(ELEMENTS, repeat=2):
        assert normalise(first * second) == DihedralKind(composed(first, second))


def test_neighbouring_elements_are_combined_and_separated_ones_are_not():
    assert normalise(r * s * x * s * r * y * r) == Compose(element(1, True), x, element(3, True), y, r)


def test_a_composition_of_one_argument_is_the_argument_and_of_none_is_the_identity():
    assert normalise(Compose(x)) == x and normalise(Compose()) == identity


def test_the_inverse_of_every_element_is_worked_out_from_composed_in_a_loop():
    for e in ELEMENTS:
        assert normalise(e * Inverse(e)) == normalise(Inverse(e) * e) == identity


def test_a_power_of_an_element_is_worked_out_from_composed():
    assert normalise(r**3) == DihedralKind(element(3, False)) and normalise(s**3) == s


def test_a_symbol_and_its_inverse_are_removed():
    assert normalise(x * Inverse(x)) == normalise(Inverse(x) * x) == identity


def test_elements_meet_once_a_symbol_and_its_inverse_between_them_are_removed():
    assert normalise(r * x * Inverse(x) * s) == DihedralKind(element(1, True))


def test_inverses_are_removed_from_the_inside_out():
    assert normalise(x * r * Inverse(r) * Inverse(x)) == identity


def test_the_inverse_of_an_inverse():
    assert normalise(Inverse(Inverse(x))) == x


def test_the_inverse_of_two_composed_is_their_inverses_in_the_opposite_order():
    assert normalise(Inverse(x * y)) == Inverse(y) * Inverse(x)


def test_the_inverse_of_three_composed_is_their_inverses_in_the_opposite_order():
    assert normalise(Inverse(x * y * z)) == Compose(Inverse(z), Inverse(y), Inverse(x))


def test_the_inverse_of_an_element_composed_with_a_symbol():
    assert normalise(Inverse(r * x)) == Compose(Inverse(x), element(3, False))


def test_a_composition_and_its_inverse_are_removed():
    assert normalise(Inverse(x * y) * x * y) == normalise(x * y * Inverse(x * y)) == identity


def test_two_copies_become_a_power():
    assert normalise(x * x) == x**2


def test_three_copies_are_the_inverse():
    assert normalise(x * x * x) == Inverse(x)


def test_four_copies_are_the_identity():
    assert normalise(x * x * x * x) == identity


def test_copies_and_an_inverse_are_counted_together():
    assert normalise(x * x * Inverse(x)) == x


def test_powers_of_one_symbol_are_counted_together():
    assert normalise(x**2 * x**3) == x


def test_only_neighbouring_copies_are_counted_together():
    assert normalise(Compose(x, x, y, y, y, Inverse(y), x)) == Compose(x**2, y**2, x)


def test_the_first_and_the_zeroth_power():
    assert normalise(x**1) == x and normalise(x**0) == identity


def test_a_power_is_brought_between_minus_one_and_two():
    assert [normalise(x**copies) for copies in (3, 4, 7, 8, -6)] == [Inverse(x), identity, Inverse(x), identity, x**2]


def test_a_power_of_a_power():
    assert normalise((x**2) ** 3) == x**2


def test_the_inverse_of_a_power():
    assert normalise(Inverse(x**3)) == x


def test_a_power_with_a_symbol_for_the_number_of_copies_stays():
    assert normalise(x**k) == x**k


def test_a_power_with_a_symbol_for_the_number_of_copies_and_one_more_copy():
    assert normalise(x**k * x) == x ** (k + 1)


@missing("no rule says that a power of a composition of two that commute is a composition of powers")
def test_a_power_of_two_rotations_composed():
    assert simplify((x * y) ** 2, facts={IsRotation(x), IsRotation(y)}) == x**2 * y**2


def test_a_half_turn_comes_first():
    assert normalise(x * half_turn) == half_turn * x


def test_a_quarter_turn_stays_where_it_is():
    assert normalise(x * r) == x * r


def test_two_half_turns_meet_and_are_removed():
    assert normalise(x * half_turn * y * half_turn) == x * y and normalise(half_turn * x * half_turn) == x


def test_a_half_turn_between_two_copies_lets_them_become_a_power():
    assert normalise(x * half_turn * x) == half_turn * x**2


@missing("no fact says that a symbol commutes with every element, and a step cannot ask what is known")
def test_a_symbol_known_to_commute_with_every_element_comes_first():
    IsCentral = declare_function("IsCentral", DihedralKind, returns=BoolKind, domain=true)
    assert simplify(x * z * Inverse(x), facts={IsCentral(z)}) == z


def test_a_flip_composed_with_itself_is_the_identity():
    assert simplify(x * x, facts={IsFlip(x)}) == identity


def test_a_symbol_not_known_to_be_a_flip_composed_with_itself_stays_a_power():
    assert simplify(x * x) == x**2


def test_a_flip_composed_with_itself_between_other_symbols_is_removed():
    assert simplify(y * x * x * z, facts={IsFlip(x)}) == y * z


def test_a_flip_is_its_own_inverse():
    assert simplify(Inverse(x), facts={IsFlip(x)}) == x


def test_a_rotation_between_two_copies_of_a_flip_is_inverted():
    assert simplify(y * x * y, facts={IsFlip(y), IsRotation(x)}) == Inverse(x)


def test_whether_an_element_is_a_flip_is_worked_out_and_whether_a_symbol_is_a_rotation_is_asked():
    assert simplify(s * x * s, facts={IsRotation(x)}) == Inverse(x)


def test_a_symbol_not_known_to_be_a_rotation_between_two_flips_stays():
    assert simplify(s * x * s) == Compose(s, x, s)


@missing("rewrite asks known about And(IsFlip(s), IsRotation(x)) as written and does not work out IsFlip(s)")
def test_rewrite_alone_works_out_the_part_of_a_condition_that_is_about_an_element():
    assert rewrite(Compose(s, x, s), RULES, known={IsRotation(x)}.__contains__) == Inverse(x)


@missing("a rule for a function that is not commutative matches all the arguments or none")
def test_a_rotation_between_two_copies_of_a_flip_beside_another_argument_is_inverted():
    assert simplify(z * y * x * y, facts={IsFlip(y), IsRotation(x)}) == z * Inverse(x)


@missing("no way to say that two arguments known to commute may be put in one order")
def test_two_rotations_are_put_in_one_order_so_a_rotation_meets_its_inverse():
    assert simplify(x * y * Inverse(x), facts={IsRotation(x), IsRotation(y)}) == y


@missing("no way to say that two arguments known to commute may be put in one order")
def test_a_rotation_and_a_quarter_turn_are_put_in_one_order():
    assert simplify(x * r * Inverse(x), facts={IsRotation(x)}) == r


@missing("nothing works out a fact about a composition from the facts about its arguments")
def test_a_flip_composed_with_a_rotation_is_a_flip():
    assert simplify(IsFlip(x * y), facts={IsFlip(x), IsRotation(y)}) == true


@missing("nothing works out a fact about a composition from the facts about its arguments")
def test_a_symbol_composed_with_itself_is_a_rotation():
    assert simplify(IsRotation(x * x)) == true


def test_two_compositions_that_give_one_element_are_the_same():
    assert normalise(Same(r * s, s * r * r * r)) == true


def test_two_compositions_that_give_different_elements_are_not_the_same():
    assert normalise(Same(r * s, s * r)) != true


def test_a_symbol_is_the_same_as_itself():
    assert simplify(Same(x, x)) == true


def test_a_symbol_composed_with_its_inverse_is_the_same_as_the_identity():
    assert simplify(Same(x * Inverse(x), identity)) == true


@missing("Eq takes numbers only, so the author declares Same")
def test_eq_compares_two_elements():
    assert normalise(Eq(r * s, s * r * r * r)) == true


@missing("no way to say that two arguments known to commute may be put in one order")
def test_two_rotations_composed_in_the_two_orders_are_the_same():
    assert simplify(Same(x * y, y * x), facts={IsRotation(x), IsRotation(y)}) == true


def test_a_value_that_is_not_an_element_is_refused():
    with pytest.raises(TypeError):
        DihedralKind((1, False))


def test_five_quarter_turns_are_one_quarter_turn():
    assert DihedralKind(element(5, False)) == r


@missing("a kind cannot put the values of its literals in one form, so the author calls element")
def test_five_quarter_turns_written_without_element_are_one_quarter_turn():
    assert DihedralKind(Element(5, False)) == r


@missing("a parameter of a kind family has to be a kind, so not the number of corners")
def test_the_number_of_corners_is_a_parameter_of_the_kind():
    Dihedral = declare_kind_family("Dihedral", params=1)
    assert Dihedral(3) is not Dihedral(4)
