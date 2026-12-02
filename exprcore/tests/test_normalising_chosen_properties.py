from itertools import combinations

import pytest

from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Add, Lt, Mul, Ne, NumberKind, Pow, log

x, y, z = (NumberKind(name) for name in "xyz")
x_is_not_zero = lambda condition: condition == Ne(x, 0)
PROPERTY_NAMES = ["is_associative", "is_commutative", "identity_element", "absorbing_element", "repetition"]
EVERY_SUBSET = [list(subset) for size in range(7) for subset in combinations([*PROPERTY_NAMES, "evaluate"], size)]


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
    assert normalise(e, only_functions=[Add], without_properties=["is_commutative"]) == Add(y, x, 3, Mul(1, x))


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


def test_a_function_narrowed_to_one_property_is_not_evaluated():
    assert normalise(Mul(2, 3), only_functions=[(Mul, "absorbing_element")]) == Mul(2, 3)


def test_a_function_narrowed_to_one_property_and_evaluate_is_evaluated():
    assert normalise(Mul(2, 3), only_functions=[(Mul, "absorbing_element", "evaluate")]) == NumberKind(6)


def test_a_function_left_out_for_one_property_keeps_the_others():
    assert normalise(Mul(x, 1, 0), without_functions=[(Mul, "absorbing_element")]) == Mul(0, x)


def test_a_condition_given_to_ask_is_normalised_with_every_property():
    e = Mul(0, log(Add(x, 0)))
    assert normalise(e, x_is_not_zero, without_properties=["identity_element"]) == NumberKind(0)


def test_no_choice_is_every_property():
    e = Add(y, x, x, 0, Mul(z, 0))
    assert normalise(e, only_properties=[*PROPERTY_NAMES, "evaluate"]) == normalise(e) == Add(y, Mul(2, x))


def test_an_unknown_property_name_is_refused_listing_the_names():
    names = "is_associative, is_commutative, identity_element, absorbing_element, repetition, evaluate"
    with pytest.raises(ValueError, match=rf"^'commutative' is not a property or evaluate: the names are {names}$"):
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
    assert normalise(Add(x, Mul(-1, x)), only_properties=["repetition", "evaluate"]) == NumberKind(0)


def test_copies_that_cancel_without_an_identity_element_or_evaluate_leave_no_arguments():
    assert normalise(Add(x, Mul(-1, x)), only_properties=["repetition"]) == Add()


MIXED = Add(y, Mul(2, 3), x, 1, 2, x)


def test_no_choice_evaluates_every_function():
    assert normalise(MIXED) == Add(9, y, Mul(2, x))


def test_without_evaluate_no_function_is_evaluated():
    assert normalise(MIXED, without_properties=["evaluate"]) == Add(1, 2, Mul(2, 3), y, Mul(2, x))


def test_without_evaluate_a_node_whose_arguments_are_all_literals_is_kept():
    assert normalise(Lt(Pow(2, 3), 9), without_properties=["evaluate"]) == Lt(Pow(2, 3), 9)


def test_without_the_evaluate_of_one_function_its_properties_still_apply():
    e = Add(Mul(3, 2, 1), Mul(x, 1), 1, 2)
    assert normalise(e, without_properties=[("evaluate", Mul)]) == Add(3, Mul(2, 3), x)


def test_a_function_left_out_for_evaluate_keeps_its_properties():
    e = Add(Mul(3, 2, 1), Mul(x, 1), 1, 2)
    assert normalise(e, without_functions=[(Mul, "evaluate")]) == Add(3, Mul(2, 3), x)


def test_the_two_ways_to_leave_out_the_evaluate_of_one_function_agree():
    by_property = normalise(MIXED, without_properties=[("evaluate", Mul)])
    assert by_property == normalise(MIXED, without_functions=[(Mul, "evaluate")]) == Add(3, Mul(2, 3), y, Mul(2, x))


def test_without_the_evaluate_of_the_outer_function_its_literals_are_not_folded():
    assert normalise(MIXED, without_properties=[("evaluate", Add)]) == Add(1, 2, 6, y, Mul(2, x))


def test_a_bare_function_left_out_loses_its_properties_and_its_evaluate():
    e = Add(Mul(3, 2, 1), Mul(x, 1), 1, 2)
    assert normalise(e, without_functions=[Mul]) == Add(3, Mul(3, 2, 1), Mul(x, 1))


def test_evaluate_among_only_properties_evaluates_and_folds_where_is_associative_is_applied():
    assert normalise(MIXED, only_properties=["is_associative", "evaluate"]) == Add(y, 6, x, 3, x)


def test_only_properties_without_evaluate_evaluates_nothing():
    assert normalise(MIXED, only_properties=["is_associative"]) == MIXED
    assert normalise(Add(x, Add(1, 2), Mul(2, 3)), only_properties=["is_associative"]) == Add(x, 1, 2, Mul(2, 3))


def test_only_properties_empty_applies_nothing():
    assert normalise(MIXED, only_properties=[]) == MIXED
    assert normalise(Add(Mul(2, 3), Add(1, 2)), only_properties=[]) == Add(Mul(2, 3), Add(1, 2))


def test_only_evaluate_evaluates_nodes_of_literals_and_folds_nothing_beside_other_arguments():
    assert normalise(MIXED, only_properties=["evaluate"]) == Add(y, 6, x, 1, 2, x)


def test_only_evaluate_narrowed_to_one_function_evaluates_that_function_only():
    e = Add(Mul(2, 3), Pow(2, 3))
    assert normalise(e, only_properties=[("evaluate", Mul)]) == Add(6, Pow(2, 3))


def test_a_function_narrowed_to_evaluate_has_none_of_its_properties_applied():
    e = Add(y, Add(1, 2), Mul(2, 3), x, 0)
    assert normalise(e, only_functions=[(Add, "evaluate")]) == Add(y, 3, Mul(2, 3), x, 0)


def test_a_function_narrowed_to_a_property_without_evaluate_is_not_evaluated():
    e = Add(y, Add(1, 2), x)
    assert normalise(e, only_functions=[(Add, "is_commutative")]) == Add(Add(1, 2), x, y)


def test_a_bare_function_among_only_functions_has_its_properties_and_its_evaluate():
    assert normalise(MIXED, only_functions=[Add]) == Add(3, Mul(2, 3), y, Mul(2, x))


def test_evaluate_left_out_on_one_axis_is_left_out_whatever_the_other_axis_says():
    assert normalise(MIXED, only_functions=[Add], without_properties=["evaluate"]) == Add(1, 2, Mul(2, 3), y, Mul(2, x))
    assert normalise(MIXED, only_properties=["evaluate"], without_functions=[Mul]) == MIXED


def test_like_terms_are_collected_without_evaluate():
    assert normalise(2 * x + 3 * x, without_properties=["evaluate"]) == Mul(5, x)


def test_literals_are_not_collected_as_like_terms_without_evaluate():
    e = Add(Mul(2, x), 1, Mul(3, x), 1)
    assert normalise(e, without_properties=["evaluate"]) == Add(1, 1, Mul(5, x))


def test_a_condition_given_to_ask_is_normalised_with_evaluate():
    e = Mul(0, log(Add(x, Mul(1, 1))))
    x_plus_one_is_not_zero = lambda condition: condition == Ne(Add(1, x), 0)
    assert normalise(e, x_plus_one_is_not_zero, without_properties=["evaluate", "identity_element"]) == NumberKind(0)
    assert normalise(e, without_properties=["evaluate", "identity_element"]) == Mul(0, log(Add(Mul(1, 1), x)))


def test_evaluate_is_not_among_the_properties_of_a_function():
    assert [name for name, _ in Add.properties] == ["is_associative", "is_commutative", "identity_element", "repetition"]
    with pytest.raises(AttributeError, match=r"^evaluate is not a property$"):
        Add.properties.evaluate


def test_declare_properties_refuses_evaluate():
    Plain = declare_function("ChosenPlain", Many(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(TypeError, match="unexpected keyword argument 'evaluate'"):
        declare_properties(Plain, evaluate=True)


def test_evaluate_narrowed_to_a_function_declared_without_it_is_refused():
    with pytest.raises(ValueError, match=r"^log does not declare evaluate$"):
        normalise(x, without_properties=[("evaluate", log)])
    with pytest.raises(ValueError, match=r"^log does not declare evaluate$"):
        normalise(x, only_properties=[("evaluate", Add, log)])


def test_a_function_narrowed_to_evaluate_that_it_does_not_declare_is_refused():
    with pytest.raises(ValueError, match=r"^log does not declare evaluate$"):
        normalise(x, without_functions=[(log, "evaluate")])
    with pytest.raises(ValueError, match=r"^log does not declare evaluate$"):
        normalise(x, only_functions=[(log, "evaluate")])


def largest_literal(*literals):
    return NumberKind(max(literal.value for literal in literals))


def digits_in_a_row(*literals):
    return NumberKind(int("".join(str(literal.value) for literal in literals)))


Largest = declare_function("ChosenLargest", Many(NumberKind), returns=NumberKind, domain=true, evaluate=largest_literal)
declare_properties(Largest, is_associative=True, is_commutative=True)
Digits = declare_function("ChosenDigits", Many(NumberKind), returns=NumberKind, domain=true, evaluate=digits_in_a_row)
declare_properties(Digits, is_associative=True)
LARGEST = Largest(x, 3, Largest(5, y), Largest(1, 2))
DIGITS = Digits(1, 2, x, Digits(3, 4), Add(1, 1), 5)


def test_a_declared_function_is_evaluated_with_its_own_evaluate():
    assert normalise(LARGEST) == Largest(5, x, y)


@pytest.mark.parametrize("choice", [
    {"without_properties": ["evaluate"]},
    {"without_properties": [("evaluate", Largest)]},
    {"without_functions": [(Largest, "evaluate")]},
])
def test_the_evaluate_of_a_declared_function_can_be_left_out(choice):
    assert normalise(LARGEST, **choice) == Largest(1, 2, 3, 5, x, y)


def test_only_the_evaluate_of_a_declared_function_evaluates_its_nodes_of_literals():
    assert normalise(LARGEST, only_functions=[(Largest, "evaluate")]) == Largest(x, 3, Largest(5, y), 2)


def test_the_evaluate_and_is_associative_of_a_declared_function_fold_neighbouring_literals():
    choice = [(Largest, "evaluate", "is_associative")]
    assert normalise(LARGEST, only_functions=choice) == Largest(x, 5, y, 2)


def test_a_function_that_does_not_commute_folds_each_run_of_literals():
    assert normalise(DIGITS) == Digits(12, x, 3425)


def test_without_its_evaluate_a_function_that_does_not_commute_keeps_each_run_of_literals():
    assert normalise(DIGITS, without_properties=[("evaluate", Digits)]) == Digits(1, 2, x, 3, 4, 2, 5)
    assert normalise(DIGITS, without_properties=["evaluate"]) == Digits(1, 2, x, 3, 4, Add(1, 1), 5)


def test_with_evaluate_and_without_is_associative_runs_of_literals_are_not_folded():
    assert normalise(DIGITS, only_properties=["evaluate"]) == Digits(1, 2, x, 34, 2, 5)
    assert normalise(DIGITS, only_properties=["evaluate", "is_associative"]) == Digits(12, x, 3425)


CHOICES = [
    {},
    {"only_properties": []},
    {"only_properties": ["evaluate"]},
    {"only_properties": ["is_associative", "evaluate"]},
    {"only_properties": ["is_associative", "repetition", ("evaluate", Mul)]},
    {"without_properties": ["evaluate"]},
    {"without_properties": [("evaluate", Mul)]},
    {"without_properties": [("evaluate", Add), "is_commutative"]},
    {"without_functions": [(Mul, "evaluate")]},
    {"without_functions": [(Add, "evaluate"), (Mul, "repetition")]},
    {"only_functions": [(Add, "evaluate")]},
    {"only_functions": [(Add, "is_commutative"), Mul]},
    {"only_functions": [Add], "without_properties": ["evaluate"]},
]


@pytest.mark.parametrize("choice", CHOICES, ids=repr)
def test_normalising_twice_with_the_same_choice_changes_nothing(choice):
    for e in [*FIXED, MIXED, LARGEST, DIGITS, Add(Mul(2, 3), Mul(2, 3), 2, 2, Mul(), Add())]:
        once = normalise(e, **choice)
        assert normalise(once, **choice) == once


def test_copies_written_beside_literals_that_are_not_evaluated_are_combined_again():
    e = Add(Mul(2, 3, y), Mul(2, 3, y), Mul(3, 4, y))
    assert normalise(e, without_properties=["evaluate"]) == Mul(4, 6, y)


def test_a_function_applied_to_nothing_and_not_evaluated_is_one_copy_of_itself():
    assert normalise(Add(x, Mul()), without_functions=[Mul]) == Add(Mul(), x)
    assert normalise(Add(Mul(), Mul()), without_functions=[Mul]) == Mul(2, Mul())
