import inspect

import pytest

from exprcore.assumptions import BoolKind, declare_function, false, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise, property_rules, system_of
from exprcore.rewriting import rule_class
from exprcore_logic import And, Not
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, log

x, y, p = NumberKind("x"), NumberKind("y"), BoolKind("p")


def not_applied_yet():
    return pytest.mark.xfail(strict=True, raises=NotImplementedError, reason="engine is not applied yet")


class Recording:
    def __init__(self, without_properties=()):
        self.systems, self.reduced, self.without_properties = [], [], without_properties

    def compile(self, system):
        self.systems.append(system)
        return self

    def reduce(self, e, ask=None):
        self.reduced.append((e, ask))
        return normalise(e, ask, only_functions=self.systems[-1].functions, without_properties=self.without_properties)


def test_a_system_gathers_what_its_functions_declare():
    system = system_of(Add, Pow, log, And)
    assert system.functions == (Add, Pow, log, And)
    assert system.associative == system.commutative == (Add, And)
    assert set(system.evaluators) == {Add, Pow}
    assert system.evaluators[Add](NumberKind(2), NumberKind(3)) == NumberKind(5)
    assert [repr(r) for r in system.rules] == [repr(r) for F in (Add, Pow, log, And) for r in property_rules(F)]
    assert [r.name for r in system.rules] == ["add_identity", "and_identity", "and_absorbing", "and_idempotent"]
    assert repr(system) == "System(Add, Pow, log, And)"


def test_a_system_lists_an_associative_function_that_is_not_commutative():
    Word = declare_kind("WordOfASystem")
    Join = declare_function("JoinOfASystem", Many(Word), returns=Word, domain=true)
    declare_properties(Join, is_associative=True)
    system = system_of(Join)
    assert system.associative == (Join,) and system.commutative == () and dict(system.evaluators) == {}


def test_a_system_lists_a_function_once_and_may_be_empty():
    assert system_of(Add, Mul, Add).functions == (Add, Mul)
    assert len(system_of(Add, Mul, Add).rules) == len(system_of(Add, Mul).rules)
    empty = system_of()
    assert (empty.functions, empty.associative, empty.commutative, dict(empty.evaluators), empty.rules) == ((), (), (), {}, ())


def test_a_system_cannot_be_changed():
    system = system_of(Add)
    with pytest.raises(AttributeError, match="a System cannot be changed"):
        system.rules = ()
    with pytest.raises(TypeError):
        system.evaluators[Mul] = None
    assert not hasattr(system, "__dict__")


@pytest.mark.parametrize("given", [x, Add(x, y), "Add", None])
def test_a_system_is_of_declared_functions(given):
    with pytest.raises(TypeError, match="system_of expects a declared function"):
        system_of(Add, given)


def test_engine_is_the_last_parameter_of_normalise():
    parameters = inspect.signature(normalise).parameters
    assert list(parameters)[-1] == "engine"
    assert parameters["engine"].kind is inspect.Parameter.KEYWORD_ONLY and parameters["engine"].default is None


@pytest.mark.parametrize("engine", [Recording(), object(), False, 0, "default"])
def test_an_engine_is_refused_and_is_not_called(engine):
    with pytest.raises(NotImplementedError, match="^engine is not applied yet$"):
        normalise(Add(y, x, 0), engine=engine)
    if isinstance(engine, Recording):
        assert engine.systems == [] and engine.reduced == []


def test_no_engine_is_the_code_of_exprcore():
    assert normalise(Add(y, x, 0), engine=None) == normalise(Add(y, x, 0)) == Add(x, y)


def same_up_to_the_order_of_commutative_arguments(result, expected):
    return normalise(result, only_properties=["is_commutative"]) == expected


def test_the_result_of_an_engine_is_compared_up_to_the_order_of_commutative_arguments():
    unsorting = Recording(without_properties=["is_commutative"]).compile(system_of(Add, Mul))
    e = Add(y, Mul(y, x, 1), x, x, 0)
    result = unsorting.reduce(e)
    assert result == Add(y, Mul(y, x), Mul(2, x)) and result != normalise(e)
    assert same_up_to_the_order_of_commutative_arguments(result, normalise(e))
    assert not same_up_to_the_order_of_commutative_arguments(e, normalise(e))


@not_applied_yet()
def test_normalise_returns_what_the_engine_returns():
    engine = Recording()
    e = Add(y, Mul(y, x, 1), x, x, 0)
    assert normalise(e, engine=engine) == normalise(e)
    assert [reduced for reduced, ask in engine.reduced] == [e]
    assert all({Add, Mul} <= set(system.functions) for system in engine.systems) and engine.systems


@not_applied_yet()
def test_normalise_passes_ask_to_the_engine():
    engine = Recording()
    ask = lambda condition: condition == Ne(x, 0)
    assert normalise(log(x) * 0, ask, engine=engine) == NumberKind(0)
    assert engine.reduced == [(log(x) * 0, ask)]


@not_applied_yet()
def test_the_result_of_an_engine_that_does_not_sort_is_accepted():
    e = Add(y, x, 0)
    result = normalise(e, engine=Recording(without_properties=["is_commutative"]))
    assert same_up_to_the_order_of_commutative_arguments(result, normalise(e))


def test_the_rules_of_a_system_are_matched_without_search():
    assert {rule_class(r) for r in system_of(Add, Mul, And, Not).rules} == {"one_argument", "shared_variable"}
    assert false in [r.replacement for r in system_of(And).rules]
