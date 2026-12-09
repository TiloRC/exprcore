import inspect

import pytest

from exprcore.assumptions import declare_function, true
from exprcore.core import Many, symbols
from exprcore.normalising import declare_properties
from exprcore_numbers import Mul, Ne, NumberKind, Pow
from exprcore.core import literal_constant

x, y = symbols("x y", NumberKind)
a, b, n = symbols("a b n", NumberKind)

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
    assert dict(Refused.properties) == {name: literal_constant(1, NumberKind)}


_declared = []


def test_an_element_that_is_not_one_symbol_among_fixed_values_is_the_element_itself():
    Plain = power("PlainWithElements")
    declare_properties(Plain, identity_element=Plain(1, 2), absorbing_element=Pow(x, 1))
    assert dict(Plain.properties) == {"identity_element": Plain(1, 2), "absorbing_element": Pow(x, 1)}


def test_none_for_a_property_that_is_not_applied_yet_is_accepted():
    Plain = declare_function("PlainWithNone", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(Plain, **{name: None for name in NOT_APPLIED_YET})
    assert dict(Plain.properties) == {}
