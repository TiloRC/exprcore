import pytest

from exprcore.core import Many, declare_constant, declare_function, symbol
from exprcore.definedness import register_domain
from exprcore.essentials.booleans import BoolKind, true
from exprcore.essentials.functions import Lambda
from exprcore.essentials.registration import register, registration_handler
from exprcore.evaluating import evaluate_literals, register_literal_evaluator
from exprcore.normalising import Properties, register_properties
from exprcore.rewriting import flat, is_flat, is_unordered, unordered
from exprcore_numbers.lean import to_lean_facts


def both():
    return declare_function("Both", Many(BoolKind), returns=BoolKind)


def all_true(*args):
    return BoolKind(all(arg.value for arg in args))


properties = Properties(is_associative=True, is_commutative=True, identity_element=true)


def test_register_together_or_in_separate_calls():
    F, G = both(), both()
    assert register(F, domain=true, properties=properties, literal_evaluator=all_true) is F
    register(G, domain=true)
    register(G, properties=properties)
    register(G, literal_evaluator=all_true)
    for head in F, G:
        assert head.domain is true
        assert head.literal_evaluator is all_true
        assert evaluate_literals(head, [BoolKind(False)]) == BoolKind(False)
        assert head.properties.identity_element is true
        assert is_flat(head) and is_unordered(head)
        with pytest.raises(ValueError):
            register_properties(head)


def test_duplicate_keeps_the_original_registration_only():
    F = both()
    register_domain(F, true)
    with pytest.raises(ValueError, match="already registered"):
        register(F, properties=properties, literal_evaluator=all_true, domain=true)
    assert F.domain is true
    assert F.literal_evaluator is None
    assert not dict(F.properties)
    assert not is_flat(F) and not is_unordered(F)
    register_literal_evaluator(F, all_true)
    register(F, properties=properties)


def test_existing_unordered_survives_failed_properties():
    F = both()
    unordered(F)
    with pytest.raises(ValueError, match="already recorded as unordered"):
        register(F, domain=true, properties=properties)
    assert is_unordered(F) and not is_flat(F)
    assert F.domain is None and not dict(F.properties)
    register_properties(F, is_associative=True)


@pytest.mark.parametrize("invalid", [
    {"unknown": true}, {"literal_evaluator": None}, {"properties": {}},
    {"properties": Properties(is_commutative=1)},
])
def test_invalid_registration_can_be_retried(invalid):
    F = both()
    with pytest.raises(TypeError):
        register(F, domain=true, **invalid)
    assert F.domain is None
    register(F, domain=true, properties=properties, literal_evaluator=all_true)


def test_custom_handler_can_undo_changes_even_if_it_raises():
    labels = {}

    @registration_handler("test_label")
    def label(head, text, undo):
        labels[head] = text
        undo(labels.pop, head)
        if not text:
            raise ValueError("empty label")

    with pytest.raises(ValueError, match="already registered"):
        registration_handler("test_label")(all_true)
    F = both()
    with pytest.raises(ValueError, match="empty label"):
        register(F, domain=true, test_label="")
    assert F.domain is None and not labels
    with pytest.raises(TypeError):
        register(F, test_label="Both", domain=1)
    assert not labels
    register(F, test_label="Both")
    assert labels == {F: "Both"}


p = symbol("p", BoolKind)


@pytest.mark.parametrize("e", [
    symbol("f", both().kind), Lambda(p, p), both()(p), declare_constant("c", BoolKind), true, p, BoolKind(True), 3,
])
def test_every_layer_refuses_what_is_not_a_declared_function(e):
    for refuse in (
        register, flat, unordered, is_flat, is_unordered, register_properties,
        lambda e: register_domain(e, true),
        lambda e: register_literal_evaluator(e, all_true),
        lambda e: evaluate_literals(e, []),
    ):
        with pytest.raises(TypeError, match="expects a declared function, got "):
            refuse(e)
    with pytest.raises(ValueError, match="has no Lean definition: it is not in"):
        to_lean_facts(e)
