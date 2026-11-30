import subprocess
import sys

import pytest

from exprcore_numbers import Add, Lambda, Many, Mul, NumberKind, Pow, declare_function, exp, log, pi
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.calculus import Derivative, NumberFunction
from exprcore.logic import true
from exprcore.properties import (
    declare_properties,
    declare_property,
    property_rules,
)
from exprcore_numbers.relational import Ne
from exprcore.rules import is_flat, is_unordered, rule

a = NumberKind("a")


def test_the_rules_are_those_before_properties():
    before = [
        rule(a + 0, a, name="add_identity"),
        rule(a + a, 2 * a, name="add_self"),
        rule(a - a, 0, name="add_inverse"),
        rule(a * 1, a, name="mul_identity"),
        rule(a * 0, 0, name="mul_absorbing"),
        rule(a / a, 1, when=Ne(a, 0), name="mul_inverse"),
        rule(a ** 1, a, name="pow_one"),
        rule(a ** 0, 1, when=Ne(a, 0), name="pow_zero"),
        rule(exp(log(a)), a, when=Ne(a, 0), name="exp_log"),
    ]
    assert [repr(r) for r in rules] == [repr(r) for r in before]
    assert [r.erased for r in rules] == [r.erased for r in before]


def test_attribute_access():
    add, mul, pow = Add.properties, Mul.properties, Pow.properties
    assert add.is_associative is True and add.is_commutative is True
    assert mul.is_associative is True and mul.is_commutative is True
    assert add.identity_element == NumberKind(0) and add.absorbing_element is None
    assert mul.identity_element == NumberKind(1) and mul.absorbing_element == NumberKind(0)
    assert mul.identity_element.kind is NumberKind
    assert pow.is_associative is False and pow.is_commutative is False
    assert pow.identity_element is None and pow.absorbing_element is None
    assert all(is_flat(f) and is_unordered(f) for f in (Add, Mul))
    with pytest.raises(AttributeError, match="is_asociative is not a property"):
        Mul.properties.is_asociative


def test_only_a_declared_function_has_properties():
    x = NumberKind("x")
    for e in (x, NumberKind(1), pi, Pow(x, 2), Add(x, 1)):
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties.identity_element
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties.is_associative


def test_argument_names_still_resolve():
    x = NumberKind("x")
    assert Pow(x, 2).base == x and Pow(x, 2).exp == NumberKind(2)
    assert Add(x, 1).terms == (x, NumberKind(1)) and Mul().factors == ()
    with pytest.raises(AttributeError, match="no attribute 'terms'"):
        Pow(x, 2).terms


def test_every_function_has_the_defaults():
    x = NumberKind("x")
    f = NumberFunction("f")
    for F in (f, Lambda(x, x * x), Derivative(f)):
        assert F.properties.is_associative is False and F.properties.is_commutative is False
        assert F.properties.identity_element is None and F.properties.absorbing_element is None
        with pytest.raises(AttributeError, match="is_asociative is not a property"):
            F.properties.is_asociative
    assert Derivative(f).function == f
    for e in (x, NumberKind(1), x + NumberKind("y"), f(x)):
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties.is_commutative


def test_import_exprcore_numbers_alone_declares_add_and_mul():
    code = (
        "import sys, exprcore_numbers\n"
        "from exprcore.rules import is_flat, is_unordered\n"
        "assert 'exprcore_numbers.arithmetic_rules' not in sys.modules\n"
        "assert exprcore_numbers.Mul.properties.is_associative is True\n"
        "zero = exprcore_numbers.Add.properties.identity_element\n"
        "assert zero == exprcore_numbers.NumberKind(0) and zero.kind is exprcore_numbers.NumberKind\n"
        "assert all(is_flat(F) and is_unordered(F) for F in (exprcore_numbers.Add, exprcore_numbers.Mul))\n"
        "assert not is_flat(exprcore_numbers.Pow) and not is_unordered(exprcore_numbers.Pow)\n"
        "one, zero = exprcore_numbers.NumberKind(1), exprcore_numbers.NumberKind(0)\n"
        "assert dict(exprcore_numbers.Mul.properties) == {'is_associative': True, 'is_commutative': True,"
        " 'identity_element': one, 'absorbing_element': zero}\n"
        "assert dict(exprcore_numbers.Pow.properties) == {}\n"
        "import exprcore_numbers.arithmetic_rules\n"
        "assert len(exprcore_numbers.arithmetic_rules.rules) == 9\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_properties_in_the_order_declared():
    assert list(Add.properties) == [
        ("is_associative", True), ("is_commutative", True), ("identity_element", NumberKind(0)),
    ]
    assert list(Mul.properties) == [
        ("is_associative", True), ("is_commutative", True),
        ("identity_element", NumberKind(1)), ("absorbing_element", NumberKind(0)),
    ]
    assert Mul.properties.identity_element.kind is NumberKind
    declare_property("winding")
    Q = declare_function("Q", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(
        Q, absorbing_element=0, is_associative=False, winding=None, is_commutative=True
    )
    assert list(Q.properties) == [
        ("absorbing_element", NumberKind(0)), ("is_commutative", True),
    ]
    assert "is_associative" not in dict(Q.properties) and "winding" not in dict(Q.properties)
    assert Q.properties.is_associative is False and Q.properties.winding is None


def test_properties_of_functions_that_declared_nothing():
    x = NumberKind("x")
    f = NumberFunction("f")
    for F in (Pow, f, Lambda(x, x * x), Derivative(f)):
        assert dict(F.properties) == {}
    for e in (x, NumberKind(1), pi, Add(x, 1), f(x)):
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties


def test_properties_are_read_only():
    for F in (Mul, Pow):
        with pytest.raises(TypeError):
            F.properties["is_idempotent"] = True
        with pytest.raises(AttributeError):
            F.properties.is_idempotent = True
        with pytest.raises(AttributeError):
            F.properties = {}
    assert len(list(Mul.properties)) == 4 and dict(Pow.properties) == {}
    assert Mul.properties.is_idempotent is False
    assert Mul.properties.identity_element == NumberKind(1)


def test_a_property_cannot_be_named_after_an_attribute_of_properties():
    for name in ("_declared", "__iter__", "__class__"):
        with pytest.raises(ValueError, match=f"{name} is already an attribute of Properties"):
            declare_property(name)
    with pytest.raises(TypeError, match="properties is not a property"):
        declare_properties(Pow, properties={})


def test_a_property_can_be_named_after_an_attribute_of_expressions():
    declare_property("head")
    Headed = declare_function("Headed", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(Headed, head=3)
    assert Headed.properties.head == 3 and Mul.properties.head is None
    assert Headed(a).head == Headed and Headed.is_atom


def test_a_property_declared_after_functions_were_read():
    assert Mul.properties.identity_element == NumberKind(1)
    assert Pow.properties.is_associative is False
    declare_property("is_cancellative")
    declare_property("unit_count")
    for F in (Add, Mul, Pow, NumberFunction("f")):
        assert F.properties.is_cancellative is False and F.properties.unit_count is None
        assert "is_cancellative" not in dict(F.properties)
    assert Mul.properties.identity_element == NumberKind(1) and len(list(Mul.properties)) == 4


def test_a_function_that_declares_after_it_was_read():
    R = declare_function("R", Many(NumberKind), returns=NumberKind, domain=true)
    assert R.properties.is_commutative is False and R.properties.identity_element is None
    assert dict(R.properties) == {}
    declare_properties(R, is_commutative=True, identity_element=0)
    assert R.properties.is_commutative is True and R.properties.identity_element == NumberKind(0)
    assert R.properties.is_associative is False
    assert dict(R.properties) == {"is_commutative": True, "identity_element": NumberKind(0)}


def test_refusals_record_nothing():
    P = declare_function("P", NumberKind, NumberKind, returns=NumberKind, domain=true)
    with pytest.raises(ValueError, match="properties of Add are already declared"):
        declare_properties(Add, absorbing_element=0)
    with pytest.raises(TypeError, match="is_asociative is not a property"):
        declare_properties(P, is_commutative=True, is_asociative=True)
    with pytest.raises(TypeError, match="P expects NumberKind, got BoolKind: true"):
        declare_properties(P, is_commutative=True, identity_element=true)
    with pytest.raises(TypeError, match="is_commutative must be True or False, got 1"):
        declare_properties(P, identity_element=0, is_commutative=1)
    for name in ("name", "kind", "args", "is_atom"):
        with pytest.raises(TypeError, match=f"{name} is not a property"):
            declare_properties(P, **{name: 0})
    assert Add.properties.absorbing_element is None
    assert P.properties.is_commutative is False and P.properties.identity_element is None
    assert not is_unordered(P)
    declare_properties(P, is_commutative=True, identity_element=0)
    assert P.properties.is_commutative is True and P.properties.identity_element == NumberKind(0)
    assert [repr(r) for r in property_rules(P)] == ["Rule(P(a, 0), a, name='p_identity')"]


def test_a_new_property_and_a_function_with_it():
    declare_property("torsion")
    declare_property("pivot_element", element=True)
    T = declare_function("T", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(T, is_associative=True, is_idempotent=True, torsion=3, pivot_element=3)
    t, add = T.properties, Add.properties
    assert t.is_idempotent is True and t.torsion == 3 and type(t.torsion) is int
    assert t.pivot_element == NumberKind(3) and t.pivot_element.kind is NumberKind
    assert t.is_commutative is False and t.identity_element is None
    assert add.is_idempotent is False and add.torsion is None and add.pivot_element is None
    assert is_flat(T) and not is_unordered(T)
    assert [repr(r) for r in property_rules(T)] == ["Rule(T(a, a), a, name='t_idempotent')"]
    with pytest.raises(ValueError, match="torsion is already a property"):
        declare_property("torsion")
