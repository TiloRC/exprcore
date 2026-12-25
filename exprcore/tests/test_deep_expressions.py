import os
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from exprcore.rewriting import rewrite, rule
from exprcore_numbers import (
    Add, Lambda, NumberKind, declare_function, declare_kind, declare_literal, literal_constant, sin, symbol, symbols,
)
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.lean import to_lean

DEPTH = 100_000
REWRITE_DEPTH = 1_000
SHALLOW = 100
WIDTH = 100_000
COST_DEPTH = 1_000
TIMEOUT = 60
PR_SET_DUMPABLE = 4

PRELUDE = f"""
import ctypes, sys
if sys.platform == "linux":
    ctypes.CDLL(None).prctl({PR_SET_DUMPABLE}, 0, 0, 0, 0)
from exprcore.core import _compare_expressions as compare_expressions, symbol, symbols
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Add, Lambda, NumberKind, cos, sin
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.lean import to_lean
x, y, z = symbols("x y z", NumberKind)


def left(n, inner=x, outer=x):
    e = inner
    for _ in range(n - 1):
        e = Add(e, x)
    return Add(e, outer)


def right(n, inner=x, outer=x):
    e = inner
    for _ in range(n - 1):
        e = Add(x, e)
    return Add(outer, e)


def nested_sin(n, inner=x, outer=sin):
    e = inner
    for _ in range(n - 1):
        e = sin(e)
    return outer(e)


def left_with_plus(n):
    e = x
    for _ in range(n):
        e = e + x
    return e


def right_with_plus(n):
    e = x
    for _ in range(n):
        e = x + e
    return e


chain = {{"left": left, "right": right, "sin": nested_sin}}
with_plus = {{"left": left_with_plus, "right": right_with_plus}}
other_outer = {{"left": y, "right": y, "sin": cos}}
"""

TOP = {"left": "Add 2 NumberKind False", "right": "Add 2 NumberKind False", "sin": "sin 1 NumberKind False"}
TOP_OF = "print(e.head, len(e.args), e.kind, e.is_atom)"

OPERATIONS = {
    "build": ("e = chain[shape](n)\n" + TOP_OF, TOP),
    "build with +": ("e = with_plus[shape](n)\n" + TOP_OF, TOP),
    "free": (
        "def build_and_drop():\n    e = chain[shape](n)\n    del e\nbuild_and_drop()\nprint('freed')",
        "freed",
    ),
    "hash": ("e = chain[shape](n)\nprint(hash(e) == hash(e))", "True"),
    "dict key": ("e = chain[shape](n)\nprint({e: 'found'}[e])", "found"),
    "set member": ("e = chain[shape](n)\nprint(e in {e})", "True"),
    "e == e": ("e = chain[shape](n)\nprint(e == e)", "True"),
    "equal chains": ("print(chain[shape](n) == chain[shape](n))", "True"),
    "differ innermost": ("print(chain[shape](n) == chain[shape](n, inner=y))", "False"),
    "differ outermost": (
        "print(chain[shape](n) == chain[shape](n, outer=other_outer[shape]))",
        "False",
    ),
    "order": ("print(compare_expressions(chain[shape](n), chain[shape](n, inner=y)))", "-1"),
    "repr": ("e = chain[shape](n)\nprint(len(repr(e)) > n)", "True"),
    "str": ("e = chain[shape](n)\nprint(len(str(e)) > n)", "True"),
    "rewrite": ("e = chain[shape](n)\nprint(rewrite(e, rules).kind)", "NumberKind"),
    "to_lean": ("e = chain[shape](n)\nprint(len(to_lean(e)) > n)", "True"),
    "rule": ("e = chain[shape](n)\nprint(type(rule(Add(e, z), z)).__name__)", "Rule"),
    "Lambda": ("e = chain[shape](n)\nprint(Lambda(z, e).args[1] is e)", "True"),
}

REWRITE = "rewrite recurses in Python: RecursionError from depth ~1e3"
TO_LEAN = "to_lean recurses in Python: RecursionError from depth ~1e3"
FAILS_TODAY = {
    "rewrite": REWRITE,
    "to_lean": TO_LEAN,
}
CRASHES_TODAY = {}


def depth_of(operation):
    return REWRITE_DEPTH if operation == "rewrite" else DEPTH


def shapes_of(operation):
    return ["left", "right"] if operation == "build with +" else ["left", "right", "sin"]


def cases(operations, failing):
    for operation in operations:
        for shape in shapes_of(operation):
            reason = failing.get((operation, shape), failing.get(operation))
            marks = [pytest.mark.xfail(strict=True, reason=reason)] if reason else []
            yield pytest.param((operation, shape), marks=marks, id=f"{operation}-{shape}")


WORKS = list(cases(OPERATIONS, FAILS_TODAY))
DOES_NOT_CRASH = list(cases(
    ["hash", "equal chains", "differ innermost", "order", "repr", "str", "rewrite", "to_lean"],
    CRASHES_TODAY,
))


def run(snippet):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    try:
        done = subprocess.run(
            [sys.executable, "-c", PRELUDE + snippet],
            capture_output=True, text=True, timeout=TIMEOUT, env=env,
        )
    except subprocess.TimeoutExpired:
        return f"timed out after {TIMEOUT}s"
    if done.returncode < 0:
        return f"killed by {signal.Signals(-done.returncode).name}"
    if done.returncode == 1 and "Traceback" in done.stderr:
        return "raised " + done.stderr.strip().splitlines()[-1][:200]
    if done.returncode:
        return f"exited with status {done.returncode}"
    return done.stdout.strip()


def snippet_for(operation, shape):
    return f"shape = {shape!r}\nn = {depth_of(operation)}\n" + OPERATIONS[operation][0] + "\n"


@pytest.fixture(scope="module")
def outcomes():
    every = {param.values[0] for param in WORKS + DOES_NOT_CRASH}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {case: pool.submit(run, snippet_for(*case)) for case in every}
        yield futures
        for future in futures.values():
            future.cancel()


def crashed(result):
    return result.startswith(("killed by", "timed out", "exited with status"))


@pytest.mark.parametrize("case", DOES_NOT_CRASH)
def test_does_not_crash(case, outcomes):
    operation, shape = case
    result = outcomes[case].result()
    assert not crashed(result), f"{operation} of a {shape} chain at depth {depth_of(operation)}: {result}"


@pytest.mark.parametrize("case", WORKS)
def test_works(case, outcomes):
    operation, shape = case
    expected = OPERATIONS[operation][1]
    if isinstance(expected, dict):
        expected = expected[shape]
    result = outcomes[case].result()
    assert result == expected, f"{operation} of a {shape} chain at depth {depth_of(operation)}: {result}"


SMALL_STACK = 256 * 1024
IN_A_SMALL_THREAD = f"""
import threading
threading.stack_size({SMALL_STACK})
thread = threading.Thread(target=lambda: print(result()))
thread.start()
thread.join()
"""


@pytest.mark.parametrize("result, expected", [
    ("chain[shape](n) == chain[shape](n)", "True"),
    ("compare_expressions(chain[shape](n), chain[shape](n))", "0"),
    ("compare_expressions(chain[shape](n), chain[shape](n, inner=y))", "-1"),
])
@pytest.mark.parametrize("shape", ["left", "right", "sin"])
def test_deep_chains_are_compared_in_a_thread_with_a_small_stack(shape, result, expected):
    snippet = f"shape = {shape!r}\nn = {DEPTH}\nresult = lambda: {result}\n"
    assert run(snippet + IN_A_SMALL_THREAD) == expected


@pytest.mark.parametrize("wrap", ["literal_constant(e, Quote)", "literal_constant(Quoted(Quote(e)), Quoted)"])
def test_nested_literals_of_expressions_can_be_freed(wrap):
    assert run(f"""
from exprcore.core import Expr, Literal, declare_kind, declare_literal, literal_constant
Quote, Quoted = declare_kind("Quote"), declare_kind("Quoted")
declare_literal(Expr, kind=Quote)
declare_literal(Literal, kind=Quoted)
def build_and_drop():
    e = x
    for _ in range({DEPTH}):
        e = {wrap}
build_and_drop()
print("freed")
""") == "freed"


DOUBLINGS = 200
DOUBLED = f"""
def doubled(inner=x):
    e = inner
    for _ in range({DOUBLINGS}):
        e = Add(e, e)
    return e


"""


@pytest.mark.parametrize("result, expected", [
    ("doubled() == doubled()", "True"),
    ("compare_expressions(doubled(), doubled())", "0"),
    ("compare_expressions(doubled(), doubled(inner=y))", "-1"),
    ("compare_expressions(Add(doubled(), y), Add(doubled(), x))", "1"),
    ("compare_expressions(Add(doubled(), x), Add(doubled(), x, x))", "-1"),
])
def test_a_pair_of_shared_subtrees_is_compared_once(result, expected):
    assert run(f"{DOUBLED}print({result})") == expected


QUOTED = f"""
from exprcore.core import Expr, declare_function, declare_kind, declare_literal, literal_constant
Quote = declare_kind("Quote")
declare_literal(Expr, kind=Quote)
pair = declare_function("pair", Quote, Quote, returns=Quote)
def nested(inner=x):
    e = literal_constant(inner, Quote)
    for _ in range({DEPTH}):
        e = literal_constant(e, Quote)
    return e
def doubled(inner=x):
    e = literal_constant(inner, Quote)
    for _ in range({DOUBLINGS}):
        e = literal_constant(pair(e, e), Quote)
    return e
"""


@pytest.mark.parametrize("result, expected", [
    ("nested() == nested()", "True"),
    ("nested() == nested(y)", "False"),
    ("doubled() == doubled()", "True"),
    ("compare_expressions(nested(), nested())", "0"),
    ("compare_expressions(doubled(), doubled())", "0"),
])
def test_literals_that_hold_expressions_are_compared_like_subtrees(result, expected):
    assert run(f"{QUOTED}print({result})") == expected


x, y, z = symbols("x y z", NumberKind)


def left(n, inner=x):
    e = inner
    for _ in range(n):
        e = Add(e, x)
    return e


def nested_sin(n, inner=x):
    e = inner
    for _ in range(n):
        e = sin(e)
    return e


@pytest.mark.parametrize("build", [left, nested_sin])
def test_shallow_chains(build):
    e = build(SHALLOW)
    assert {e: 1}[build(SHALLOW)] == 1
    assert e == build(SHALLOW)
    assert e != build(SHALLOW, inner=y)
    assert len(repr(e)) == len(str(e)) > SHALLOW
    assert rewrite(e, rules).kind is NumberKind
    assert len(to_lean(e)) > SHALLOW
    assert rule(Add(e, z), z).pattern.args[0] is e


@pytest.fixture(scope="module")
def wide():
    return Add(x, *(symbol(f"x{i}", NumberKind) for i in range(WIDTH - 2)), x)


@pytest.fixture(scope="module")
def wide_twin():
    return Add(x, *(symbol(f"x{i}", NumberKind) for i in range(WIDTH - 2)), x)


def test_wide_top(wide):
    assert (wide.head, len(wide.args), wide.kind, wide.is_atom) == (Add, WIDTH, NumberKind, False)


def test_wide_hash(wide, wide_twin):
    assert hash(wide) == hash(wide_twin)
    assert {wide: "found"}[wide_twin] == "found"
    assert wide_twin in {wide}


def test_wide_equality(wide, wide_twin):
    assert wide == wide
    assert wide == wide_twin
    assert wide != Add(x, *wide.args[1:-1], y)
    assert wide != Add(y, *wide.args[1:])


def test_wide_repr(wide):
    assert len(repr(wide)) == len(str(wide)) > WIDTH


def test_wide_to_lean(wide):
    assert len(to_lean(wide)) > WIDTH


def test_wide_lambda(wide):
    assert Lambda(z, wide).args[1] is wide


class Tally:
    hashed = 0

    def __hash__(self):
        Tally.hashed += 1
        return 0


TallyKind = declare_kind("TallyKind")
declare_literal(Tally, kind=TallyKind)
grow = declare_function("grow", TallyKind, returns=TallyKind)


def test_hashing_every_subterm_of_a_chain_is_linear():
    subterms = [literal_constant(Tally(), TallyKind)]
    for _ in range(COST_DEPTH - 1):
        subterms.append(grow(subterms[-1]))
    Tally.hashed = 0
    for e in subterms:
        hash(e)
    assert Tally.hashed < 10, (
        f"hashing the {COST_DEPTH} subterms of a chain hashed its innermost leaf {Tally.hashed} times"
    )
