import re

import pytest
from exprcore.assumptions import Context
from exprcore.core import (
    FunctionKind, Symbol, declare_constant, declare_function, declare_kind, declare_literal, literal_constant, symbol,
    symbols,
)
from exprcore.definedness import domain_of
from exprcore.essentials.booleans import BoolKind
from exprcore.essentials.functions import Lambda
from exprcore.inference import BackwardChaining, Lookup, implies
from exprcore.rewriting import rewrite, rule
from exprcore_logic import Not
from exprcore_numbers import Add, Gt, Le, Ne, NumberKind, log

a, b, c, x, y, z = symbols("a b c x y z", NumberKind)
p, q = symbols("p q", BoolKind)
Item, Other = declare_kind("ItemOfInferenceTests"), declare_kind("OtherOfInferenceTests")
declare_literal(int, kind=Item)
P, Q = (declare_function(name, Item, returns=BoolKind) for name in "PQ")
Precedes = declare_function("Precedes", Item, Item, returns=BoolKind)
following = declare_function("following", Item, returns=Item)
i, j, k, m = symbols("i j k m", Item)
RULES = [
    implies([Gt(a, 0)], Ne(a, 0)),
    implies([Gt(a, 0), Gt(b, 0)], Gt(Add(a, b), 0)),
    implies([Gt(a, b)], Not(Le(a, b))),
]
ENGINES = [
    pytest.param(lambda: Lookup(negation=Not), id="Lookup"),
    pytest.param(lambda: BackwardChaining(RULES, negation=Not), id="BackwardChaining"),
]


def raises(message, error=TypeError):
    return pytest.raises(error, match=f"^{re.escape(message)}$")


def test_the_worked_example_of_issue_204():
    ctx = Context(Gt(x, 0), Gt(y, 0))
    condition = domain_of(log(x + y))
    assert condition == Ne(Add(x, y), 0)

    session = BackwardChaining(RULES, negation=Not).assume(ctx.assumptions)
    assert session.ask(condition) is True
    assert session.ask(Le(x, 0)) is False
    assert session.ask(Gt(x, y)) is None

    inner = session.assume([Gt(z, 0)])
    assert inner.ask(Gt(Add(x, z), 0)) is True
    assert session.ask(Gt(Add(x, z), 0)) is None


def test_a_lookup_without_a_negation_never_answers_false():
    session = Lookup().assume([Gt(x, 0), Not(Gt(y, 0))])
    assert session.ask(Gt(x, 0)) is True and session.ask(Not(Gt(y, 0))) is True
    for query in (Ne(x, 0), Not(Gt(x, 0)), Gt(y, 0)):
        assert session.ask(query) is None


def test_a_lookup_with_a_negation_answers_false_where_the_negation_of_the_query_is_a_fact():
    for engine in (Lookup(Not), Lookup(negation=Not)):
        session = engine.assume([Gt(x, 0), Not(Gt(y, 0))])
        assert session.ask(Gt(x, 0)) is True and session.ask(Not(Gt(y, 0))) is True
        assert session.ask(Not(Gt(x, 0))) is False and session.ask(Gt(y, 0)) is False
        assert session.ask(Ne(x, 0)) is None


def test_backward_chaining_without_a_negation_never_answers_false():
    for engine in (BackwardChaining(RULES), BackwardChaining(RULES, negation=None)):
        session = engine.assume([Gt(x, 0)])
        assert session.ask(Not(Le(x, 0))) is True
        assert session.ask(Le(x, 0)) is None


@pytest.mark.parametrize("engine", ENGINES)
def test_a_nested_session_knows_more_and_leaves_the_outer_session_unchanged(engine):
    outer = engine().assume([Gt(x, 0)])
    inner = outer.assume([Gt(y, 0)])
    assert (inner.ask(Gt(x, 0)), inner.ask(Gt(y, 0))) == (True, True)
    assert (outer.ask(Gt(x, 0)), outer.ask(Gt(y, 0))) == (True, None)
    del outer
    assert inner.ask(Gt(x, 0)) is True


@pytest.mark.parametrize("engine", ENGINES)
def test_facts_can_be_any_iterable_and_can_be_none_at_all(engine):
    for facts in ([Gt(x, 0)], (Gt(x, 0),), iter([Gt(x, 0)]), dict.fromkeys([Gt(x, 0)])):
        assert engine().assume(facts).ask(Gt(x, 0)) is True
    assert engine().assume([]).ask(Gt(x, 0)) is None


def test_rules_and_premises_can_be_any_iterable():
    engine = BackwardChaining(implies(iter([premise]), Q(i)) for premise in [P(i), P(following(i))])
    assert engine.assume([P(following(k))]).ask(Q(k)) is True


@pytest.mark.parametrize("unordered", [set, frozenset, type("Facts", (set,), {})])
def test_a_set_is_refused_because_it_has_no_order(unordered):
    name = "frozenset" if unordered is frozenset else "set"
    reason = f"got a {name}: pass a list or a tuple, because a {name} has no order"
    for engine in (Lookup(), BackwardChaining([])):
        for assume in (engine.assume, engine.assume([]).assume):
            for facts in (unordered(), unordered([P(k)])):
                with raises(f"assume expects expressions, {reason}"):
                    assume(facts)
    with raises(f"the premises of a rule must be expressions, {reason}"):
        implies(unordered([P(i), P(j)]), Q(i))
    with raises(f"BackwardChaining expects rules made by implies, {reason}"):
        BackwardChaining(unordered([implies([P(i)], Q(i))]))


@pytest.mark.parametrize("engine", ENGINES)
def test_a_session_answers_the_conditions_of_rewrite(engine):
    cancel = [rule(a / a, 1, when=Ne(a, 0))]
    session = engine().assume(Context(Ne(x, 0)).assumptions)
    assert rewrite(x / x, cancel, ask=session.ask) == literal_constant(1, NumberKind)
    assert rewrite(y / y, cancel, ask=session.ask) == y / y
    assert rewrite(x / x, cancel) == x / x


def test_rewrite_uses_what_backward_chaining_derives_and_a_lookup_does_not():
    cancel = [rule(a / a, 1, when=Ne(a, 0))]
    facts = [Gt(x, 0), Gt(y, 0)]
    e = (x + y) / (x + y)
    assert rewrite(e, cancel, ask=BackwardChaining(RULES).assume(facts).ask) == literal_constant(1, NumberKind)
    assert rewrite(e, cancel, ask=Lookup().assume(facts).ask) == e


def test_every_symbol_of_a_rule_stands_for_any_expression_and_a_symbol_of_a_fact_only_for_itself():
    engine = BackwardChaining([implies([P(i)], Q(i))])
    assert engine.assume([P(k)]).ask(Q(k)) is True
    assert engine.assume([P(i)]).ask(Q(k)) is None
    assert engine.assume([P(following(k))]).ask(Q(following(k))) is True


def test_a_symbol_that_only_the_premises_mention_is_found():
    engine = BackwardChaining([implies([Precedes(i, j), Precedes(j, k)], Precedes(i, k))])
    session = engine.assume([Precedes(k, m), Precedes(i, j), Precedes(j, k)])
    assert session.ask(Precedes(i, m)) is True
    assert session.ask(Precedes(m, i)) is None


def test_a_rule_without_premises_always_holds():
    session = BackwardChaining([implies([], Precedes(i, following(i)))]).assume([])
    assert session.ask(Precedes(following(k), following(following(k)))) is True
    assert session.ask(Precedes(following(k), k)) is None


def test_a_symbol_that_is_a_whole_conclusion_stands_only_for_expressions_of_its_kind():
    for engine in (BackwardChaining([implies([], i)]), BackwardChaining([implies([p], i)], negation=Not)):
        session = engine.assume([p])
        assert session.ask(k) is True and session.ask(following(k)) is True
        assert session.ask(q) is None and session.ask(P(k)) is None and session.ask(symbol("i", Other)) is None
    contradiction = BackwardChaining([implies([p], q)], negation=Not).assume([p])
    assert contradiction.ask(P(k)) is True and contradiction.ask(k) is None


def test_a_symbol_that_is_a_whole_premise_stands_only_for_expressions_of_its_kind():
    engine = BackwardChaining([implies([i], p)])
    assert engine.assume([k]).ask(p) is True and engine.assume([following(k)]).ask(p) is True
    assert engine.assume([q]).ask(p) is None and engine.assume([P(k)]).ask(p) is None


def test_a_symbol_bound_through_another_symbol_stands_only_for_expressions_of_its_kind():
    engine = BackwardChaining([implies([], Precedes(i, i)), implies([Precedes(j, m), m], p)])
    assert engine.assume([k]).ask(p) is True
    assert engine.assume([q]).ask(p) is None
    assert engine.assume([symbol("j", Other)]).ask(p) is None


@pytest.mark.parametrize("part", [
    pytest.param(lambda f: P(f(i)), id="head"),
    pytest.param(lambda f: declare_function("Has", f.kind, returns=BoolKind)(f), id="argument"),
    pytest.param(lambda f: f, id="whole"),
])
def test_a_rule_cannot_contain_a_symbol_for_a_function(part):
    e = part(symbol("f", following.kind))
    message = (
        "a rule cannot contain f yet: f is a symbol of FunctionKind((ItemOfInferenceTests,), ItemOfInferenceTests), "
        "and a symbol of a rule cannot stand for a function"
    )
    for premises, conclusion in (([p, e], q), ([p], e)):
        with raises(message, ValueError):
            implies(premises, conclusion)
    assert BackwardChaining([]).assume([e]).ask(e) is True


def test_a_proof_does_not_apply_a_function_that_takes_a_symbol_to_anything_else():
    At = declare_function("At", Symbol(Item), returns=BoolKind)
    f = symbol("f", At.kind)
    with pytest.raises(ValueError, match="^a rule cannot contain f yet: "):
        implies([f(i)], f(following(i)))
    session = BackwardChaining([implies([p], Not(q))], negation=At).assume([At(k), p])
    assert session.ask(k) is False
    assert session.ask(following(k)) is None and session.ask(q) is None


def test_a_function_is_the_head_only_of_what_it_is_applied_to():
    Has = declare_function("Has", following.kind, returns=BoolKind)
    session = BackwardChaining([implies([P(i)], Has(following)), implies([Has(following)], P(following(i)))]).assume([P(k)])
    assert session.ask(Has(following)) is True and session.ask(P(following(following(m)))) is True
    assert session.ask(P(symbol("g", following.kind)(k))) is None


def test_a_negation_can_be_an_expression_that_is_not_declared():
    negate = symbol("negate", Not.kind)
    for engine in (Lookup(negate), BackwardChaining([], negate)):
        assert engine.assume([negate(p)]).ask(p) is False
        assert engine.assume([Not(p)]).ask(p) is None


def test_a_rule_is_written_as_it_was_made():
    assert repr(RULES[1]) == "implies([Gt(a, 0), Gt(b, 0)], Gt(Add(a, b), 0))"
    assert repr(implies((), p)) == "implies([], p)"


def test_the_step_limit_makes_an_answer_unknown_and_never_false():
    engines = [BackwardChaining(RULES, negation=Not, max_steps=steps) for steps in range(200)]
    for query, answer in ((Ne(x + y, 0), True), (Le(x, 0), False)):
        answers = [engine.assume([Gt(x, 0), Gt(y, 0)]).ask(query) for engine in engines]
        first = answers.index(answer)
        assert first > 0
        assert answers == [None] * first + [answer] * (len(engines) - first)


CHAIN = [P(i), Precedes(i, k), Precedes(k, i), Q(i)]
FROM_P_TO_Q = [implies([premise], conclusion) for premise, conclusion in zip(CHAIN, CHAIN[1:])]


def answers_by_steps(rules, facts, query):
    return [BackwardChaining(rules, Not, max_steps=n).assume(facts).ask(query) for n in range(500)]


def without_repeats(answers):
    return [answer for answer, before in zip(answers, [..., *answers]) if answer is not before]


def test_where_a_query_and_its_negation_both_follow_the_answer_can_depend_on_the_steps():
    assert without_repeats(answers_by_steps(FROM_P_TO_Q, [P(m), Not(Q(m))], Q(m))) == [None, False, True]
    contradiction = [*FROM_P_TO_Q, implies([P(i)], Not(Q(i)))]
    assert without_repeats(answers_by_steps(contradiction, [P(m)], Q(m))) == [None, False, True]


def test_where_the_facts_and_rules_can_all_hold_more_steps_only_turn_none_into_an_answer():
    assert without_repeats(answers_by_steps(FROM_P_TO_Q, [P(m)], Q(m))) == [None, True]
    assert without_repeats(answers_by_steps(FROM_P_TO_Q, [P(m)], Not(Q(m)))) == [None, False]
    assert without_repeats(answers_by_steps(FROM_P_TO_Q, [Not(Q(m))], Q(m))) == [None, False]


def test_a_query_that_the_negation_does_not_apply_to_gets_all_of_the_steps():
    first, last = declare_constant("first", Item), declare_constant("last", Item)
    with_negation, without = (
        [BackwardChaining([implies([first], last)], negation, max_steps=n).assume([first]).ask(last) for n in range(60)]
        for negation in (Not, None)
    )
    assert with_negation == without
    assert without_repeats(without) == [None, True]


@pytest.mark.parametrize("premises", [[Gt(a, b), Gt(b, c)], [Gt(b, c), Gt(a, b)]], ids=["forwards", "backwards"])
@pytest.mark.parametrize("max_steps", [4, 100, 100_000])
def test_backward_chaining_answers_whatever_a_lookup_answers(premises, max_steps):
    facts = [Gt(x, 0), Not(Gt(y, 0)), Not(Not(Gt(z, 0)))]
    lookup = Lookup(Not).assume(facts)
    session = BackwardChaining([*RULES, implies(premises, Gt(a, c))], Not, max_steps=max_steps).assume(facts)
    for query, answer in [
        (Gt(x, 0), True), (Not(Gt(x, 0)), False), (Gt(y, 0), False), (Not(Gt(y, 0)), True), (Not(Not(Gt(y, 0))), False),
        (Not(Gt(z, 0)), False), (Not(Not(Not(Gt(z, 0)))), False),
    ]:
        assert (lookup.ask(query), session.ask(query)) == (answer, answer)


def test_an_endless_search_for_one_negation_does_not_hide_the_other():
    endless = [implies([Not(Not(P(following(i))))], Not(Not(P(i)))), implies([Not(P(following(i)))], Not(P(i)))]
    assert BackwardChaining(endless, negation=Not).assume([P(k)]).ask(Not(P(k))) is False


def test_an_answer_does_not_change_to_none_when_more_is_assumed():
    ways = {"r": ["l1 k1", "n1"], "l1": ["l2"], "l2": ["l3"], "l3": ["start"], "k1": ["h1"], "h1": ["h2"], "h2": ["start"],
            "n1": ["extra n2"], "n2": ["k1"]}
    constant = {name: declare_constant(name, BoolKind) for name in [*ways, "start", "extra"]}
    rules = [
        implies([constant[premise] for premise in premises.split()], constant[conclusion])
        for conclusion, each in ways.items() for premises in each
    ]
    session = BackwardChaining(rules).assume([constant["start"]])
    assert session.ask(constant["r"]) is True
    assert session.assume([constant["extra"]]).ask(constant["r"]) is True


def test_rules_that_lead_nowhere_reach_a_limit():
    session = BackwardChaining([implies([P(following(i))], P(i))], negation=Not).assume([])
    assert session.ask(P(k)) is None
    assert session.assume([P(k)]).ask(P(k)) is True


NOT_EXPRESSIONS = [
    pytest.param(3, "3", id="value"),
    pytest.param(True, "True", id="bool"),
    pytest.param(None, "None", id="None"),
    pytest.param(Item(3), "an object of type Literal", id="Literal"),
    pytest.param(Context(p)(p), "an object of type CExpr", id="CExpr"),
]


@pytest.mark.parametrize("value, written", NOT_EXPRESSIONS)
def test_only_expressions_are_facts_queries_and_parts_of_rules(value, written):
    for param in ENGINES:
        [engine] = param.values
        session = engine().assume([p])
        for assume in (engine().assume, session.assume):
            with raises(f"assume expects expressions, got {written}"):
                assume([q, value])
        with raises(f"ask expects an expression, got {written}"):
            session.ask(value)
        assert (session.ask(p), session.ask(q)) == (True, None)
    with raises(f"the premises of a rule must be expressions, got {written}"):
        implies([p, value], q)
    with raises(f"the conclusion of a rule must be an expression, got {written}"):
        implies([p], value)


@pytest.mark.parametrize("value, written", [
    param for param in NOT_EXPRESSIONS if param.values[0] is not None
])
def test_only_an_expression_is_a_negation(value, written):
    for make in (Lookup, lambda negation: BackwardChaining([], negation)):
        with raises(f"negation must be an expression, got {written}"):
            make(value)


@pytest.mark.parametrize("value, written", [
    (p, "an expression of kind BoolKind"), (rule(a + 0, a), "an object of type Rule"), (([p], q), "an object of type tuple"),
])
def test_only_what_implies_returns_is_a_rule(value, written):
    with raises(f"BackwardChaining expects rules made by implies, got {written}"):
        BackwardChaining([implies([p], q), value])


def test_a_single_expression_or_rule_is_not_a_list_of_them():
    for take in (Lookup().assume, Lookup().assume([]).assume, lambda e: implies(e, q), BackwardChaining):
        with raises("'exprcore.Expr' object is not iterable"):
            take(p)
    with raises("'exprcore.inference.Implication' object is not iterable"):
        BackwardChaining(implies([p], q))
    with raises("'Context' object is not iterable"):
        Lookup().assume(Context(p))


def test_an_error_while_reading_the_facts_reaches_the_caller():
    def facts():
        yield p
        raise ArithmeticError("no more facts")

    with raises("no more facts", ArithmeticError):
        Lookup().assume(facts())


def test_the_step_limit_is_a_count_given_by_its_name():
    with pytest.raises(TypeError) as refused:
        BackwardChaining([], max_steps="many")
    assert str(refused.value) == "'str' object cannot be interpreted as an integer"
    with pytest.raises(OverflowError) as refused:
        BackwardChaining([], max_steps=-1)
    assert str(refused.value) == "can't convert negative int to unsigned"
    with pytest.raises(TypeError, match="positional arguments"):
        BackwardChaining([], Not, 10)


def test_a_rule_cannot_contain_a_function_that_takes_a_symbol():
    Everywhere = declare_function("Everywhere", FunctionKind((NumberKind,), BoolKind), returns=BoolKind)
    bound = Everywhere(Lambda(a, Gt(a, 0)))
    message = (
        "a rule cannot contain Lambda yet: Lambda takes a symbol, "
        "and a rule holds for any expression in place of its symbols"
    )
    for premises, conclusion in (([bound], p), ([p], bound)):
        with raises(message, ValueError):
            implies(premises, conclusion)
    assert Lookup().assume([bound]).ask(bound) is True


def test_a_literal_is_the_same_only_as_a_literal_of_the_same_type():
    Mixed = declare_kind("MixedOfInferenceTests")
    for literal_type in (int, bool, float):
        declare_literal(literal_type, kind=Mixed)
    Holds = declare_function("Holds", Mixed, returns=BoolKind)
    values = [Holds(literal_constant(value, Mixed)) for value in (1, True, 1.0)]
    assert len({hash(e) for e in values}) == 1
    for engine in (Lookup(), BackwardChaining([]), BackwardChaining([implies([P(i)], Q(i))])):
        for fact in values:
            session = engine.assume([fact])
            assert [session.ask(e) for e in values] == [True if e is fact else None for e in values]
            assert session.assume(values).ask(fact) is True
