"""The symmetries of a square: (rotations, flipped) turns it that many quarters, then maybe flips it."""

from itertools import product

import pytest

from nary import (
    Many, declare_function, declare_kind, declare_kind_family, on_literals, set_operator,
)
from nary.logic import true
from nary.normalising import normalise
from nary.properties import declare_properties

N = 4
DihedralKind = declare_kind("DihedralKind", literals=(tuple,))
identity, r, s = DihedralKind((0, False)), DihedralKind((1, False)), DihedralKind((0, True))


def composed(*elements):
    rotations, flipped = 0, False
    for more_rotations, more_flipped in elements:
        rotations = (rotations + (-more_rotations if flipped else more_rotations)) % N
        flipped ^= more_flipped
    return rotations, flipped


def inverted(element):
    rotations, flipped = element
    return element if flipped else ((-rotations) % N, False)


Compose = declare_function(
    "Compose", Many(DihedralKind), returns=DihedralKind, domain=true,
    evaluate_ground=on_literals(composed),
)
Inverse = declare_function(
    "Inverse", DihedralKind, returns=DihedralKind, domain=true,
    evaluate_ground=on_literals(inverted),
)
declare_properties(Compose, is_associative=True, identity_element=identity)
set_operator(DihedralKind, "*", Compose)

x, y = DihedralKind("x"), DihedralKind("y")
ELEMENTS = [(rotations, flipped) for flipped in (False, True) for rotations in range(N)]


def test_the_star_builds_a_composition_and_simplifies_nothing():
    assert r * r == Compose(r, r)


def test_two_rotations_then_a_flip():
    assert normalise(r * r * s) == DihedralKind((2, True))


def test_a_flip_then_a_rotation():
    assert normalise(s * r) == DihedralKind((3, True))


def test_a_rotation_then_a_flip():
    assert normalise(r * s) == DihedralKind((1, True))


def test_a_rotation_and_a_flip_give_different_elements_in_the_two_orders():
    assert normalise(r * s) != normalise(s * r)


def test_four_rotations_are_the_identity():
    assert normalise(r * r * r * r) == identity


def test_two_flips_are_the_identity():
    assert normalise(s * s) == identity


def test_the_inverse_of_a_rotation_is_three_rotations():
    assert normalise(Inverse(r)) == DihedralKind((3, False))


def test_the_inverse_of_a_flip_is_the_flip():
    assert normalise(Inverse(s)) == s


def test_the_inverse_of_a_composition_of_literals_is_a_literal():
    assert normalise(Inverse(r * s)) == DihedralKind((1, True))


def test_neighbouring_literals_before_a_symbol_are_combined():
    assert normalise(r * s * x) == Compose((1, True), x)


def test_neighbouring_literals_after_a_symbol_are_combined():
    assert normalise(x * s * r) == Compose(x, (3, True))


def test_literals_on_the_two_sides_of_a_symbol_are_not_combined():
    assert normalise(r * x * s) == Compose(r, x, s)


def test_a_literal_between_two_symbols_stays_between_them():
    assert normalise(x * r * y) == Compose(x, r, y)


def test_two_symbols_are_not_put_in_another_order():
    assert normalise(y * x) == Compose(y, x)


def test_each_run_of_neighbouring_literals_in_a_longer_composition_is_combined():
    combined = Compose((1, True), x, (3, True), y, (1, False))
    assert normalise(r * s * x * s * r * y * r) == combined


def test_a_literal_and_its_inverse_between_two_symbols_are_removed():
    assert normalise(x * r * Inverse(r) * y) == Compose(x, y)


def test_two_flips_between_two_symbols_are_removed():
    assert normalise(x * s * s * y) == Compose(x, y)


def test_a_symbol_composed_with_the_identity_is_the_symbol():
    assert normalise(x * identity) == x


def test_the_identity_composed_with_a_symbol_is_the_symbol():
    assert normalise(identity * x) == x


def test_literals_that_combine_to_the_identity_beside_a_symbol_leave_the_symbol():
    assert normalise(r * r * r * r * x) == x


def test_a_composition_of_nothing_is_the_identity():
    assert normalise(Compose()) == identity


def test_rotations_nested_on_the_two_sides_and_the_flat_composition_agree():
    assert normalise((x * r) * (r * y)) == normalise(Compose(x, r, r, y)) == Compose(x, (2, False), y)


def test_literals_nested_to_the_right_and_the_flat_composition_agree():
    assert normalise(r * (s * x)) == normalise(Compose(r, s, x)) == Compose((1, True), x)


def test_a_literal_and_its_inverse_in_different_groups_and_the_flat_composition_agree():
    assert normalise((x * r) * (Inverse(r) * y)) == normalise(Compose(x, r, Inverse(r), y)) == Compose(x, y)


def test_four_rotations_nested_deeply_and_the_flat_composition_agree():
    assert normalise(x * (r * (r * (r * r)))) == normalise(Compose(x, r, r, r, r)) == x


def test_a_composition_of_literals_is_ground():
    assert (r * s).is_ground is True


def test_the_inverse_of_a_literal_is_ground():
    assert Inverse(r).is_ground is True


def test_a_composition_of_a_literal_and_a_symbol_is_not_ground():
    assert (r * x).is_ground is False


def test_every_pair_of_elements_composes_to_the_literal_that_composed_gives_in_a_loop():
    for a, b in product(ELEMENTS, repeat=2):
        assert normalise(Compose(a, b)) == DihedralKind(composed(a, b))


def test_every_element_composed_with_its_inverse_is_the_identity_in_a_loop():
    for a in ELEMENTS:
        assert normalise(Compose(a, Inverse(a))) == normalise(Compose(Inverse(a), a)) == identity


def test_every_triple_of_elements_composes_to_the_same_literal_in_both_nestings_in_a_loop():
    for a, b, c in product(ELEMENTS, repeat=3):
        left, right = Compose(Compose(a, b), c), Compose(a, Compose(b, c))
        assert normalise(left) == normalise(right) == DihedralKind(composed(a, b, c))


@pytest.mark.xfail(strict=True, reason="no law removes an argument and its inverse where they are neighbours")
def test_a_symbol_composed_with_its_inverse_is_the_identity():
    assert normalise(x * Inverse(x)) == identity


@pytest.mark.xfail(strict=True, reason="no law removes an argument and its inverse where they are neighbours")
def test_literals_meet_and_combine_once_a_symbol_and_its_inverse_between_them_are_removed():
    assert normalise(r * x * Inverse(x) * s) == DihedralKind((1, True))


@pytest.mark.xfail(strict=True, reason="no property says that a function reverses a composition")
def test_the_inverse_of_a_composition_is_the_inverses_in_the_opposite_order():
    assert normalise(Inverse(x * y)) == Compose(Inverse(y), Inverse(x))


@pytest.mark.xfail(strict=True, reason="no property says that a function undoes itself")
def test_the_inverse_of_the_inverse_of_a_symbol_is_the_symbol():
    assert normalise(Inverse(Inverse(x))) == x


@pytest.mark.xfail(strict=True, reason="no property says how many copies of an argument compose to the identity")
def test_eight_copies_of_a_symbol_compose_to_the_identity():
    assert normalise(x * x * x * x * x * x * x * x) == identity


@pytest.mark.xfail(strict=True, reason="a parameter of a kind family has to be a kind, so not the number 4")
def test_the_number_of_corners_is_a_parameter_of_the_kind():
    Dihedral = declare_kind_family("Dihedral", params=1)
    assert Dihedral(3) is not Dihedral(4)


@pytest.mark.xfail(strict=True, reason="a kind accepts every value of its literal types")
def test_a_pair_that_is_not_an_element_is_not_accepted_as_a_literal():
    with pytest.raises((TypeError, ValueError)):
        DihedralKind((9, "no flip"))


@pytest.mark.xfail(strict=True, reason="a kind has no way to write equal values as one literal")
def test_five_rotations_and_one_rotation_are_the_same_literal():
    assert DihedralKind((5, False)) == r
