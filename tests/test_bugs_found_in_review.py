import subprocess
import sys

import pytest

from exprcore._core import declare_kind
from exprcore.logic import true
from exprcore.normalising import _normalise_in_python, normalise
from exprcore.properties import declare_properties, declare_property
from exprcore.property_steps import _no_copies_of_the_identity, _only_the_absorbing_element, step
from exprcore_numbers import Many, Mul, Ne, NumberKind, declare_function, log, sin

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
