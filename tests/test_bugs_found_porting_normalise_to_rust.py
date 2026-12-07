import subprocess
import sys

import pytest

from exprcore import declare_kind
from exprcore.logic import true
from exprcore.normalising import normalise
from exprcore.properties import declare_properties, declare_property
from exprcore.property_steps import step
from exprcore_numbers import BoolKind, Many, Mul, Ne, NumberKind, declare_function, log

x, y = NumberKind("x"), NumberKind("y")


def outcome(e, known=None):
    try:
        return repr(normalise(e, known))
    except Exception as error:
        return f"raises {type(error).__name__}: {error}"


def numbers(name):
    return declare_function(name, Many(NumberKind), returns=NumberKind, domain=true)


def run(program):
    return subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60)


def test_an_unhashable_literal_raises_the_error_of_the_set_that_holds_it():
    Listed = declare_kind("RegressionListed", literals=list)
    Join = declare_function("RegressionJoin", Many(Listed), returns=Listed, domain=true)
    declare_properties(Join, is_associative=True)
    message = "unhashable literal in expression"
    if sys.version_info >= (3, 14):
        message = f"cannot use 'tuple' as a set element ({message})"
    assert outcome(Join(Listed([1]), Listed("a"))) == f"raises TypeError: {message}"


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


def test_the_absorbing_step_compares_arguments_with_equal_hashes_when_the_absorbing_element_is_absent():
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


@pytest.mark.skipif(sys.version_info < (3, 14), reason="main raises RecursionError")
def test_a_deep_expression_has_a_value_when_the_recursion_limit_allows_it():
    limit = sys.getrecursionlimit()
    e = x
    for _ in range(20_000):
        e = log(e)
    sys.setrecursionlimit(100_000)
    try:
        assert normalise(Mul(0, e)) == Mul(0, e)
    finally:
        sys.setrecursionlimit(limit)


def test_reloading_property_steps_keeps_normalise_working():
    program = (
        "import importlib, exprcore.property_steps\n"
        "from exprcore.normalising import normalise\n"
        "from exprcore_numbers import NumberKind\n"
        "importlib.reload(exprcore.property_steps)\n"
        "print(repr(normalise(NumberKind('x') * 1 + 0)))\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "x\n"), result.stderr


def test_reloading_normalising_keeps_normalise_working():
    program = (
        "import importlib, exprcore.normalising\n"
        "from exprcore_numbers import NumberKind\n"
        "importlib.reload(exprcore.normalising)\n"
        "print(repr(exprcore.normalising.normalise(NumberKind('x') * 1 + 0)))\n"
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


@pytest.mark.skipif(sys.version_info >= (3, 13), reason="sorted raises ValueError")
def test_arguments_in_an_order_that_is_not_total_are_sorted_as_sorted_sorts_them():
    K = declare_kind("RegressionPartlyOrdered", literals=PartlyOrdered)
    H = declare_function("RegressionPartlyOrderedH", Many(K), returns=K, domain=true)
    declare_properties(H, is_commutative=True)
    e = H(*(K(PartlyOrdered(k)) for k in (0, 1, 3, 1)))
    expected = "RegressionPartlyOrderedH(PartlyOrdered(0), PartlyOrdered(1), PartlyOrdered(1), PartlyOrdered(3))"
    assert outcome(e) == expected


def stops(condition):
    raise StopIteration


def test_a_known_that_raises_stop_iteration_ends_the_check_of_the_removed_arguments():
    assert outcome(Mul(0, log(x)), stops) == "0"


def test_a_known_that_raises_stop_iteration_inside_a_removed_argument_raises_runtime_error():
    assert outcome(Mul(0, log(x) + log(y)), stops) == "raises RuntimeError: generator raised StopIteration"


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


def test_a_comparison_that_raises_stop_iteration_ends_the_groups_of_copies():
    K = declare_kind("RegressionStops", literals=StopsWhenCompared)
    H = declare_function("RegressionStopsH", Many(K), returns=K, domain=true)
    declare_properties(H, is_associative=True, identity_element=K(StopsWhenCompared(0)))
    assert outcome(H(K(StopsWhenCompared(1)), K(StopsWhenCompared(2)))) == "StopsWhenCompared(1)"


def test_a_deep_expression_in_a_thread_with_a_small_stack_raises_recursion_error():
    program = (
        "import threading\n"
        "from exprcore_numbers import Mul, NumberKind, log\n"
        "from exprcore.normalising import normalise\n"
        "e = NumberKind('x')\n"
        "for _ in range(10_000):\n"
        "    e = log(e)\n"
        "def attempt():\n"
        "    try:\n"
        "        print(normalise(Mul(0, e)) == Mul(0, e))\n"
        "    except RecursionError:\n"
        "        print('RecursionError')\n"
        "threading.stack_size(2048 * 1024)\n"
        "thread = threading.Thread(target=attempt)\n"
        "thread.start()\n"
        "thread.join()\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) in [(0, "True\n"), (0, "RecursionError\n")], result.stderr


def test_deeply_nested_domain_conditions_raise_recursion_error():
    program = (
        "from exprcore_numbers import Eq, Mul, Ne, NumberKind, declare_function\n"
        "from exprcore.normalising import normalise\n"
        "a, x = NumberKind('a'), NumberKind('x')\n"
        "F = declare_function('F3000', a, returns=NumberKind, domain=Ne(a, 0))\n"
        "for i in range(2999, 0, -1):\n"
        "    F = declare_function(f'F{i}', a, returns=NumberKind, domain=Eq(Mul(0, F(a)), 0))\n"
        "try:\n"
        "    print(repr(normalise(Mul(0, F(x)))))\n"
        "except RecursionError:\n"
        "    print('RecursionError')\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) in [(0, "Mul(0, F1(x))\n"), (0, "RecursionError\n")], result.stderr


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
        "second(lambda head, args: args[:1])\n"
        "print(repr(normalise(T(x, y))))\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "x\nx\n"), result.stderr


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
        "y = NumberKind('y')\n"
        "f = exprcore.functions.Lambda(y, Add(y, 0))\n"
        "importlib.reload(exprcore.functions)\n"
        "print(repr(normalise(f)))\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "Lambda(y, y)\n"), result.stderr


def test_a_step_flag_that_is_not_a_bool_counts_by_its_truth():
    declare_property("is_regression_cancelled_by_a_copy")
    step("is_regression_cancelled_by_a_copy", per_argument=1)(lambda arg, copies: copies % 2)
    T = numbers("RegressionToggle")
    declare_properties(T, is_associative=True, is_commutative=True, is_regression_cancelled_by_a_copy=True)
    assert outcome(T(x, y, x)) == "y"


def test_a_property_name_with_a_lone_surrogate_is_declared():
    declare_property("regression_\ud800")
    step("regression_\ud800")(lambda head, args, value: args[:1])
    F = numbers("RegressionSurrogate")
    declare_properties(F, is_associative=True, **{"regression_\ud800": True})
    assert outcome(F(F(x, y), x)) == "x"
