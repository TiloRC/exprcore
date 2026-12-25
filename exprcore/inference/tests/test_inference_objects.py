import copy
import gc
import pickle
import re
import weakref
from functools import partial

import pytest
from exprcore.core import FunctionKind, declare_function, declare_kind, declare_literal, literal_constant, symbols
from exprcore.essentials.booleans import BoolKind
from exprcore.inference import BackwardChaining, Lookup, implies

p, q = symbols("p q", BoolKind)
Session = type(Lookup().assume([]))
Implication = type(implies([p], q))
VALUES = [Lookup(), BackwardChaining([]), Lookup().assume([p]), BackwardChaining([]).assume([p]), implies([p], q)]


class Holder:
    held = None


HolderKind = declare_kind("HolderOfInferenceTests")
declare_literal(Holder, kind=HolderKind)
IsHeld = declare_function("IsHeld", HolderKind, returns=BoolKind)
not_in = declare_function("not_in", HolderKind, returns=FunctionKind((BoolKind,), BoolKind))


@pytest.mark.parametrize("holding", [
    pytest.param(lambda leaf: implies([], IsHeld(leaf)), id="conclusion"),
    pytest.param(lambda leaf: implies([IsHeld(leaf)], p), id="premise"),
    pytest.param(lambda leaf: BackwardChaining([implies([], IsHeld(leaf))]), id="rules"),
    pytest.param(lambda leaf: BackwardChaining([], negation=not_in(leaf)), id="BackwardChaining-negation"),
    pytest.param(lambda leaf: Lookup(negation=not_in(leaf)), id="Lookup-negation"),
    pytest.param(lambda leaf: Lookup().assume([IsHeld(leaf)]), id="Lookup-fact"),
    pytest.param(lambda leaf: Lookup(negation=not_in(leaf)).assume([not_in(leaf)(p)]), id="Lookup-negated-fact"),
    pytest.param(lambda leaf: Lookup().assume([IsHeld(leaf)]).assume([p]), id="Lookup-nested"),
    pytest.param(lambda leaf: BackwardChaining([]).assume([IsHeld(leaf)]), id="BackwardChaining-fact"),
    pytest.param(lambda leaf: BackwardChaining([]).assume([p]).assume([IsHeld(leaf)]), id="BackwardChaining-nested"),
    pytest.param(lambda leaf: Lookup().assume([IsHeld(leaf)]).ask, id="ask"),
])
def test_a_value_that_holds_an_engine_a_session_or_a_rule_with_its_own_leaf_is_collected(holding):
    holder = Holder()
    holder.held = holding(literal_constant(holder, HolderKind))
    collected = weakref.ref(holder)
    gc.collect()
    assert collected() is holder
    del holder
    gc.collect()
    assert collected() is None


@pytest.mark.parametrize("engine", [Lookup, partial(BackwardChaining, [])])
def test_a_session_keeps_its_facts_through_a_collection(engine):
    session = engine().assume([IsHeld(literal_constant(Holder(), HolderKind)), p])
    inner = session.assume([q])
    gc.collect()
    assert (session.ask(p), session.ask(q), inner.ask(p), inner.ask(q)) == (True, None, True, True)
    del session
    gc.collect()
    assert (inner.ask(p), inner.ask(q)) == (True, True)


@pytest.mark.parametrize("value", VALUES, ids=lambda value: type(value).__name__)
def test_engines_sessions_and_rules_cannot_be_changed(value):
    for name in ("ask", "assume", "new"):
        with pytest.raises(AttributeError):
            setattr(value, name, p)
        with pytest.raises(AttributeError):
            delattr(value, name)
    for other in VALUES:
        if type(other) is not type(value):
            with pytest.raises((AttributeError, TypeError)):
                value.__class__ = type(other)


def test_the_error_for_changing_an_engine_is_that_of_a_context():
    for engine in (Lookup(), BackwardChaining([])):
        message = f"^a {type(engine).__name__} cannot be changed$"
        with pytest.raises(AttributeError, match=message):
            engine.negation = p
        with pytest.raises(AttributeError, match=message):
            del engine.negation


def test_calling_init_again_changes_nothing():
    engine = Lookup()
    engine.__init__()
    assert engine.assume([p]).ask(p) is True


@pytest.mark.parametrize("base", [Lookup, BackwardChaining, Session, Implication])
def test_engines_sessions_and_rules_cannot_be_subclassed(base):
    message = f"type 'exprcore.inference.{base.__name__}' is not an acceptable base type"
    with pytest.raises(TypeError, match=f"^{re.escape(message)}$"):
        type("Child", (base,), {})


def test_only_an_engine_makes_a_session():
    with pytest.raises(TypeError, match=r"^cannot create 'exprcore\.inference\.Session' instances$"):
        Session()


@pytest.mark.parametrize("value", VALUES, ids=lambda value: type(value).__name__)
def test_engines_sessions_and_rules_cannot_be_copied_or_pickled(value):
    name = type(value).__name__
    message = f"^{'an' if name == 'Implication' else 'a'} {name} cannot be copied or pickled, because an expression cannot$"
    protocols = range(pickle.HIGHEST_PROTOCOL + 1)
    for use in (copy.copy, copy.deepcopy, *(partial(pickle.dumps, protocol=protocol) for protocol in protocols)):
        with pytest.raises(TypeError, match=message):
            use(value)


def test_the_engines_are_pickled_by_the_names_they_are_exported_with():
    for exported in (Lookup, BackwardChaining, implies):
        assert exported.__module__ == "exprcore.inference"
        assert pickle.loads(pickle.dumps(exported)) is exported
