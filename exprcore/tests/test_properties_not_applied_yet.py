import inspect

import pytest

from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Many, declare_constant, declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore_logic import Not
from exprcore_matrices import MatAdd, Matrix, Transpose
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, Rational

x, y, p = NumberKind("x"), NumberKind("y"), BoolKind("p")
a, b, n = NumberKind("a"), NumberKind("b"), NumberKind("n")
A, B = Matrix("A"), Matrix("B")

APPLIED = ["is_associative", "is_commutative", "is_idempotent", "identity_element", "absorbing_element", "repetition"]
NOT_APPLIED_YET = [
    "inverse", "copies_that_make_the_identity", "applied_twice", "applied_twice_when", "applied_to_each",
    "applied_to_each_when",
]
PLANNED_FORMS = {
    "inverse": Pow(x, -1),
    "copies_that_make_the_identity": 4,
    "applied_twice": {Pow(Pow(x, a), b): Pow(x, Mul(a, b))},
    "applied_twice_when": Ne(b, 0),
    "applied_to_each": {Pow(Mul(x, y), n): Mul(Pow(x, n), Pow(y, n))},
    "applied_to_each_when": Ne(n, 0),
}

Turn = declare_kind("Turn")
v = Turn("v")


def not_applied_yet(raises=AssertionError):
    return pytest.mark.xfail(strict=True, raises=raises, reason="the property is not applied yet")


def rotate(name):
    return declare_function(name, v, NumberKind("angle"), returns=Turn, domain=true)


def power(name):
    return declare_function(name, NumberKind, NumberKind, returns=NumberKind, domain=true)


def test_the_parameters_of_declare_properties():
    parameters = inspect.signature(declare_properties).parameters
    assert list(parameters) == [
        "F", "is_associative", "is_commutative", "is_idempotent", "identity_element", "absorbing_element",
        "repetition", "inverse", "copies_that_make_the_identity", "applied_twice", "applied_twice_when",
        "applied_to_each", "applied_to_each_when",
    ]
    assert sorted(parameters) == sorted(["F", *APPLIED, *NOT_APPLIED_YET]) == sorted(["F", *APPLIED, *PLANNED_FORMS])
    assert all(parameters[name].kind is inspect.Parameter.KEYWORD_ONLY for name in APPLIED + NOT_APPLIED_YET)
    assert [parameters[name].default for name in APPLIED] == [False, False, False, None, None, None]
    assert all(parameters[name].default is None for name in NOT_APPLIED_YET)


@pytest.mark.parametrize("name", ["identity_at", "absorbing_at", "inverse_function"])
def test_a_removed_parameter_is_not_accepted(name):
    Removed = declare_function(f"Removed_{name}", Many(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(TypeError, match=f"unexpected keyword argument '{name}'"):
        declare_properties(Removed, **{name: None})


@pytest.mark.parametrize("name", NOT_APPLIED_YET)
def test_a_property_that_is_not_applied_yet_is_refused_and_nothing_is_recorded(name):
    Refused = declare_function(f"Refused_{name}", Many(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(NotImplementedError, match=f"^{name} is not applied yet$"):
        declare_properties(Refused, is_commutative=True, **{name: PLANNED_FORMS[name]})
    assert dict(Refused.properties) == {}
    declare_properties(Refused, is_commutative=True)
    assert dict(Refused.properties) == {"is_commutative": True}


@pytest.mark.parametrize("name, position", [
    ("identity_element", lambda F: F(x, 1)),
    ("identity_element", lambda F: F(1, x)),
    ("absorbing_element", lambda F: F(1, x)),
    ("absorbing_element", lambda F: F(x, 0)),
])
def test_an_element_at_one_position_is_refused_and_nothing_is_recorded(name, position):
    Refused = power(f"RefusedAtOnePosition{len(_declared)}")
    _declared.append(Refused)
    with pytest.raises(NotImplementedError, match=f"^{name} at one position is not applied yet$"):
        declare_properties(Refused, **{name: position(Refused)})
    assert dict(Refused.properties) == {}
    declare_properties(Refused, **{name: 1})
    assert dict(Refused.properties) == {name: NumberKind(1)}


_declared = []


def test_an_element_that_is_not_one_symbol_among_fixed_values_is_the_element_itself():
    Plain = power("PlainWithElements")
    declare_properties(Plain, identity_element=Plain(1, 2), absorbing_element=Pow(x, 1))
    assert dict(Plain.properties) == {"identity_element": Plain(1, 2), "absorbing_element": Pow(x, 1)}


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
def test_an_identity_element_at_one_position_is_removed_there_only():
    Rotate = rotate("RotateWithIdentityAtOnePosition")
    declare_properties(Rotate, identity_element=Rotate(v, 0))
    assert normalise(Rotate(v, 0)) == v


@not_applied_yet(NotImplementedError)
def test_an_identity_element_at_one_position_stays_at_the_other():
    Power = power("PowerWithIdentityAtOnePosition")
    declare_properties(Power, identity_element=Power(x, 1))
    assert normalise(Power(y, 1)) == y
    assert normalise(Power(1, y)) == Power(1, y)


@not_applied_yet(NotImplementedError)
def test_an_absorbing_element_at_one_position_is_the_result_there_only():
    Power = power("PowerWithAbsorbingAtOnePosition")
    declare_properties(Power, absorbing_element=Power(1, x))
    assert normalise(Power(1, y)) == NumberKind(1)
    assert normalise(Power(y, 1)) == Power(y, 1)


@not_applied_yet()
def test_one_to_any_power_is_one():
    assert normalise(Pow(1, x)) == NumberKind(1)


@not_applied_yet(NotImplementedError)
def test_applied_twice_with_the_amounts_added():
    Rotate = rotate("RotateAppliedTwice")
    declare_properties(Rotate, applied_twice={Rotate(Rotate(v, a), b): Rotate(v, Add(a, b))})
    assert normalise(Rotate(Rotate(v, 1), 2)) == Rotate(v, 3)


@not_applied_yet(NotImplementedError)
def test_applied_twice_where_its_condition_holds():
    Power = power("PowerAppliedTwice")
    declare_properties(
        Power, applied_twice={Power(Power(x, a), b): Power(x, Mul(a, b))}, applied_twice_when=Ne(b, 0),
    )
    assert normalise(Power(Power(y, 3), 2)) == Power(y, 6)
    assert normalise(Power(Power(y, 3), 0)) == Power(Power(y, 3), 0)


@not_applied_yet()
def test_applied_twice_where_the_second_exponent_is_an_integer():
    assert normalise(Pow(Pow(x, 3), -1)) == Pow(x, -3)


def test_applied_twice_does_not_hold_for_a_second_exponent_that_is_not_an_integer():
    assert normalise(Pow(Pow(x, 2), Rational(1, 2))) == Pow(Pow(x, 2), Rational(1, 2))


@not_applied_yet(NotImplementedError)
def test_a_function_of_one_argument_applied_twice_is_declared_with_both_sides():
    Flip = declare_function("FlipAppliedTwice", BoolKind, returns=BoolKind, domain=true)
    declare_properties(Flip, applied_twice={Flip(Flip(p)): p})
    assert normalise(Flip(Flip(p))) == p


@not_applied_yet()
def test_a_function_of_one_argument_applied_twice():
    assert normalise(Not(Not(p))) == p


@not_applied_yet(NotImplementedError)
def test_applied_to_each_where_its_condition_holds():
    Power = power("PowerAppliedToEach")
    declare_properties(
        Power, applied_to_each={Power(Mul(x, y), n): Mul(Power(x, n), Power(y, n))}, applied_to_each_when=Ne(n, 0),
    )
    assert normalise(Power(Mul(a, b), 3)) == Mul(Power(a, 3), Power(b, 3))
    assert normalise(Power(Mul(a, b), 0)) == Power(Mul(a, b), 0)


@not_applied_yet()
def test_a_power_is_applied_to_each_factor():
    assert normalise(Pow(Mul(x, y), -1)) == Mul(Pow(x, -1), Pow(y, -1))


def test_a_power_that_is_not_an_integer_is_not_applied_to_each_factor():
    assert normalise(Pow(Mul(x, y), Rational(1, 2))) == Pow(Mul(x, y), Rational(1, 2))


@not_applied_yet(NotImplementedError)
def test_a_function_of_one_argument_applied_to_each_is_declared_with_both_sides():
    Flipped = declare_function("FlippedAppliedToEach", Matrix, returns=Matrix, domain=true)
    declare_properties(Flipped, applied_to_each={Flipped(MatAdd(A, B)): MatAdd(Flipped(A), Flipped(B))})
    assert normalise(Flipped(MatAdd(A, B))) == MatAdd(Flipped(A), Flipped(B))


@not_applied_yet()
def test_a_function_of_one_argument_is_applied_to_each_term():
    assert normalise(Transpose(MatAdd(A, B))) == MatAdd(Transpose(A), Transpose(B))


def dihedral(name, **properties):
    Element = declare_kind(f"Element{name}")
    identity = declare_constant(f"identity{name}", Element)
    Compose = declare_function(f"Compose{name}", Many(Element), returns=Element, domain=true)
    Inverse = declare_function(f"Inverse{name}", Element, returns=Element, domain=true)
    g, h = Element("g"), Element("h")
    declare_properties(Compose, is_associative=True, identity_element=identity, inverse=Inverse(g), **properties)
    return Compose, Inverse, identity, g, h


@not_applied_yet(NotImplementedError)
def test_an_argument_beside_its_inverse_is_the_identity_element():
    Compose, Inverse, identity, g, h = dihedral("WithInverse")
    assert normalise(Compose(h, g, Inverse(g))) == h
    assert normalise(Compose(g, Inverse(g))) == identity


@not_applied_yet(NotImplementedError)
def test_the_copies_that_make_the_identity_are_removed():
    Compose, Inverse, identity, g, h = dihedral("OfOrderFour", copies_that_make_the_identity=4)
    assert normalise(Compose(g, g, g, g, h)) == h
    assert normalise(Compose(g, g, g)) == Inverse(g)
