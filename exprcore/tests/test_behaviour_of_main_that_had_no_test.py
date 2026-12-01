import subprocess
import sys

import pytest

from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import declare_kind, set_operator
from exprcore.normalising import declare_properties
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Mul, Ne, NumberKind, Pow, pi

x, y, a = NumberKind("x"), NumberKind("y"), NumberKind("a")
TIMEOUT = 120


def test_rewrite_decides_the_condition_of_a_rule_as_written_without_normalising_it():
    two = NumberKind(2)
    assert rewrite(Mul(two, Pow(two, -1)), [rule(Mul(a, Pow(a, -1)), 1, when=Ne(a, 0))]) == Mul(two, Pow(two, -1))


@pytest.mark.xfail(
    sys.version_info < (3, 14), strict=True,
    reason="before 3.14 the has-a-value check recurses on the C stack and overflows a 256 KiB thread stack",
)
def test_a_product_with_zero_over_a_350_deep_chain_in_a_thread_with_a_small_stack_does_not_crash():
    program = (
        "import threading\n"
        "from exprcore.normalising import normalise\n"
        "from exprcore_numbers import Mul, NumberKind, sin\n"
        "e = NumberKind('x')\n"
        "for _ in range(350):\n"
        "    e = sin(e)\n"
        "threading.stack_size(256 * 1024)\n"
        "thread = threading.Thread(target=lambda: print(normalise(Mul(0, e))))\n"
        "thread.start()\n"
        "thread.join()\n"
    )
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=TIMEOUT, check=False)
    assert (result.returncode, result.stdout) == (0, "0\n"), result.stderr


@pytest.mark.xfail(strict=True, raises=pytest.fail.Exception, reason="issue #4: an expression has a truth value")
def test_the_truth_value_of_a_comparison_is_refused():
    with pytest.raises(TypeError):
        bool(x < y)


@pytest.mark.xfail(strict=True, raises=pytest.fail.Exception, reason="issue #4: set_operator does not check the function takes two arguments")
def test_set_operator_refuses_a_function_of_one_argument():
    K = declare_kind("MainUnchecked")
    f = declare_function("MainUnary", K, returns=K, domain=true)
    with pytest.raises(TypeError):
        set_operator(K, "+", f)


@pytest.mark.xfail(strict=True, raises=pytest.fail.Exception, reason="issue #42: a parameter named kind is shadowed by Expr.kind")
def test_a_parameter_named_like_an_attribute_of_an_expression_is_refused():
    with pytest.raises(ValueError):
        declare_function("MainShadowed", NumberKind("kind"), returns=NumberKind, domain=true)


@pytest.mark.xfail(strict=True, raises=pytest.fail.Exception, reason="issue #42: a symbol can have an empty name")
def test_a_symbol_with_an_empty_name_is_refused():
    with pytest.raises(ValueError):
        BoolKind("")


@pytest.mark.xfail(strict=True, raises=pytest.fail.Exception, reason="an identity element equal to the absorbing element is accepted")
def test_an_identity_element_equal_to_the_absorbing_element_is_refused():
    F = declare_function("MainContradictory", NumberKind, NumberKind, returns=NumberKind, domain=true)
    with pytest.raises(ValueError):
        declare_properties(F, identity_element=0, absorbing_element=0)


@pytest.mark.xfail(strict=True, raises=pytest.fail.Exception, reason="a rule whose pattern is a constant is accepted and never applies")
def test_a_rule_whose_pattern_is_a_constant_is_refused():
    with pytest.raises(ValueError):
        rule(pi, NumberKind(3))
