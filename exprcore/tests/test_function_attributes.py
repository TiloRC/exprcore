import pytest

from exprcore.core import declare_function, symbol
from exprcore.definedness import domain_of, register_domain
from exprcore.essentials.booleans import BoolKind, true
from exprcore.essentials.functions import Lambda
from exprcore.evaluating import evaluate_literals, register_literal_evaluator
from exprcore.normalising import register_properties
from exprcore_numbers import Add, NumberKind


def test_registered_information_is_visible_on_the_function():
    assert {"domain", "literal_evaluator", "properties"} <= set(dir(Add))
    assert Add.domain is true
    assert Add.literal_evaluator(NumberKind(2), NumberKind(3)) == NumberKind(5)
    assert Add.properties.is_commutative


def test_registration_preserves_existing_expressions():
    def keep(p, q):
        return p

    p = symbol("p", BoolKind)
    q = symbol("q", BoolKind)
    Keep = declare_function("Keep", p, q, returns=BoolKind)
    e = Keep(true, q)
    before = {Keep: e, e: Keep}
    assert Keep.domain is Keep.literal_evaluator is None
    assert not dict(Keep.properties)
    register_domain(Keep, p)
    register_literal_evaluator(Keep, keep)
    register_properties(Keep, identity_element=true)
    assert e.head is Keep
    assert before[Keep] is e and before[Keep(true, q)] is Keep
    assert e.head.domain is p and domain_of(e) is true
    assert e.head.literal_evaluator is keep
    assert evaluate_literals(Keep, [BoolKind(True), BoolKind(False)]) == BoolKind(True)
    assert e.head.properties.identity_element is true


@pytest.mark.parametrize("name", ["domain", "literal_evaluator", "properties"])
def test_attributes_are_read_only(name):
    with pytest.raises(AttributeError):
        setattr(Add, name, None)
    with pytest.raises(AttributeError):
        delattr(Add, name)


def test_only_declared_functions_have_domains_and_evaluators():
    p = symbol("p", BoolKind)
    identity = Lambda(p, p)
    f = symbol("f", identity.kind)
    for e in (p, true, identity, f, f(p)):
        assert not hasattr(e, "domain")
        assert not hasattr(e, "literal_evaluator")
        assert {"domain", "literal_evaluator"}.isdisjoint(dir(e))
    assert not dict(f.properties) and not dict(identity.properties)
    assert "properties" not in dir(p)


def test_named_arguments_take_precedence_on_function_valued_applications():
    F = declare_function(
        "F", BoolKind, BoolKind, BoolKind, names=("domain", "literal_evaluator", "properties"), returns=Add.kind,
    )
    p = symbol("p", BoolKind)
    e = F(p, true, p)
    assert e.domain is p and e.literal_evaluator is true and e.properties is p
