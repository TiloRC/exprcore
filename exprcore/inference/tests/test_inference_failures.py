import re
import threading
from functools import partial

import pytest
from exprcore.core import (
    FunctionKind, Many, Symbol, declare_function, declare_kind, declare_literal, literal_constant, symbol, symbols,
)
from exprcore.essentials.booleans import BoolKind
from exprcore.inference import BackwardChaining, Lookup, implies
from exprcore_logic import Not


class Fragile:
    def __init__(self, compare=None):
        self.compare = compare
        self.compared = 0

    def __hash__(self):
        return 7

    def __eq__(self, other):
        if self is other:
            return True
        compare = self.compare or other.compare
        self.compared += 1
        other.compared += 1
        return compare() if compare else True


class Undecided:
    def __bool__(self):
        raise ArithmeticError("neither equal nor different")


def fail():
    raise ArithmeticError("not comparable")


Thing = declare_kind("ThingOfInferenceTests")
declare_literal(Fragile, kind=Thing)
declare_literal(list, kind=Thing)
P, Q = (declare_function(name, Thing, returns=BoolKind) for name in "PQ")
Same = declare_function("Same", Thing, Thing, returns=BoolKind)
t = symbol("t", Thing)
p, q = symbols("p q", BoolKind)
ENGINES = [
    pytest.param(partial(Lookup, negation=Not), id="Lookup"),
    pytest.param(partial(BackwardChaining, [], negation=Not), id="BackwardChaining"),
    pytest.param(partial(BackwardChaining, [implies([P(t)], Q(t))], negation=Not), id="BackwardChaining-with-a-rule"),
]


def leaf(value):
    return literal_constant(value, Thing)


def raises(error, message):
    return pytest.raises(error, match=f"^{re.escape(message)}$")


@pytest.mark.parametrize("engine", ENGINES)
def test_literals_that_compare_equal_are_the_same_literal(engine):
    session = engine().assume([P(leaf(Fragile()))])
    assert session.ask(P(leaf(Fragile()))) is True
    assert session.ask(P(leaf(Fragile(lambda: False)))) is None
    assert session.ask(P(leaf(Fragile(lambda: [])))) is None
    assert session.ask(P(leaf(Fragile(lambda: "yes")))) is True
    assert session.ask(Not(P(leaf(Fragile())))) is False


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("compare, message", [
    (fail, "not comparable"), (Undecided, "neither equal nor different"),
])
def test_an_error_while_comparing_literals_reaches_the_caller_of_ask(engine, compare, message):
    session = engine().assume([P(leaf(Fragile())), p])
    query = P(leaf(Fragile(compare)))
    for _ in range(2):
        for wrapped in (query, Not(query)):
            with raises(ArithmeticError, message):
                session.ask(wrapped)
        assert (session.ask(p), session.ask(q), session.ask(Not(p))) == (True, None, False)
        assert session.ask(P(leaf(Fragile()))) is True


@pytest.mark.parametrize("engine", ENGINES)
def test_an_error_while_comparing_literals_reaches_the_caller_of_assume(engine):
    known, refused = P(leaf(Fragile())), P(leaf(Fragile(fail)))
    with raises(ArithmeticError, "not comparable"):
        engine().assume([known, refused])
    session = engine().assume([known])
    with raises(ArithmeticError, "not comparable"):
        session.assume([p, refused])
    assert (session.ask(known), session.ask(p)) == (True, None)
    assert session.assume([p]).ask(p) is True


def test_an_error_while_comparing_literals_reaches_the_caller_of_backward_chaining():
    rules = [implies([], P(leaf(Fragile()))), implies([], P(leaf(Fragile(fail))))]
    with raises(ArithmeticError, "not comparable"):
        BackwardChaining(rules)
    assert BackwardChaining(rules[:1]).assume([]).ask(P(leaf(Fragile()))) is True


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("error", [KeyboardInterrupt, StopIteration, MemoryError, TypeError])
def test_an_error_of_any_type_is_raised_as_it_is(engine, error):
    raised = error("from the comparison")

    def compare():
        raise raised

    session = engine().assume([P(leaf(Fragile()))])
    with pytest.raises(error) as caught:
        session.ask(P(leaf(Fragile(compare))))
    assert caught.value is raised


class Named:
    def __init__(self, name):
        self.name = name

    def __hash__(self):
        return 11

    def __eq__(self, other):
        if {self.name, other.name} == {"query", "refused"}:
            fail()
        return self.name == other.name or {self.name, other.name} == {"query", "same"}


declare_literal(Named, kind=Thing)
declare_literal(str, kind=Thing)


@pytest.mark.parametrize("engine", ENGINES)
def test_literals_with_the_same_hash_are_compared_in_the_order_of_the_facts(engine):
    query = P(leaf(Named("query")))
    others = [P(leaf(str(n))) for n in range(10)]
    same, refused = P(leaf(Named("same"))), P(leaf(Named("refused")))
    for _ in range(100):
        assert engine().assume([same, refused, *others]).ask(query) is True
        with raises(ArithmeticError, "not comparable"):
            engine().assume([refused, same, *others]).ask(query)


def test_two_towers_over_different_literals_with_the_same_hash_are_read_with_one_comparison():
    follow = declare_function("follow", Thing, returns=Thing)
    left, right = Fragile(lambda: False), Fragile(lambda: False)
    towers = [leaf(left), leaf(right)]
    for _ in range(300):
        towers = [follow(e) for e in towers]
    assert BackwardChaining([]).assume([]).ask(Same(*towers)) is None
    assert (left.compared, right.compared) == (1, 1)


def test_nothing_is_compared_after_the_first_error():
    known, first, second = Fragile(), Fragile(fail), Fragile(fail)
    session = BackwardChaining([]).assume([P(leaf(known))])
    with raises(ArithmeticError, "not comparable"):
        session.ask(Same(leaf(first), leaf(second)))
    assert (known.compared, first.compared, second.compared) == (1, 1, 0)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_literal_that_cannot_be_hashed_is_refused(engine):
    unhashable = P(leaf([1]))
    session = engine().assume([p])
    for use in (engine().assume, session.assume, lambda facts: session.ask(facts[0])):
        with raises(TypeError, "unhashable literal in expression"):
            use([unhashable])
        with raises(TypeError, "unhashable literal in expression"):
            use([Not(unhashable)])
    assert (session.ask(p), session.ask(q)) == (True, None)


def test_a_rule_or_a_negation_with_a_literal_that_cannot_be_hashed_is_refused():
    not_in = declare_function("not_in", Thing, returns=FunctionKind((BoolKind,), BoolKind))
    for rule in (implies([P(leaf([1]))], p), implies([], P(leaf([1])))):
        with raises(TypeError, "unhashable literal in expression"):
            BackwardChaining([rule])
    for engine in (Lookup, partial(BackwardChaining, [])):
        with raises(TypeError, "unhashable literal in expression"):
            engine(negation=not_in(leaf([1])))


class Unprintable:
    def __init__(self, error):
        self.error = error

    def __repr__(self):
        raise self.error


declare_literal(Unprintable, kind=Thing)


@pytest.mark.parametrize("error", [RuntimeError, TypeError, GeneratorExit])
@pytest.mark.parametrize("rules", [[], [implies([P(t)], Q(t))]])
def test_a_question_never_prints_the_query(error, rules):
    value = leaf(Unprintable(error("printed")))
    same_kind = declare_function("same_kind", Symbol(Thing), returns=Thing)
    curried = declare_function("curried", Thing, returns=FunctionKind((Thing,), BoolKind))
    for negation in (Not, P, same_kind, curried(value), declare_function("several", Thing, Many(Thing), returns=Thing)):
        for make in (Lookup, partial(BackwardChaining, rules)):
            nothing = make(negation=negation).assume([])
            assert nothing.ask(value) is None and nothing.ask(P(value)) is None
    for negation in (P, curried(value)):
        for make in (Lookup, partial(BackwardChaining, rules)):
            assert make(negation=negation).assume([value]).ask(negation(value)) is False
            assert make(negation=negation).assume([negation(value)]).ask(value) is False


def test_a_negation_applies_to_what_it_can_be_called_with():
    two = declare_function("two", BoolKind, BoolKind, returns=BoolKind)
    many = declare_function("many", Many(BoolKind), returns=BoolKind)
    one_and_many = declare_function("one_and_many", BoolKind, Many(BoolKind), returns=BoolKind)
    of_a_symbol = declare_function("of_a_symbol", Symbol(BoolKind), returns=BoolKind)
    cases = [(Not, p, Not(p)), (many, p, many(p)), (one_and_many, p, one_and_many(p)), (of_a_symbol, p, of_a_symbol(p))]
    for make in (Lookup, partial(BackwardChaining, [])):
        for negation, e, negated in cases:
            assert make(negation=negation).assume([negated]).ask(e) is False
            assert make(negation=negation).assume([e]).ask(negated) is False
        others = [(two, two(p, q)), (many, many()), (many, many(p, q)), (one_and_many, one_and_many(p, q)), (q, p)]
        for negation, e in others:
            assert make(negation=negation).assume([e]).ask(p) is (True if e is p else None)
            assert make(negation=negation).assume([p]).ask(e) is (True if e is p else None)
        assert make(negation=of_a_symbol).assume([p]).ask(Not(p)) is None


@pytest.mark.parametrize("engine", ENGINES)
def test_a_comparison_can_ask_and_extend_the_session_that_started_it(engine):
    session = engine().assume([P(leaf(Fragile())), p])
    answers = []

    def compare():
        inner = session.assume([q])
        answers.append((session.ask(p), session.ask(Not(p)), session.ask(q), inner.ask(q)))
        answers.append(session.ask(P(leaf(Fragile()))))
        return True

    assert session.ask(P(leaf(Fragile(compare)))) is True
    assert answers and answers == [(True, False, None, True), True] * (len(answers) // 2)


@pytest.mark.parametrize("engine", ENGINES)
def test_an_error_caught_inside_a_comparison_does_not_reach_the_outer_question(engine):
    session = engine().assume([P(leaf(Fragile()))])
    caught = []

    def compare():
        with raises(ArithmeticError, "not comparable"):
            session.ask(P(leaf(Fragile(fail))))
        caught.append(True)
        return True

    assert session.ask(P(leaf(Fragile(compare)))) is True
    assert caught


@pytest.mark.parametrize("engine", ENGINES)
def test_an_error_inside_a_nested_question_reaches_the_caller_of_the_outer_one(engine):
    session = engine().assume([P(leaf(Fragile()))])
    outer = P(leaf(Fragile(lambda: session.ask(P(leaf(Fragile(fail)))))))
    with raises(ArithmeticError, "not comparable"):
        session.ask(outer)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_comparison_that_never_stops_asking_ends_in_a_recursion_error(engine):
    session = engine().assume([P(leaf(Fragile()))])
    query = P(leaf(Fragile(lambda: session.ask(query))))
    with pytest.raises(RecursionError):
        session.ask(query)
    assert session.ask(P(leaf(Fragile()))) is True


@pytest.mark.parametrize("engine", ENGINES)
def test_another_thread_can_ask_while_a_comparison_waits_for_it(engine):
    session = engine().assume([P(leaf(Fragile())), p])
    answers = []

    def ask_with_an_error():
        with raises(ArithmeticError, "not comparable"):
            session.ask(P(leaf(Fragile(fail))))
        answers.append(session.ask(p))

    def compare():
        thread = threading.Thread(target=ask_with_an_error)
        thread.start()
        thread.join(timeout=30)
        return not thread.is_alive()

    assert session.ask(P(leaf(Fragile(compare)))) is True
    assert answers and set(answers) == {True}
