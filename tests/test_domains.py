import pytest
from exprcore_numbers import (
    BoolKind, Eq, Lambda, Lt, Ne, NumberKind, Pow, Symbol, declare_function, declare_kind, log, sin, tan,
)
from exprcore_numbers.calculus import Derivative, Integral
from exprcore.domains import domain, domain_of
from exprcore.normalising import normalise
from exprcore.rewriting import rewrite
from exprcore.rules import rule
from exprcore_logic import true

x, y = NumberKind("x"), NumberKind("y")


def test_declared_domains():
    assert domain(sin) == true
    assert repr(domain(log)) == "Ne(x, 0)"
    assert repr(domain(tan)) == "Ne(cos(x), 0)"
    assert repr(domain(Lt)) == "And(Eq(re(lhs), lhs), Eq(re(rhs), rhs))"
    assert domain(Derivative) == true and domain(Lambda(x, x).head) is None
    assert domain(Integral) is None


def test_the_domain_of_an_application():
    assert repr(domain_of(Pow(y, -1))) == "Or(Ne(y, 0), Gt(re(-1), 0))"
    base, exp = NumberKind("base"), NumberKind("exp")
    assert repr(domain_of(Pow(exp, base))) == "Or(Ne(exp, 0), Gt(re(base), 0))"
    assert repr(domain_of(tan(log(x)))) == "Ne(cos(log(x)), 0)"
    assert domain_of(Integral(sin, 0, x)) is None
    with pytest.raises(TypeError, match="expects an application of a declared function, got x"):
        domain_of(x)


def test_what_a_declaration_refuses():
    with pytest.raises(TypeError, match="domain"):
        declare_function("f", x, returns=NumberKind)
    for not_a_domain in (lambda x: Ne(x, 0), None, True, x + 1):
        with pytest.raises(TypeError, match="the domain of f must be an expression of a kind with bool literals"):
            declare_function("f", x, returns=NumberKind, domain=not_a_domain)
    with pytest.raises(ValueError, match="mentions y, which is not one of its parameters"):
        declare_function("f", x, returns=NumberKind, domain=Ne(y, 0))
    with pytest.raises(ValueError, match="mentions x, which is not one of its parameters"):
        declare_function("f", BoolKind("x"), returns=NumberKind, domain=Eq(x, 0))
    with pytest.raises(ValueError, match="mentions x, which is not one of its parameters"):
        declare_function("f", NumberKind, returns=NumberKind, domain=Ne(x, 0))
    with pytest.raises(ValueError, match="f has two parameters named x"):
        declare_function("f", x, BoolKind("x"), returns=NumberKind, domain=true)
    with pytest.raises(TypeError, match="either every parameter of f is a symbol or none is"):
        declare_function("f", x, Symbol(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(TypeError, match="domain expects a declared function, got x"):
        domain(x)


Flag = declare_kind("FlagKind", literals=bool)
t = NumberKind("t")
always_defined = declare_function("always_defined", t, returns=NumberKind, domain=Flag(True))
never_known_defined = declare_function("never_known_defined", t, returns=NumberKind, domain=Flag(False))


def test_a_domain_that_is_the_literal_true_of_any_kind_holds():
    assert normalise(always_defined(x) * 0) == NumberKind(0)


def test_a_domain_that_is_the_literal_false_of_any_kind_does_not_hold():
    assert normalise(never_known_defined(x) * 0) == NumberKind(0) * never_known_defined(x)


def test_a_rule_whose_condition_is_the_literal_true_of_any_kind_applies():
    assert rewrite(always_defined(x), [rule(always_defined(t), t, when=Flag(True))]) == x


def test_a_rule_whose_condition_is_the_literal_false_of_any_kind_does_not_apply():
    assert rewrite(always_defined(x), [rule(always_defined(t), t, when=Flag(False))]) == always_defined(x)


def test_a_condition_of_a_kind_with_no_bool_literals_is_refused():
    with pytest.raises(TypeError, match="^the condition of a rule must be an expression of a kind with bool literals, got 1$"):
        rule(always_defined(t), t, when=NumberKind(1))

