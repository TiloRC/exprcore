import subprocess
import sys

import pytest

from exprcore._core import declare_kind
from exprcore.logic import true
from exprcore.normalising import _normalise_in_python, normalise
from exprcore.properties import declare_properties, declare_property
from exprcore.property_steps import _no_copies_of_the_identity, _only_the_absorbing_element, step
from exprcore_numbers import BoolKind, Many, Mul, Ne, NumberKind, declare_function, log, sin

x, y = NumberKind("x"), NumberKind("y")


def outcome(normaliser, e, known=None):
    try:
        return repr(normaliser(e, known))
    except Exception as error:
        return f"raises {type(error).__name__}: {error}"


def the_same(e, known=None):
    return outcome(normalise, e, known) == outcome(_normalise_in_python, e, known)


def numbers(name):
    return declare_function(name, Many(NumberKind), returns=NumberKind, domain=true)


declare_property("review_unit")
step("review_unit", per_argument=True)(_no_copies_of_the_identity)
declare_property("review_zero")
step("review_zero")(_only_the_absorbing_element)


def test_a_built_in_step_under_a_user_property_compares_a_value_that_is_not_an_expression():
    F, G = numbers("ReviewF"), numbers("ReviewG")
    declare_properties(F, is_associative=True, review_unit=5)
    declare_properties(G, is_associative=True, review_zero="z")
    assert the_same(F(x, y)) and the_same(G(x, y))


class Strict:
    def __init__(self, k):
        self.k = k

    def __eq__(self, other):
        if self.k != other.k:
            raise ArithmeticError(f"cannot compare {self.k} and {other.k}")
        return True

    def __hash__(self):
        return self.k // 10

    def __repr__(self):
        return f"Strict({self.k})"


def test_the_absorbing_step_builds_the_sets_that_compare_literals_with_equal_hashes():
    K = declare_kind("ReviewStrict", literals=Strict)
    H = declare_function("ReviewH", Many(K), returns=K, domain=true)
    declare_properties(H, is_associative=True, absorbing_element=K(Strict(10)))
    assert the_same(H(K(Strict(1)), K(Strict(2))))


def test_a_step_registered_by_known_applies_to_the_rest_of_the_node():
    declare_property("is_review_late")
    H = numbers("ReviewLate")
    declare_properties(H, is_associative=True, identity_element=log(x), is_review_late=True)
    registered = []

    def known(condition):
        if condition == Ne(x, 0) and not registered:
            registered.append(step("is_review_late")(lambda head, args: args[:1]))
        return True

    assert outcome(normalise, H(log(x), y, x), known) == "y"


def test_deciding_whether_a_deep_expression_has_a_value_does_not_overflow_the_stack():
    limit = sys.getrecursionlimit()
    e = x
    for _ in range(20_000):
        e = log(e)
    sys.setrecursionlimit(100_000)
    try:
        assert normalise(Mul(0, e)) == Mul(0, e)
    finally:
        sys.setrecursionlimit(limit)


@pytest.mark.parametrize("module", ["exprcore.property_steps", "exprcore.normalising"])
def test_reloading_a_module_keeps_normalise_working(module):
    program = (
        f"import importlib, exprcore.normalising, {module}\n"
        "from exprcore_numbers import NumberKind\n"
        f"importlib.reload({module})\n"
        "x = NumberKind('x')\n"
        "print(repr(exprcore.normalising.normalise(x * 1 + 0)))\n"
    )
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True)
    assert (result.returncode, result.stdout) == (0, "x\n"), result.stderr


@pytest.mark.parametrize("e", [log(x) * 0, (log(x) + log(y)) * 0, log(x) * log(y) * 0, log(x) + 0 * sin(log(y))])
def test_a_known_that_raises_stop_iteration_ends_the_check_as_in_main(e):
    def known(condition):
        raise StopIteration

    assert the_same(e, known)


class StopsWhenCompared:
    def __init__(self, k):
        self.k = k

    def __eq__(self, other):
        if {self.k, other.k} == {1, 2}:
            raise StopIteration
        return self.k == other.k

    def __hash__(self):
        return 0

    def __repr__(self):
        return f"StopsWhenCompared({self.k})"


def test_a_comparison_that_raises_stop_iteration_ends_the_groups_as_in_main():
    K = declare_kind("ReviewStops", literals=StopsWhenCompared)
    H = declare_function("ReviewStopsH", Many(K), returns=K, domain=true)
    declare_properties(H, is_associative=True, identity_element=K(StopsWhenCompared(0)))
    assert the_same(H(K(StopsWhenCompared(1)), K(StopsWhenCompared(2))))


def run(program):
    return subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=120)


def test_deeply_nested_domains_in_a_thread_with_a_small_stack_do_not_crash():
    program = (
        "import threading\n"
        "from exprcore_numbers import Eq, Mul, Ne, NumberKind, declare_function, log\n"
        "from exprcore.normalising import normalise\n"
        "a, x = NumberKind('a'), NumberKind('x')\n"
        "F = declare_function('F300', a, returns=NumberKind, domain=Ne(a, 0))\n"
        "for i in range(299, 0, -1):\n"
        "    F = declare_function(f'F{i}', a, returns=NumberKind, domain=Eq(Mul(0, F(a)), 0))\n"
        "e = x\n"
        "for _ in range(3000):\n"
        "    e = log(e)\n"
        "def attempt():\n"
        "    for case in [Mul(0, F(x)), Mul(0, e)]:\n"
        "        try:\n"
        "            normalise(case)\n"
        "        except RecursionError:\n"
        "            pass\n"
        "    print('survived')\n"
        "threading.stack_size(256 * 1024)\n"
        "thread = threading.Thread(target=attempt)\n"
        "thread.start()\n"
        "thread.join()\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "survived\n"), result.stderr


def test_replacing_a_step_whose_finaliser_calls_normalise_does_not_deadlock():
    program = (
        "from exprcore_numbers import Many, NumberKind, declare_function\n"
        "from exprcore.logic import true\n"
        "from exprcore.normalising import normalise\n"
        "from exprcore.properties import declare_properties, declare_property\n"
        "from exprcore.property_steps import step\n"
        "x, y = NumberKind('x'), NumberKind('y')\n"
        "declare_property('is_twice')\n"
        "T = declare_function('T', Many(NumberKind), returns=NumberKind, domain=true)\n"
        "declare_properties(T, is_associative=True, is_twice=True)\n"
        "first, second = step('is_twice'), step('is_twice')\n"
        "class Bomb:\n"
        "    def __del__(self):\n"
        "        print(repr(normalise(T(x, y))))\n"
        "def with_bomb():\n"
        "    bomb = Bomb()\n"
        "    return lambda head, args: bomb and args\n"
        "first(with_bomb())\n"
        "print(repr(normalise(T(x, y))))\n"
        "second(lambda head, args: args[:1])\n"
        "print(repr(normalise(T(x, y))))\n"
    )
    assert run(program).stdout == "T(x, y)\nx\nx\n"


class EqualsOne:
    def __eq__(self, other):
        return 1

    def __hash__(self):
        return 1


def test_a_condition_that_normalises_to_a_value_equal_to_true_only_by_truthiness_does_not_hold():
    declare_property("is_review_equal_to_one")
    step("is_review_equal_to_one")(lambda head, args: [EqualsOne()])
    a = NumberKind("a")
    C = declare_function("ReviewEqualsOneC", NumberKind, NumberKind, returns=BoolKind, domain=true)
    declare_properties(C, is_review_equal_to_one=True)
    F = declare_function("ReviewEqualsOneF", a, returns=NumberKind, domain=C(a, a))
    assert outcome(normalise, Mul(0, F(x))) == "Mul(0, ReviewEqualsOneF(x))"
    assert the_same(Mul(0, F(x)))


def test_reloading_the_domains_module_uses_the_new_domain_table():
    program = (
        "import importlib, exprcore.domains\n"
        "from exprcore_numbers import Mul, NumberKind, declare_function\n"
        "from exprcore.logic import true\n"
        "from exprcore.normalising import normalise\n"
        "importlib.reload(exprcore.domains)\n"
        "F = declare_function('F', NumberKind, returns=NumberKind, domain=true)\n"
        "print(repr(normalise(Mul(0, F(NumberKind('x'))))))\n"
    )
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True)
    assert (result.returncode, result.stdout) == (0, "0\n"), result.stderr


def test_reloading_the_functions_module_forgets_the_lambdas_made_before():
    program = (
        "import importlib, exprcore.functions\n"
        "from exprcore_numbers import Add, NumberKind\n"
        "from exprcore.normalising import normalise\n"
        "x, y = NumberKind('x'), NumberKind('y')\n"
        "f = exprcore.functions.Lambda(y, Add(y, 0))\n"
        "importlib.reload(exprcore.functions)\n"
        "print(repr(normalise(f)), repr(normalise(f(x))))\n"
    )
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True)
    assert (result.returncode, result.stdout) == (0, "Lambda(y, y) Lambda(y, y)(x)\n"), result.stderr


@pytest.mark.parametrize("cycle", [31, 32, 33, 50, 200])
def test_a_list_seen_many_passes_ago_ends_the_steps_as_in_main(cycle):
    declare_property(f"review_cycling_{cycle}")
    calls = []

    @step(f"review_cycling_{cycle}", per_argument=True)
    def cycle_copies(arg, copies, value):
        calls.append(copies)
        return copies % cycle + 1 if arg == x else copies

    C = numbers(f"ReviewCycling{cycle}")
    declare_properties(C, is_associative=True, **{f"review_cycling_{cycle}": True})
    in_rust = outcome(normalise, C(x, y)), list(calls)
    calls.clear()
    assert in_rust == (outcome(_normalise_in_python, C(x, y)), calls)
    assert len(in_rust[1]) > cycle


@pytest.mark.parametrize("flag", [1, "yes", [0]])
@pytest.mark.parametrize("commutative_only", [False, True])
def test_a_step_flag_that_is_not_a_bool_counts_by_its_truth(flag, commutative_only):
    name = f"is_review_cancelled_by_a_copy_{type(flag).__name__}_{commutative_only}"
    declare_property(name)
    step(name, commutative_only=commutative_only and flag, per_argument=flag)(lambda arg, copies: copies % 2)
    T = numbers(f"ReviewToggle_{type(flag).__name__}_{commutative_only}")
    declare_properties(T, is_associative=True, is_commutative=True, **{name: True})
    assert outcome(normalise, T(x, y, x)) == "y"
    assert the_same(T(x, y, x))


def test_property_names_with_lone_surrogates_are_declared_and_kept_apart():
    declare_property("review_\ud800")
    declare_property("review_\ud801")
    step("review_\ud800")(lambda head, args, value: args[:1])
    F, G = numbers("ReviewSurrogateF"), numbers("ReviewSurrogateG")
    declare_properties(F, is_associative=True, **{"review_\ud800": 1})
    declare_properties(G, is_associative=True, **{"review_\ud801": 1})
    assert (outcome(normalise, F(F(x, y), x)), outcome(normalise, G(G(x, y), x))) == ("x", "ReviewSurrogateG(x, y, x)")
    assert the_same(F(F(x, y), x)) and the_same(G(G(x, y), x))
