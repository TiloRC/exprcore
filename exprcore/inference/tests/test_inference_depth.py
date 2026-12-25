import os
import signal
import subprocess
import sys

import pytest

DEPTH = 100_000
SMALL_STACK = 256 * 1024
PRELUDE = f"""
import threading
from exprcore.core import Expr, Symbol, declare_function, declare_kind, declare_literal, literal_constant, symbols
from exprcore.essentials.booleans import BoolKind
from exprcore.inference import BackwardChaining, Lookup, implies

Item = declare_kind("Item")
declare_literal(list, kind=Item)
x, y = symbols("x y", Item)
f = declare_function("f", Item, returns=Item)
g = declare_function("g", Item, Item, returns=Item)
P, Q = (declare_function(name, Item, returns=BoolKind) for name in "PQ")
Not = declare_function("Not", BoolKind, returns=BoolKind)


def nested(depth, inner=x):
    for _ in range(depth):
        inner = f(inner)
    return inner


def doubled(times, inner=x):
    for _ in range(times):
        inner = g(inner, inner)
    return inner


def error_of(action):
    try:
        action()
    except (TypeError, ValueError) as error:
        return str(error)


def in_a_small_thread(result):
    threading.stack_size({SMALL_STACK})
    thread = threading.Thread(target=lambda: print(result()))
    thread.start()
    thread.join()


engines = [Lookup(Not), BackwardChaining([], Not), BackwardChaining([implies([P(x)], Q(x))], Not)]
"""


def run(code):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(path for path in sys.path if path)}
    done = subprocess.run([sys.executable, "-c", PRELUDE + code], capture_output=True, text=True, timeout=60, env=env)
    assert done.returncode >= 0, f"killed by {signal.Signals(-done.returncode).name}"
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_deep_facts_and_queries_are_answered_in_a_thread_with_a_small_stack():
    assert run(f"""
def answers():
    deep, other = P(nested({DEPTH})), P(nested({DEPTH}, y))
    sessions = [engine.assume([deep]) for engine in engines]
    return [[session.ask(e) for e in (P(nested({DEPTH})), Not(deep), other)] for session in sessions]
in_a_small_thread(answers)
""") == str([[True, False, None]] * 3)


def test_deep_expressions_in_rules_are_matched_in_a_thread_with_a_small_stack():
    assert run(f"""
def answers():
    rules = [implies([P(nested({DEPTH}))], Q(nested({DEPTH})))]
    session = BackwardChaining(rules, max_steps=10_000_000).assume([P(nested({DEPTH}, y))])
    return [session.ask(Q(nested({DEPTH}, y))), session.ask(Q(nested({DEPTH - 1}, y))), session.ask(Q(y))]
in_a_small_thread(answers)
""") == "[True, None, None]"


def test_a_deep_derivation_is_followed_in_a_thread_with_a_small_stack():
    assert run(f"""
def answers():
    session = BackwardChaining([implies([P(x)], P(f(x)))], max_steps=10_000_000).assume([P(y)])
    return [session.ask(P(nested(n, y))) for n in (10, {DEPTH})]
in_a_small_thread(answers)
""") == "[True, True]"


def test_rules_that_lead_nowhere_end_in_a_thread_with_a_small_stack():
    assert run("""
def answers():
    rules = [[implies([P(f(x))], P(x))], [implies([P(x)], P(f(x))), implies([P(x), Q(x)], Q(y))]]
    return [BackwardChaining(rule, Not, max_steps=1_000_000).assume([P(y), Not(Q(y))]).ask(Q(y)) for rule in rules]
in_a_small_thread(answers)
""") == "[False, False]"


def test_shared_parts_are_read_once():
    assert run("""
shared = doubled(200)
for engine in engines:
    print(engine.assume([P(shared)]).ask(P(shared)))
print(BackwardChaining([implies([P(shared)], Q(shared))]).assume([P(doubled(200, y))]).ask(Q(doubled(200, y))))
""").split() == ["True"] * 4


def test_a_rule_that_contains_a_large_expression_is_refused_with_a_short_message():
    about_lambda = (
        "a rule cannot contain Lambda yet: Lambda takes a symbol, "
        "and a rule holds for any expression in place of its symbols"
    )
    assert run("""
from exprcore.essentials.functions import Lambda
h = symbols("h", f.kind)[0]
print(error_of(lambda: implies([], Lambda(x, doubled(200)))))
print(error_of(lambda: implies([], P(h(doubled(200))))))
declare_literal(Expr, kind=Item)
print(error_of(lambda: implies([], Lambda(x, literal_constant(doubled(200), Item)))))
""").splitlines() == [
        about_lambda,
        "a rule cannot contain h yet: h is a symbol of FunctionKind((Item,), Item), "
        "and a symbol of a rule cannot stand for a function",
        about_lambda,
    ]


def test_a_value_that_is_refused_is_described_without_the_large_expressions_in_it():
    assert run("""
from exprcore.assumptions import Context
from exprcore.rewriting import rule
large = P(doubled(200))
refused = [[large], Context(large)(P(x)), rule(P(f(x)), P(x)), implies([large], large)]
for value in refused:
    print(error_of(lambda: Lookup().assume([value])))
    print(error_of(lambda: implies([], value)))
print(error_of(lambda: BackwardChaining([([large], large)])))
print(error_of(lambda: BackwardChaining([large])))
declare_literal(Expr, kind=Item)
print(error_of(lambda: BackwardChaining([P(literal_constant(large, Item))])))
print(error_of(lambda: Lookup({large})))
""").splitlines() == [
        message
        for name in ("list", "CExpr", "Rule", "Implication")
        for message in (
            f"assume expects expressions, got an object of type {name}",
            f"the conclusion of a rule must be an expression, got an object of type {name}",
        )
    ] + [
        "BackwardChaining expects rules made by implies, got an object of type tuple",
        "BackwardChaining expects rules made by implies, got an expression of kind BoolKind",
        "BackwardChaining expects rules made by implies, got an expression of kind BoolKind",
        "negation must be an expression, got an object of type set",
    ]


def test_long_names_and_values_are_cut_in_a_message():
    assert run("""
from exprcore.core import FunctionKind
from exprcore.essentials.functions import Lambda
long = "n" * 100_000
kind = declare_kind(long)
takes_a_symbol = declare_function(long, Symbol(Item), returns=BoolKind)
for action in [
    lambda: Lookup().assume([long]), lambda: Lookup().assume([10 ** 4000]), lambda: Lookup().assume([]).ask(long.encode()),
    lambda: Lookup().assume([type(long, (), {})()]), lambda: BackwardChaining([long]),
    lambda: BackwardChaining([symbols("s", kind)[0]]), lambda: implies([], takes_a_symbol(x)),
    lambda: implies([], symbols(long, FunctionKind((Item,), BoolKind))[0]),
    lambda: implies([], symbols("s", FunctionKind((kind,), BoolKind))[0]),
]:
    print(100 < len(error_of(action)) < 1000)
""").split() == ["True"] * 9


@pytest.mark.parametrize("build", [f"nested({DEPTH}, bad)", "doubled(200, bad)", "g(bad, doubled(200))"])
def test_reading_a_large_expression_ends_after_an_error(build):
    assert run(f"""
bad = literal_constant([], Item)
e = {build}
for engine in engines:
    session = engine.assume([P(x)])
    print(error_of(lambda: session.ask(P(e))), error_of(lambda: engine.assume([P(e)])), session.ask(P(x)), sep=", ")
""").splitlines() == ["unhashable literal in expression, unhashable literal in expression, True"] * 3
