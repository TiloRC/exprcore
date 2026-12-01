import pytest

from exprcore_numbers import IsInteger, Lambda, Mul, NumberKind, Pow


def test_a_declared_flag_is_read_from_properties():
    assert Mul.properties.is_commutative is True


def test_a_declared_element_is_read_from_properties():
    assert Mul.properties.identity_element == NumberKind(1)


def test_a_flag_nobody_declared_is_false():
    assert Pow.properties.is_commutative is False


def test_an_element_nobody_declared_is_none():
    assert Pow.properties.identity_element is None


def test_iterating_lists_what_was_declared_in_the_order_declared():
    count, factor = NumberKind("count"), NumberKind("factor")
    assert list(Mul.properties) == [
        ("is_associative", True),
        ("is_commutative", True),
        ("identity_element", NumberKind(1)),
        ("absorbing_element", NumberKind(0)),
        ("repetition", Lambda((count, factor), Pow(factor, count))),
        ("regrouping", Lambda(count, IsInteger(count))),
    ]


def test_iterating_lists_nothing_where_nothing_was_declared():
    assert list(Pow.properties) == []


def test_an_unknown_property_is_an_attribute_error_that_names_it():
    with pytest.raises(AttributeError, match="is_comutative is not a property"):
        Mul.properties.is_comutative


def test_a_flag_is_not_an_attribute_of_the_function():
    with pytest.raises(AttributeError, match="'Expr' object has no attribute 'is_commutative'"):
        Mul.is_commutative


def test_an_element_is_not_an_attribute_of_the_function():
    with pytest.raises(AttributeError, match="'Expr' object has no attribute 'identity_element'"):
        Mul.identity_element


def test_properties_have_no_item_access():
    with pytest.raises(TypeError, match="not subscriptable"):
        Mul.properties["is_commutative"]


def test_a_property_cannot_be_assigned():
    with pytest.raises(AttributeError):
        Mul.properties.is_commutative = False


def test_properties_cannot_be_replaced():
    with pytest.raises(AttributeError):
        Mul.properties = {}


def test_repr_shows_the_declared_properties():
    assert repr(Mul.properties) == (
        "Properties(is_associative=True, is_commutative=True, "
        "identity_element=1, absorbing_element=0, repetition=Lambda(count, factor, Pow(factor, count)), "
        "regrouping=Lambda(count, IsInteger(count)))"
    )


def test_repr_where_nothing_was_declared():
    assert repr(Pow.properties) == "Properties()"


def test_an_expression_that_is_not_a_function_has_no_properties():
    with pytest.raises(AttributeError, match="'Expr' object has no attribute 'properties'"):
        NumberKind("x").properties
