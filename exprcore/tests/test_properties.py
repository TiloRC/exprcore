import subprocess
import sys

import pytest

from exprcore.assumptions import true
from exprcore.normalising import declare_properties, property_rules
from exprcore.rewriting import is_flat, is_unordered, rule
from exprcore_numbers import Add, Lambda, Many, Mul, NumberKind, Pow, declare_function, exp, log, pi, symbol, symbols
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.calculus import Derivative, NumberFunction
from exprcore_numbers.relational import Ne
from exprcore.core import literal_constant

a = symbol("a", NumberKind)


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
    assert add.identity_element == literal_constant(0, NumberKind) and add.absorbing_element is None
    assert mul.identity_element == literal_constant(1, NumberKind) and mul.absorbing_element == literal_constant(0, NumberKind)
    assert mul.identity_element.kind is NumberKind
    assert pow.is_associative is False and pow.is_commutative is False
    assert pow.identity_element is None and pow.absorbing_element is None
    assert all(is_flat(f) and is_unordered(f) for f in (Add, Mul))
    with pytest.raises(AttributeError, match="is_asociative is not a property"):
        Mul.properties.is_asociative


def test_only_a_declared_function_has_properties():
    x = symbol("x", NumberKind)
    for e in (x, literal_constant(1, NumberKind), pi, Pow(x, 2), Add(x, 1)):
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties.identity_element
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties.is_associative


def test_argument_names_still_resolve():
    x = symbol("x", NumberKind)
    assert Pow(x, 2).base == x and Pow(x, 2).exp == literal_constant(2, NumberKind)
    assert Add(x, 1).terms == (x, literal_constant(1, NumberKind)) and Mul().factors == ()
    with pytest.raises(AttributeError, match="no attribute 'terms'"):
        Pow(x, 2).terms


def test_every_function_has_the_defaults():
    x = symbol("x", NumberKind)
    f = symbol("f", NumberFunction)
    for F in (f, Lambda(x, x * x), Derivative(f)):
        assert F.properties.is_associative is False and F.properties.is_commutative is False
        assert F.properties.identity_element is None and F.properties.absorbing_element is None
        with pytest.raises(AttributeError, match="is_asociative is not a property"):
            F.properties.is_asociative
    assert Derivative(f).function == f
    for e in (x, literal_constant(1, NumberKind), x + symbol("y", NumberKind), f(x)):
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties.is_commutative


def test_import_exprcore_numbers_alone_declares_add_and_mul():
    code = (
        "import sys, exprcore_numbers\n"
        "from exprcore.rewriting import is_flat, is_unordered\n"
        "assert 'exprcore_numbers.arithmetic_rules' not in sys.modules\n"
        "assert exprcore_numbers.Mul.properties.is_associative is True\n"
        "zero = exprcore_numbers.Add.properties.identity_element\n"
        "assert zero.literal == exprcore_numbers.NumberKind(0) and zero.kind is exprcore_numbers.NumberKind\n"
        "assert all(is_flat(F) and is_unordered(F) for F in (exprcore_numbers.Add, exprcore_numbers.Mul))\n"
        "assert not is_flat(exprcore_numbers.Pow) and not is_unordered(exprcore_numbers.Pow)\n"
        "one, zero = (exprcore_numbers.literal_constant(n, exprcore_numbers.NumberKind) for n in (1, 0))\n"
        "count, factor = exprcore_numbers.symbols('count factor', exprcore_numbers.NumberKind)\n"
        "assert dict(exprcore_numbers.Mul.properties) == {'is_associative': True, 'is_commutative': True,"
        " 'identity_element': one, 'absorbing_element': zero,"
        " 'repetition': exprcore_numbers.Lambda((count, factor), exprcore_numbers.Pow(factor, count))}\n"
        "assert dict(exprcore_numbers.Pow.properties) == {}\n"
        "import exprcore_numbers.arithmetic_rules\n"
        "assert len(exprcore_numbers.arithmetic_rules.rules) == 9\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_properties_in_the_order_of_the_parameters_of_declare_properties():
    count, term, factor = symbols("count term factor", NumberKind)
    assert list(Add.properties) == [
        ("is_associative", True), ("is_commutative", True), ("identity_element", literal_constant(0, NumberKind)),
        ("repetition", Lambda((count, term), count * term)),
    ]
    assert list(Mul.properties) == [
        ("is_associative", True), ("is_commutative", True),
        ("identity_element", literal_constant(1, NumberKind)), ("absorbing_element", literal_constant(0, NumberKind)),
        ("repetition", Lambda((count, factor), factor ** count)),
    ]
    assert Mul.properties.identity_element.kind is NumberKind
    Q = declare_function("Q", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(
        Q, absorbing_element=0, is_associative=False, repetition=None, is_commutative=True
    )
    assert list(Q.properties) == [
        ("is_commutative", True), ("absorbing_element", literal_constant(0, NumberKind)),
    ]
    assert "is_associative" not in dict(Q.properties) and "repetition" not in dict(Q.properties)
    assert Q.properties.is_associative is False and Q.properties.repetition is None


def test_properties_of_functions_that_declared_nothing():
    x = symbol("x", NumberKind)
    f = symbol("f", NumberFunction)
    for F in (Pow, f, Lambda(x, x * x), Derivative(f)):
        assert dict(F.properties) == {}
    for e in (x, literal_constant(1, NumberKind), pi, Add(x, 1), f(x)):
        with pytest.raises(AttributeError, match="no attribute 'properties'"):
            e.properties


def test_properties_are_read_only():
    for F in (Mul, Pow):
        with pytest.raises(TypeError):
            F.properties["repetition"] = None
        with pytest.raises(AttributeError):
            F.properties.repetition = None
        with pytest.raises(AttributeError):
            F.properties = {}
    assert len(list(Mul.properties)) == 5 and dict(Pow.properties) == {}
    assert Pow.properties.repetition is None
    assert Mul.properties.identity_element == literal_constant(1, NumberKind)


def test_a_property_cannot_be_named_after_an_attribute_of_properties():
    with pytest.raises(TypeError, match="unexpected keyword argument 'properties'"):
        declare_properties(Pow, properties={})


def test_a_function_that_declares_after_it_was_read():
    R = declare_function("R", Many(NumberKind), returns=NumberKind, domain=true)
    assert R.properties.is_commutative is False and R.properties.identity_element is None
    assert dict(R.properties) == {}
    declare_properties(R, is_commutative=True, identity_element=0)
    assert R.properties.is_commutative is True and R.properties.identity_element == literal_constant(0, NumberKind)
    assert R.properties.is_associative is False
    assert dict(R.properties) == {"is_commutative": True, "identity_element": literal_constant(0, NumberKind)}


def test_refusals_record_nothing():
    P = declare_function("P", NumberKind, NumberKind, returns=NumberKind, domain=true)
    with pytest.raises(ValueError, match="properties of Add are already declared"):
        declare_properties(Add, absorbing_element=0)
    with pytest.raises(TypeError, match="unexpected keyword argument 'is_asociative'"):
        declare_properties(P, is_commutative=True, is_asociative=True)
    with pytest.raises(TypeError, match="P expects NumberKind, got BoolKind: true"):
        declare_properties(P, is_commutative=True, identity_element=true)
    with pytest.raises(TypeError, match="is_commutative must be True or False, got 1"):
        declare_properties(P, identity_element=0, is_commutative=1)
    for name in ("name", "kind", "args", "is_atom"):
        with pytest.raises(TypeError, match=f"unexpected keyword argument '{name}'"):
            declare_properties(P, **{name: 0})
    assert Add.properties.absorbing_element is None
    assert P.properties.is_commutative is False and P.properties.identity_element is None
    assert not is_unordered(P)
    declare_properties(P, is_commutative=True, identity_element=0)
    assert P.properties.is_commutative is True and P.properties.identity_element == literal_constant(0, NumberKind)
    assert [repr(r) for r in property_rules(P)] == ["Rule(P(a, 0), a, name='p_identity')"]


def test_a_repetition_that_writes_the_base_gives_the_rule_that_two_copies_are_one():
    one_copy = Lambda((symbol("count", NumberKind), a), a)
    T = declare_function("T", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(T, is_associative=True, repetition=one_copy)
    assert T.properties.repetition == one_copy and Pow.properties.repetition is None
    assert is_flat(T) and not is_unordered(T)
    assert [repr(r) for r in property_rules(T)] == ["Rule(T(a, a), a, name='t_idempotent')"]
