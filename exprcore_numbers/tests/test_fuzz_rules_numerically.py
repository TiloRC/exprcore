import itertools
import random
from fractions import Fraction

import pytest

import exprcore_logic as logic
from exprcore.assumptions import false, true
from exprcore.core import Many
from exprcore.rewriting import rule
from exprcore_numbers import (
    Abs, Add, E, Eq, Ge, Gt, I, Le, Lt, Mul, Ne, NumberKind, Pow, conjugate, cos, exp, im, log, pi, re, sign,
    sin, tan,
)
from exprcore_numbers.arithmetic_rules import rules as arithmetic_rules
from exprcore_numbers.complex_rules import rules as complex_rules

pytestmark = pytest.mark.fuzz

ALL_RULES = arithmetic_rules + complex_rules
NO_VALUE = None
DIGITS = 60


@pytest.fixture(scope="module")
def mp():
    mpmath = pytest.importorskip("mpmath")
    mpmath.mp.dps = 2 * DIGITS
    return mpmath


def chosen_points(mp):
    tiny, huge = mp.mpf(10) ** -30, mp.mpf(10) ** 30
    reals = [0, 1, -1, 2, -3, mp.mpf(1) / 2, -mp.mpf(1) / 3, tiny, -tiny, huge, -huge, mp.pi]
    points = [mp.mpc(r) for r in reals]
    points += [mp.mpc(0, r) for r in reals if r != 0]
    points += [mp.mpc(1, 1), mp.mpc(-1, -1), mp.mpc(-2, 3), mp.mpc(3, -4)]
    points += [mp.mpc(-1, tiny), mp.mpc(-1, -tiny), mp.mpc(-huge, tiny), mp.mpc(tiny, -huge)]
    return points


def random_points(mp, rng, count):
    def coordinate():
        return rng.choice([0, 1, -1]) * mp.mpf(rng.uniform(0.1, 10)) * mp.mpf(10) ** rng.randint(-20, 20)

    return [mp.mpc(coordinate(), coordinate()) for _ in range(count)]


def strict(function):
    def apply(*args):
        return NO_VALUE if any(arg is NO_VALUE for arg in args) else function(*args)

    return apply


def comparison(holds):
    def compare(lhs, rhs):
        return NO_VALUE if lhs.imag != 0 or rhs.imag != 0 else holds(lhs.real, rhs.real)

    return compare


def numerical_meanings(mp):
    def power(base, exponent):
        if base == 0:
            return mp.mpc(0) if exponent.real > 0 else NO_VALUE
        return mp.exp(exponent * mp.log(base))

    def sign_of(z):
        return mp.mpc(0) if z == 0 else z / abs(z)

    return {
        Add: lambda *terms: mp.fsum(terms),
        Mul: lambda *factors: mp.fprod(factors),
        Pow: power,
        sin: mp.sin,
        cos: mp.cos,
        tan: lambda z: NO_VALUE if mp.cos(z) == 0 else mp.tan(z),
        exp: mp.exp,
        log: lambda z: NO_VALUE if z == 0 else mp.log(z),
        re: lambda z: mp.mpc(z.real),
        im: lambda z: mp.mpc(z.imag),
        Abs: lambda z: mp.mpc(abs(z)),
        sign: sign_of,
        conjugate: mp.conj,
        Eq: lambda lhs, rhs: lhs == rhs,
        Ne: lambda lhs, rhs: lhs != rhs,
        Lt: comparison(lambda lhs, rhs: lhs < rhs),
        Gt: comparison(lambda lhs, rhs: lhs > rhs),
        Le: comparison(lambda lhs, rhs: lhs <= rhs),
        Ge: comparison(lambda lhs, rhs: lhs >= rhs),
        logic.And: lambda *conditions: all(conditions),
        logic.Or: lambda *conditions: any(conditions),
        logic.Not: lambda condition: not condition,
    }


def numerical_value(e, values_of_variables, meanings, mp):
    if e.is_symbol:
        return values_of_variables[e]
    if e.is_literal:
        return mp.mpc(mp.mpf(e.value.numerator) / e.value.denominator) if isinstance(e.value, Fraction) else mp.mpc(e.value)
    if e.is_constant:
        constants = {I: mp.mpc(0, 1), pi: mp.mpc(mp.pi), E: mp.mpc(mp.e), true: True, false: False}
        return constants[e]
    args = []
    for arg in e.args:
        value = numerical_value(arg, values_of_variables, meanings, mp)
        if arg.is_symbol and arg.kind.family is Many:
            args.extend(value)
        else:
            args.append(value)
    return strict(meanings[e.head])(*args)


def agree(lhs, rhs, mp):
    return abs(lhs - rhs) <= mp.mpf(10) ** (20 - DIGITS) * (1 + abs(lhs) + abs(rhs))


def assignments(checked_rule, points, rng):
    choices = []
    for variable in checked_rule.variables:
        own = points if variable in checked_rule.erased else points + [NO_VALUE]
        if variable.kind.family is Many:
            own = [list(rng.sample(points, k)) for k in range(4) for _ in range(5)]
        choices.append(own)
    combinations = list(itertools.product(*choices))
    if len(combinations) > 5000:
        combinations = rng.sample(combinations, 5000)
    return [dict(zip(checked_rule.variables, combination)) for combination in combinations]


def disagreements(checked_rule, mp, rng):
    meanings = numerical_meanings(mp)
    points = chosen_points(mp) + random_points(mp, rng, 20)
    checked, found = 0, []
    for values_of_variables in assignments(checked_rule, points, rng):
        if checked_rule.condition is not None:
            if numerical_value(checked_rule.condition, values_of_variables, meanings, mp) is not True:
                continue
        checked += 1
        lhs = numerical_value(checked_rule.pattern, values_of_variables, meanings, mp)
        rhs = numerical_value(checked_rule.replacement, values_of_variables, meanings, mp)
        if (lhs is NO_VALUE) != (rhs is NO_VALUE) or (lhs is not NO_VALUE and not agree(lhs, rhs, mp)):
            found.append((values_of_variables, lhs, rhs))
    return checked, found


@pytest.mark.parametrize("checked_rule", ALL_RULES, ids=[r.name for r in ALL_RULES])
def test_each_rule_agrees_at_complex_points_where_its_condition_holds(checked_rule, mp, request):
    seed = request.config.getoption("fuzz_seed", default=None) or 0
    rng = random.Random(f"{seed} {checked_rule.name}")
    checked, found = disagreements(checked_rule, mp, rng)
    assert checked > 0 and found[:3] == []


a, b = NumberKind("a"), NumberKind("b")


def test_the_vetting_rejects_abs_of_a_power_without_a_real_exponent(mp):
    unconditional = rule(Abs(Pow(a, b)), Pow(Abs(a), b), name="abs_pow")
    assert disagreements(unconditional, mp, random.Random(0))[1]


def test_the_vetting_rejects_abs_a_as_a_without_a_nonnegative_condition(mp):
    assert disagreements(rule(Abs(a), a, when=Eq(re(a), a), name="abs_real"), mp, random.Random(0))[1]


def test_the_vetting_rejects_a_rule_that_gives_a_value_where_there_was_none(mp):
    assert disagreements(rule(Mul(log(a), 0), 0, name="mul_log_zero"), mp, random.Random(0))[1]


def test_the_vetting_rejects_sign_of_abs_as_one_at_zero(mp):
    assert disagreements(rule(sign(Abs(a)), 1, name="sign_abs"), mp, random.Random(0))[1]
