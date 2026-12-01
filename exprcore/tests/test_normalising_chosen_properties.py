from itertools import combinations

import pytest

from exprcore.normalising import normalise
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, log

x, y, z = (NumberKind(name) for name in "xyz")
x_is_not_zero = lambda condition: condition == Ne(x, 0)
PROPERTY_NAMES = ["is_associative", "is_commutative", "identity_element", "absorbing_element", "repetition"]
EVERY_SUBSET = [list(subset) for size in range(6) for subset in combinations(PROPERTY_NAMES, size)]


def test_only_the_properties_given_are_applied():
    assert normalise(Add(y, x, x, 0), only_properties=["is_associative", "identity_element"]) == Add(y, x, x)


def test_the_properties_left_out_are_not_applied():
    assert normalise(Add(y, x, x, 0), without_properties=["repetition"]) == Add(x, x, y)


def test_a_function_left_out_is_not_evaluated():
    assert normalise(Add(x, Pow(2, 3)), without_functions=[Pow]) == Add(Pow(2, 3), x)


def test_the_arguments_of_a_function_left_out_are_still_normalised():
    assert normalise(Pow(Add(1, 2), x), without_functions=[Pow]) == Pow(3, x)


def test_a_function_not_among_only_functions_is_neither_combined_nor_evaluated():
    assert normalise(Add(Mul(2, 3), Mul(x, 1), 1), only_functions=[Add]) == Add(1, Mul(2, 3), Mul(x, 1))


def test_both_axes_filter_together():
    e = Add(y, Add(x, 1), 2, Mul(1, x))
    assert normalise(e, only_functions=[Add], without_properties=["is_commutative"]) == Add(y, x, 3, x)


def test_without_is_commutative_the_arguments_keep_their_order():
    assert normalise(Add(y, x), without_properties=["is_commutative"]) == Add(y, x)


def test_without_is_commutative_copies_combine_only_between_neighbours():
    assert normalise(Add(x, y, x), without_properties=["is_commutative"]) == Add(x, y, x)


def test_without_is_commutative_neighbouring_copies_combine():
    assert normalise(Add(x, x, y), without_properties=["is_commutative"]) == Add(Mul(2, x), y)


def test_without_is_commutative_only_neighbouring_literals_fold():
    assert normalise(Add(1, x, 2, 3), without_properties=["is_commutative"]) == Add(1, x, 5)


def test_without_is_associative_nested_calls_are_not_spliced():
    assert normalise(Add(x, Add(y, z)), without_properties=["is_associative"]) == Add(x, Add(y, z))


def test_without_is_associative_literals_are_not_folded():
    assert normalise(Add(x, 1, 2), without_properties=["is_associative"]) == Add(1, 2, x)


def test_a_property_narrowed_to_some_functions_applies_to_those_only():
    e = Add(Mul(y, y), Add(x, x))
    assert normalise(e, only_properties=[("repetition", Add)]) == Add(Mul(y, y), Mul(2, x))


def test_a_property_left_out_for_some_functions_applies_to_the_others():
    e = Add(x, x, Mul(y, y))
    assert normalise(e, without_properties=[("repetition", Add)]) == Add(x, x, Pow(y, 2))


def test_a_function_narrowed_to_one_property_applies_that_property_only():
    e = Add(Mul(x, 1), Mul(y, 0))
    assert normalise(e, only_functions=[(Mul, "absorbing_element")]) == Add(Mul(x, 1), 0)


def test_a_function_narrowed_to_one_property_is_still_evaluated():
    assert normalise(Mul(2, 3), only_functions=[(Mul, "absorbing_element")]) == NumberKind(6)


def test_a_function_left_out_for_one_property_keeps_the_others():
    assert normalise(Mul(x, 1, 0), without_functions=[(Mul, "absorbing_element"), (Add, "repetition")]) == Mul(0, x)
    assert normalise(Mul(x, 1, 0), without_functions=[(Mul, "absorbing_element")]) == NumberKind(0)


def test_a_condition_given_to_ask_is_normalised_with_every_property():
    e = Mul(0, log(Add(x, 0)))
    assert normalise(e, x_is_not_zero, without_properties=["identity_element"]) == NumberKind(0)


def test_no_choice_is_every_property():
    e = Add(y, x, x, 0, Mul(z, 0))
    assert normalise(e, only_properties=PROPERTY_NAMES) == normalise(e) == Add(y, Mul(2, x))


def test_an_unknown_property_name_is_refused_listing_the_names():
    with pytest.raises(ValueError, match=r"^'commutative' is not a property: the properties are is_associative, "):
        normalise(x, only_properties=["commutative"])


def test_an_unknown_property_name_in_a_function_item_is_refused():
    with pytest.raises(ValueError, match=r"^'zero' is not a property"):
        normalise(x, without_functions=[(Mul, "zero")])


def test_only_and_without_properties_together_are_refused():
    with pytest.raises(ValueError, match=r"^give only_properties or without_properties, not both$"):
        normalise(x, only_properties=["repetition"], without_properties=["is_commutative"])


def test_only_and_without_functions_together_are_refused():
    with pytest.raises(ValueError, match=r"^give only_functions or without_functions, not both$"):
        normalise(x, only_functions=[Add], without_functions=[Mul])


def test_a_property_narrowed_to_a_function_that_does_not_declare_it_is_refused():
    with pytest.raises(ValueError, match=r"^Add does not declare absorbing_element$"):
        normalise(x, only_properties=[("absorbing_element", Add)])


def test_a_function_narrowed_to_a_property_it_does_not_declare_is_refused():
    with pytest.raises(ValueError, match=r"^Pow does not declare repetition$"):
        normalise(x, without_functions=[(Pow, "repetition")])


def at(e, values):
    if e.is_atom:
        return values.get(e, e)
    return e.head(*(at(arg, values) for arg in e.args))


FIXED = [
    Add(y, Add(x, 1), 2, Mul(x, 3), x, 0),
    Mul(2, Mul(x, x), 0, y, Pow(x, -1), 3, x),
    Add(Mul(2, 3, y), Mul(2, 3, y), Mul(3, 4, y), Add(1, -1)),
    Mul(Add(x, x), Add(x, Mul(-1, x)), 1, Mul(y, 1, y)),
]
VALUES = {x: NumberKind(3), y: NumberKind(-2), z: NumberKind(5)}


@pytest.mark.parametrize("names", EVERY_SUBSET, ids=lambda names: "+".join(names) or "none")
def test_every_subset_of_properties_keeps_the_value_and_normalising_twice_changes_nothing(names):
    for e in FIXED:
        once = normalise(e, only_properties=names)
        assert normalise(once, only_properties=names) == once
        assert normalise(at(once, VALUES)) == normalise(at(e, VALUES))


def test_copies_that_cancel_without_an_identity_element_are_evaluated_as_no_arguments():
    assert normalise(Add(x, Mul(-1, x)), only_properties=["repetition"]) == NumberKind(0)
