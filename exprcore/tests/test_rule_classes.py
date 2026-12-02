import pytest

from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Many
from exprcore.rewriting import flat, rule, rule_class, unordered
from exprcore_logic import And, Not
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, log, pi
from exprcore_numbers.arithmetic_rules import rules

x, a, b, p = NumberKind("x"), NumberKind("a"), NumberKind("b"), BoolKind("p")

FIXED_SHAPE = [Pow(Pow(x, a), b), Pow(a, 1), Pow(a, a), log(Pow(a, b)), Not(Not(p)), pi]
ONE_ARGUMENT = [Add(a, 0), Add(0, a), Mul(a, Pow(b, 0)), Mul(a, log(1)), And(p, true)]
SHARED_VARIABLE = [Add(a, a), And(p, Not(p)), And(Not(p), p), Mul(a, Pow(a, -1)), Mul(log(a), Pow(a, a))]
OTHER = [
    Add(a, b), Add(a, b, 0), Add(a, a, a), Add(0, 1), Add(Pow(a, 2), 0), Add(a, Mul(-1, a)), Add(a, Mul(2, b)),
    Mul(a, Pow(b, a)), Mul(Pow(a, b), Pow(a, 2)), Mul(Pow(a, 2), Pow(b, 2)), log(Mul(a, b)), Pow(Add(a, 0), b),
]


@pytest.mark.parametrize(
    "patterns, expected",
    [(FIXED_SHAPE, "fixed_shape"), (ONE_ARGUMENT, "one_argument"), (SHARED_VARIABLE, "shared_variable"), (OTHER, "other")],
)
def test_the_class_of_a_rule_is_read_from_its_pattern(patterns, expected):
    for pattern in patterns:
        assert rule_class(rule(pattern, true if pattern.kind is BoolKind else 0)) == expected, pattern


def test_the_class_does_not_depend_on_the_replacement_or_the_condition():
    assert rule_class(rule(Pow(a, 0), 1, when=Ne(a, 0))) == "fixed_shape"
    assert rule_class(rule(Add(a, 0), Add(a, a, a))) == "one_argument"


def test_the_classes_of_the_arithmetic_rules():
    assert {r.name: rule_class(r) for r in rules} == {
        "add_identity": "one_argument", "add_self": "shared_variable", "add_inverse": "other",
        "mul_identity": "one_argument", "mul_absorbing": "one_argument", "mul_inverse": "shared_variable",
        "pow_one": "fixed_shape", "pow_zero": "fixed_shape", "exp_log": "fixed_shape",
    }


def test_a_function_that_is_only_flat_or_only_unordered_is_matched_with_search():
    Chain = declare_function("ChainOfRuleClasses", Many(NumberKind), returns=NumberKind, domain=true)
    Pair = declare_function("PairOfRuleClasses", NumberKind, NumberKind, returns=NumberKind, domain=true)
    flat(Chain)
    unordered(Pair)
    assert rule_class(rule(Chain(a, 0), a)) == "other"
    assert rule_class(rule(Pair(a, 0), a)) == "other"
    assert rule_class(rule(Pow(Pair(a, 0), b), a)) == "other"
