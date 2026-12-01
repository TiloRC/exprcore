import inspect

import pytest

from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Lambda, Many, declare_constant, declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore_logic import Not
from exprcore_matrices import MatAdd, Matrix, Transpose
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, Rational

x, y, p = NumberKind("x"), NumberKind("y"), BoolKind("p")
A, B = Matrix("A"), Matrix("B")
base, first, second, amount = (NumberKind(name) for name in ("base", "first", "second", "amount"))

APPLIED = ["is_associative", "is_commutative", "identity_element", "absorbing_element", "repetition"]
NOT_APPLIED_YET = [
    "identity_at", "absorbing_at", "applied_twice", "applied_twice_when", "applied_to_each",
    "applied_to_each_when", "inverse_function", "copies_that_make_the_identity",
]

Turn = declare_kind("Turn")
v = Turn("v")


def not_applied_yet(raises=AssertionError):
    return pytest.mark.xfail(strict=True, raises=raises, reason="the property is not applied yet")


def rotate(name):
    return declare_function(name, v, NumberKind("angle"), returns=Turn, domain=true)


def test_the_parameters_of_declare_properties():
    parameters = inspect.signature(declare_properties).parameters
    assert list(parameters) == ["F", *APPLIED, *NOT_APPLIED_YET]
    assert all(parameters[name].kind is inspect.Parameter.KEYWORD_ONLY for name in APPLIED + NOT_APPLIED_YET)
    assert [parameters[name].default for name in APPLIED] == [False, False, None, None, None]
    assert all(parameters[name].default is None for name in NOT_APPLIED_YET)


@pytest.mark.parametrize("name", NOT_APPLIED_YET)
def test_a_property_that_is_not_applied_yet_is_refused_and_nothing_is_recorded(name):
    Refused = declare_function(f"Refused_{name}", Many(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(NotImplementedError, match=f"^{name} is not applied yet$"):
        declare_properties(Refused, is_commutative=True, **{name: 4})
    assert dict(Refused.properties) == {}
    declare_properties(Refused, is_commutative=True)
    assert dict(Refused.properties) == {"is_commutative": True}


def test_none_for_a_property_that_is_not_applied_yet_is_accepted():
    Plain = declare_function("PlainWithNone", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(Plain, **{name: None for name in NOT_APPLIED_YET})
    assert dict(Plain.properties) == {}


@not_applied_yet()
def test_one_written_copy_is_the_base():
    assert normalise(Pow(x, 1)) == x


@not_applied_yet()
def test_no_written_copies_are_the_identity_element_where_the_base_has_a_value():
    assert normalise(Pow(x, 0), lambda condition: condition == Ne(x, 0)) == NumberKind(1)


def test_no_written_copies_stay_where_the_base_may_have_no_value():
    assert normalise(Pow(x, 0)) == Pow(x, 0)


@not_applied_yet(NotImplementedError)
def test_identity_at_removes_a_value_at_its_position():
    Rotate = rotate("RotateWithIdentityAt")
    declare_properties(Rotate, identity_at={Rotate(v, 0): v})
    assert normalise(Rotate(v, 0)) == v


@not_applied_yet()
def test_absorbing_at_decides_the_result_at_its_position():
    assert normalise(Pow(1, x)) == NumberKind(1)


@not_applied_yet(NotImplementedError)
def test_applied_twice_with_the_amounts_added():
    Rotate = rotate("RotateAppliedTwice")
    declare_properties(Rotate, applied_twice=Lambda((v, first, second), Rotate(v, Add(first, second))))
    assert normalise(Rotate(Rotate(v, 1), 2)) == Rotate(v, 3)


@not_applied_yet()
def test_applied_twice_where_the_second_exponent_is_an_integer():
    assert normalise(Pow(Pow(x, 3), -1)) == Pow(x, -3)


def test_applied_twice_does_not_hold_for_a_second_exponent_that_is_not_an_integer():
    assert normalise(Pow(Pow(x, 2), Rational(1, 2))) == Pow(Pow(x, 2), Rational(1, 2))


@not_applied_yet()
def test_a_function_of_one_argument_applied_twice():
    assert normalise(Not(Not(p))) == p


@not_applied_yet()
def test_a_power_is_applied_to_each_factor():
    assert normalise(Pow(Mul(x, y), -1)) == Mul(Pow(x, -1), Pow(y, -1))


def test_a_power_that_is_not_an_integer_is_not_applied_to_each_factor():
    assert normalise(Pow(Mul(x, y), Rational(1, 2))) == Pow(Mul(x, y), Rational(1, 2))


@not_applied_yet()
def test_a_function_of_one_argument_is_applied_to_each_term():
    assert normalise(Transpose(MatAdd(A, B))) == MatAdd(Transpose(A), Transpose(B))


def dihedral(name, **properties):
    Element = declare_kind(f"Element{name}")
    identity = declare_constant(f"identity{name}", Element)
    Compose = declare_function(f"Compose{name}", Many(Element), returns=Element, domain=true)
    Inverse = declare_function(f"Inverse{name}", Element, returns=Element, domain=true)
    given = {key: Inverse if value == "Inverse" else value for key, value in properties.items()}
    declare_properties(Compose, is_associative=True, identity_element=identity, **given)
    return Compose, Inverse, identity, Element("g"), Element("h")


@not_applied_yet(NotImplementedError)
def test_an_argument_beside_its_inverse_is_the_identity_element():
    Compose, Inverse, identity, g, h = dihedral("WithInverse", inverse_function="Inverse")
    assert normalise(Compose(h, g, Inverse(g))) == h
    assert normalise(Compose(g, Inverse(g))) == identity


@not_applied_yet(NotImplementedError)
def test_the_copies_that_make_the_identity_are_removed():
    Compose, Inverse, identity, g, h = dihedral("OfOrderFour", inverse_function="Inverse", copies_that_make_the_identity=4)
    assert normalise(Compose(g, g, g, g, h)) == h
    assert normalise(Compose(g, g, g)) == Inverse(g)
