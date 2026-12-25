import pytest
from exprcore.core import declare_function, literal_constant
from exprcore.definedness import domain_of, register_domain
from exprcore.essentials.booleans import false, true
from exprcore.rewriting import rewrite
from exprcore_numbers import BoolKind, Eq, Lambda, Lt, Ne, NumberKind, Pow, log, sin, symbol, symbols, tan
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.calculus import Derivative, Integral

x, y = symbols("x y", NumberKind)


def test_registered_domains():
    assert sin.domain == true
    assert repr(log.domain) == "Ne(x, 0)"
    assert repr(tan.domain) == "Ne(cos(x), 0)"
    assert repr(Lt.domain) == "And(Eq(re(lhs), lhs), Eq(re(rhs), rhs))"
    assert Derivative.domain == true and Lambda(x, x).head.domain is None
    assert Integral.domain is None


def test_the_domain_of_an_application():
    assert repr(domain_of(Pow(y, -1))) == "Or(Ne(y, 0), Gt(re(-1), 0))"
    base, exp = symbols("base exp", NumberKind)
    assert repr(domain_of(Pow(exp, base))) == "Or(Ne(exp, 0), Gt(re(base), 0))"
    assert repr(domain_of(tan(log(x)))) == "Ne(cos(log(x)), 0)"
    assert domain_of(Integral(sin, 0, x)) is None
    with pytest.raises(TypeError, match="expects an application of a declared function, got x"):
        domain_of(x)


def test_an_application_gets_its_domain_when_the_head_does():
    f = declare_function("f", NumberKind, returns=NumberKind)
    e = f(y)
    assert f.domain is None and domain_of(e) is None
    assert rewrite(e * 0, rules, ask=lambda condition: True) == e * 0
    condition = Ne(x, 0)
    register_domain(f, condition, parameters=(x,))
    assert f.names == ()
    assert f.domain is condition
    assert domain_of(e) == Ne(y, 0)
    assert rewrite(e * 0, rules) == e * 0
    assert rewrite(e * 0, rules, ask=lambda c: c == Ne(y, 0)) == literal_constant(0, NumberKind)
    with pytest.raises(ValueError, match="a domain for f is already registered"):
        register_domain(f, true)
    assert f.domain is condition and domain_of(e) == Ne(y, 0)


def test_domains_belong_to_functions_even_when_the_names_are_the_same():
    total, nowhere, unknown = [declare_function("f", NumberKind, returns=NumberKind) for _ in range(3)]
    register_domain(total, true)
    register_domain(nowhere, false)
    assert [f.domain for f in (total, nowhere, unknown)] == [true, false, None]
    assert [domain_of(f(x)) for f in (total, nowhere, unknown)] == [true, false, None]


def test_domain_parameters_bind_by_position():
    f = declare_function("f", NumberKind, NumberKind, returns=NumberKind)
    register_domain(f, Lt(x, y), parameters=(y, x))
    assert domain_of(f(x, y)) == Lt(y, x)


def test_what_register_domain_refuses():
    f = declare_function("f", x, returns=NumberKind)
    for not_a_domain in (lambda x: Ne(x, 0), None, True, x + 1):
        with pytest.raises(TypeError, match="the domain of f must be a BoolKind expression"):
            register_domain(f, not_a_domain)
    with pytest.raises(ValueError, match="mentions y, which is not one of its parameters"):
        register_domain(f, Ne(y, 0))
    with pytest.raises(ValueError, match="mentions x, which is not one of its parameters"):
        register_domain(declare_function("f", symbol("x", BoolKind), returns=NumberKind), Eq(x, 0))
    with pytest.raises(ValueError, match="mentions x, which is not one of its parameters"):
        register_domain(declare_function("f", NumberKind, returns=NumberKind), Ne(x, 0))
    with pytest.raises(TypeError, match="register_domain expects a declared function, got x"):
        register_domain(x, true)
    with pytest.raises(AttributeError):
        x.domain
    assert f.domain is None
    register_domain(f, Ne(x, 0))
    assert domain_of(f(y)) == Ne(y, 0)


def test_explicit_parameters_must_match_the_function_inputs():
    f = declare_function("f", NumberKind, BoolKind, returns=NumberKind)
    p = symbol("p", BoolKind)
    for parameters in ((x,), (x, p, y)):
        with pytest.raises(ValueError, match="needs 2 parameters"):
            register_domain(f, true, parameters=parameters)
    for parameter in (p, x + 1, NumberKind):
        with pytest.raises(TypeError, match="expects a NumberKind symbol"):
            register_domain(f, true, parameters=(parameter, p))
    with pytest.raises(ValueError, match="two parameters named x"):
        register_domain(f, true, parameters=(x, symbol("x", BoolKind)))
    with pytest.raises(ValueError, match="mentions y"):
        register_domain(f, Ne(y, 0), parameters=(x, p))
    register_domain(f, p, parameters=(x, p))
    assert domain_of(f(y, false)) == false


def test_a_domain_can_be_a_deep_condition():
    e = x
    for _ in range(3000):
        e = sin(e)
    f, g = (declare_function(name, x, returns=NumberKind) for name in "fg")
    register_domain(f, Ne(e, x))
    assert f.domain == Ne(e, x)
    assert domain_of(f(x)) == Ne(e, x) and domain_of(f(y)) != Ne(e, x)
    assert domain_of(f(y)).args[1] is y and domain_of(f(e)).args[1] is e
    with pytest.raises(ValueError, match="^the domain of g mentions y, which is not one of its parameters$"):
        register_domain(g, Ne(e, y))
