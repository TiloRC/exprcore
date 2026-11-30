import subprocess
import sys
from functools import cmp_to_key

import pytest

from exprcore._core import _compare_expressions, declare_kind
from exprcore.logic import true
from exprcore.normalising import normalise
from exprcore.properties import declare_properties, declare_property
from exprcore.property_steps import _no_copies_of_the_identity, _only_the_absorbing_element, step
from exprcore_numbers import BoolKind, Many, Mul, Ne, NumberKind, declare_function, log, sin

x, y = NumberKind("x"), NumberKind("y")


def outcome(e, known=None):
    try:
        return repr(normalise(e, known))
    except Exception as error:
        return f"raises {type(error).__name__}: {error}"


def numbers(name):
    return declare_function(name, Many(NumberKind), returns=NumberKind, domain=true)


def run(program):
    return subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=120)


def test_an_unhashable_literal_raises_the_error_of_the_set_that_holds_it():
    Listed = declare_kind("RegressionListed", literals=list)
    Join = declare_function("RegressionJoin", Many(Listed), returns=Listed, domain=true)
    declare_properties(Join, is_associative=True)
    message = "unhashable literal in expression"
    if sys.version_info >= (3, 14):
        message = f"cannot use 'tuple' as a set element ({message})"
    assert outcome(Join(Listed([1]), Listed("a"))) == f"raises TypeError: {message}"


def test_a_built_in_step_under_a_user_property_compares_a_value_that_is_not_an_expression():
    declare_property("regression_unit")
    step("regression_unit", per_argument=True)(_no_copies_of_the_identity)
    declare_property("regression_zero")
    step("regression_zero")(_only_the_absorbing_element)
    F, G = numbers("RegressionF"), numbers("RegressionG")
    declare_properties(F, is_associative=True, regression_unit=5)
    declare_properties(G, is_associative=True, regression_zero="z")
    assert (outcome(F(x, y)), outcome(G(x, y))) == ("RegressionF(x, y)", "RegressionG(x, y)")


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


def test_the_absorbing_step_compares_literals_with_equal_hashes():
    K = declare_kind("RegressionStrict", literals=Strict)
    H = declare_function("RegressionStrictH", Many(K), returns=K, domain=true)
    declare_properties(H, is_associative=True, absorbing_element=K(Strict(10)))
    assert outcome(H(K(Strict(1)), K(Strict(2)))) == "raises ArithmeticError: cannot compare 1 and 2"


def test_a_step_registered_by_known_applies_to_the_rest_of_the_node():
    declare_property("is_regression_late")
    H = numbers("RegressionLate")
    declare_properties(H, is_associative=True, identity_element=log(x), is_regression_late=True)
    registered = []

    def known(condition):
        if condition == Ne(x, 0) and not registered:
            registered.append(step("is_regression_late")(lambda head, args: args[:1]))
        return True

    assert outcome(H(log(x), y, x), known) == "y"


def test_deciding_whether_a_deep_expression_has_a_value():
    limit = sys.getrecursionlimit()
    e = x
    for _ in range(20_000):
        e = log(e)
    sys.setrecursionlimit(100_000)
    try:
        assert normalise(Mul(0, e)) == Mul(0, e)
    except RecursionError:
        assert sys.version_info < (3, 14)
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
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "x\n"), result.stderr


class PartlyOrdered:
    def __init__(self, k):
        self.k = k

    def __eq__(self, other):
        return self.k == other.k

    def __hash__(self):
        return self.k

    def __lt__(self, other):
        return {self.k, other.k} != {0, 3} and self.k < other.k

    def __repr__(self):
        return f"PartlyOrdered({self.k})"


def test_arguments_are_sorted_as_the_running_pythons_sorted_sorts_them():
    K = declare_kind("RegressionPartlyOrdered", literals=PartlyOrdered)
    H = declare_function("RegressionPartlyOrderedH", Many(K), returns=K, domain=true)
    declare_properties(H, is_commutative=True)
    args = [K(PartlyOrdered(k)) for k in (0, 1, 3, 1)]
    try:
        expected = repr(H(*sorted(args, key=cmp_to_key(_compare_expressions))))
    except ValueError as error:
        expected = f"raises ValueError: {error}"
    assert outcome(H(*args)) == expected


def stops(condition):
    raise StopIteration


@pytest.mark.parametrize("e, expected", [
    (log(x) * 0, "0"),
    ((log(x) + log(y)) * 0, "raises RuntimeError: generator raised StopIteration"),
    (log(x) * log(y) * 0, "0"),
    (log(x) + 0 * sin(log(y)), "raises RuntimeError: generator raised StopIteration"),
])
def test_a_known_that_raises_stop_iteration(e, expected):
    assert outcome(e, stops) == expected


def test_a_known_that_raises_stop_iteration_under_a_user_step():
    declare_property("regression_drops_first")
    step("regression_drops_first")(lambda head, args, value: args[1:])
    D = numbers("RegressionDrops")
    declare_properties(D, is_associative=True, regression_drops_first=True)
    assert outcome(D(log(x), y), stops) == "RegressionDrops"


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


def test_a_comparison_that_raises_stop_iteration_ends_the_groups():
    K = declare_kind("RegressionStops", literals=StopsWhenCompared)
    H = declare_function("RegressionStopsH", Many(K), returns=K, domain=true)
    I = declare_function("RegressionStopsI", Many(K), returns=K, domain=true)
    declare_properties(H, is_associative=True, identity_element=K(StopsWhenCompared(0)))
    declare_properties(I, is_associative=True, is_idempotent=True)
    one, two = K(StopsWhenCompared(1)), K(StopsWhenCompared(2))
    assert (outcome(H(one, two)), outcome(I(one, two))) == ("StopsWhenCompared(1)", "StopsWhenCompared(1)")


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
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "T(x, y)\nx\nx\n"), result.stderr


class EqualsOne:
    def __eq__(self, other):
        return 1

    def __hash__(self):
        return 1


def test_a_condition_that_normalises_to_a_value_equal_to_true_only_by_truthiness_does_not_hold():
    declare_property("is_regression_equal_to_one")
    step("is_regression_equal_to_one")(lambda head, args: [EqualsOne()])
    a = NumberKind("a")
    C = declare_function("RegressionEqualsOneC", NumberKind, NumberKind, returns=BoolKind, domain=true)
    declare_properties(C, is_regression_equal_to_one=True)
    F = declare_function("RegressionEqualsOneF", a, returns=NumberKind, domain=C(a, a))
    assert outcome(Mul(0, F(x))) == "Mul(0, RegressionEqualsOneF(x))"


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
    result = run(program)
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
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "Lambda(y, y) Lambda(y, y)(x)\n"), result.stderr


@pytest.mark.parametrize("flag", [1, "yes"])
def test_a_step_flag_that_is_not_a_bool_counts_by_its_truth(flag):
    name = f"is_regression_cancelled_by_a_copy_{type(flag).__name__}"
    declare_property(name)
    step(name, per_argument=flag)(lambda arg, copies: copies % 2)
    T = numbers(f"RegressionToggle_{type(flag).__name__}")
    declare_properties(T, is_associative=True, is_commutative=True, **{name: True})
    assert outcome(T(x, y, x)) == "y"


def test_a_property_name_with_a_lone_surrogate_is_declared():
    declare_property("regression_\ud800")
    step("regression_\ud800")(lambda head, args, value: args[:1])
    F = numbers("RegressionSurrogate")
    declare_properties(F, is_associative=True, **{"regression_\ud800": 1})
    assert outcome(F(F(x, y), x)) == "x"
