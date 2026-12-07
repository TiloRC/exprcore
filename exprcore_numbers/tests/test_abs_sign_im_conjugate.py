import pytest

from exprcore.assumptions import domain, evaluate, true
from exprcore.normalising import normalise
from exprcore.rewriting import rewrite
from exprcore_numbers import (
    Abs, Add, BoolKind, Eq, FunctionKind, Ge, Gt, I, Le, Lt, Mul, NumberKind, Pow, Rational, conjugate, im,
    log, re, sign,
)
from exprcore_numbers.arithmetic_rules import rules as arithmetic_rules
from exprcore_numbers.complex_rules import rules

x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")


def only(*conditions):
    return lambda condition: condition in conditions


def test_each_new_function_takes_a_number_and_returns_a_number():
    assert {f.kind for f in (Abs, sign, im, conjugate)} == {FunctionKind((NumberKind,), NumberKind)}


def test_each_new_function_is_defined_for_every_number():
    assert [domain(f) for f in (Abs, sign, im, conjugate)] == [true, true, true, true]


def test_abs_of_a_negative_rational_is_its_negation():
    assert evaluate(Abs, [Rational(-3, 4)]) == Rational(3, 4)


def test_sign_of_a_negative_integer_is_minus_one():
    assert evaluate(sign, [NumberKind(-5)]) == NumberKind(-1)


def test_sign_of_a_positive_rational_is_one():
    assert evaluate(sign, [Rational(1, 7)]) == NumberKind(1)


def test_sign_of_zero_is_zero():
    assert evaluate(sign, [NumberKind(0)]) == NumberKind(0)


def test_im_of_a_rational_is_zero():
    assert evaluate(im, [Rational(-2, 3)]) == NumberKind(0)


def test_conjugate_of_a_rational_is_the_rational():
    assert evaluate(conjugate, [Rational(-2, 3)]) == Rational(-2, 3)


def test_normalise_evaluates_the_new_functions_at_literals():
    assert normalise(Abs(-3) + sign(Rational(-1, 2)) + im(5) + conjugate(1)) == NumberKind(3)


def test_normalise_alone_leaves_the_new_functions_as_written():
    written = [Abs(Abs(x)), sign(Abs(x)), im(conjugate(x)), conjugate(conjugate(x)), Abs(I), Abs(x * y)]
    assert [normalise(e) for e in written] == written


def test_abs_of_a_boolean_is_refused():
    with pytest.raises(TypeError, match="Abs expects NumberKind, got BoolKind"):
        Abs(BoolKind("p"))


def test_zero_times_abs_of_a_log_is_kept_by_normalise():
    assert normalise(Mul(0, Abs(log(x)))) == Mul(0, Abs(log(x)))


def test_zero_times_abs_of_a_log_is_kept_by_rewrite_without_ask():
    assert rewrite(Mul(0, Abs(log(x))), arithmetic_rules + rules) == Mul(0, Abs(log(x)))


def test_zero_times_abs_of_a_symbol_is_zero():
    assert rewrite(Mul(0, Abs(x)), arithmetic_rules + rules) == NumberKind(0)


def test_abs_abs():
    assert rewrite(Abs(Abs(x)), rules) == Abs(x)


def test_abs_mul():
    assert rewrite(Abs(x * y), rules) == Abs(x) * Abs(y)


def test_abs_pow_real():
    assert rewrite(Abs(x ** y), rules, ask=only(Eq(re(y), y))) == Abs(x) ** y


def test_abs_pow_is_kept_when_the_exponent_is_not_known_to_be_real():
    assert rewrite(Abs(x ** y), rules) == Abs(x ** y)


def test_abs_pow_with_an_integer_literal_exponent_when_ask_normalises_the_condition():
    assert rewrite(Abs(x ** -2), rules, ask=lambda condition: normalise(condition) == true) == Abs(x) ** -2


def test_abs_nonnegative():
    assert rewrite(Abs(x), rules, ask=only(Ge(x, 0))) == x


def test_abs_nonpositive():
    assert rewrite(Abs(x), rules, ask=only(Le(x, 0))) == -x


def test_abs_of_a_real_number_is_kept():
    assert rewrite(Abs(x), rules, ask=only(Eq(re(x), x))) == Abs(x)


def test_abs_conjugate():
    assert rewrite(Abs(conjugate(x)), rules) == Abs(x)


def test_abs_I():
    assert rewrite(Abs(I), rules) == NumberKind(1)


def test_sign_positive():
    assert rewrite(sign(x), rules, ask=only(Gt(x, 0))) == NumberKind(1)


def test_sign_negative():
    assert rewrite(sign(x), rules, ask=only(Lt(x, 0))) == NumberKind(-1)


def test_sign_times_abs():
    assert rewrite(Abs(x) * sign(x), rules) == x


def test_re_real():
    assert rewrite(re(x), rules, ask=only(Eq(re(x), x))) == x


def test_re_conjugate():
    assert rewrite(re(conjugate(x)), rules) == re(x)


def test_re_I():
    assert rewrite(re(I), rules) == NumberKind(0)


def test_im_real():
    assert rewrite(im(x), rules, ask=only(Eq(re(x), x))) == NumberKind(0)


def test_im_conjugate():
    assert rewrite(im(conjugate(x)), rules) == -im(x)


def test_im_I():
    assert rewrite(im(I), rules) == NumberKind(1)


def test_conjugate_real():
    assert rewrite(conjugate(x), rules, ask=only(Eq(re(x), x))) == x


def test_conjugate_conjugate():
    assert rewrite(conjugate(conjugate(x)), rules) == x


def test_conjugate_add():
    assert rewrite(conjugate(x + y), rules) == conjugate(x) + conjugate(y)


def test_conjugate_mul():
    assert rewrite(conjugate(x * y), rules) == conjugate(x) * conjugate(y)


def test_conjugate_of_three_factors():
    assert rewrite(conjugate(x * y * z), rules) == Mul(Mul(conjugate(x), conjugate(y)), conjugate(z))


def test_mul_conjugate():
    assert rewrite(conjugate(x) * x, rules) == Abs(x) ** 2


def test_conjugate_I():
    assert rewrite(conjugate(I), rules) == -I


def test_each_rule_has_a_unique_name():
    names = [r.name for r in rules]
    assert len(set(names)) == len(names) == 22


def test_no_rule_about_the_new_functions_is_in_the_lean_checked_rules():
    assert not {r.name for r in rules} & {r.name for r in arithmetic_rules}
