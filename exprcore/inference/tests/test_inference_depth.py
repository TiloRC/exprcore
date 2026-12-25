import os
import signal
import subprocess
import sys

import pytest

DEPTH = 100_000
SMALL_STACK = 256 * 1024
PRELUDE = f"""
import threading
from exprcore.core import declare_function, declare_kind, declare_literal, literal_constant, symbols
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
    except TypeError as error:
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
""") == "[False, None]"


def test_shared_parts_are_read_once():
    assert run("""
shared = doubled(200)
for engine in engines:
    print(engine.assume([P(shared)]).ask(P(shared)))
print(BackwardChaining([implies([P(shared)], Q(shared))]).assume([P(doubled(200, y))]).ask(Q(doubled(200, y))))
""").split() == ["True"] * 4


@pytest.mark.parametrize("build", [f"nested({DEPTH}, bad)", "doubled(200, bad)", "g(bad, doubled(200))"])
def test_reading_a_large_expression_ends_after_an_error(build):
    assert run(f"""
bad = literal_constant([], Item)
e = {build}
for engine in engines:
    session = engine.assume([P(x)])
    print(error_of(lambda: session.ask(P(e))), error_of(lambda: engine.assume([P(e)])), session.ask(P(x)), sep=", ")
""").splitlines() == ["unhashable literal in expression, unhashable literal in expression, True"] * 3
