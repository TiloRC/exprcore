from fractions import Fraction

import exprcore_numbers
import pytest
from exprcore.assumptions import BoolKind, domain, evaluate, true
from exprcore.core import (
    FunctionKind, Lambda, Many, _compare_expressions, accept_plain_values, literal_constant, symbol, symbols,
)
from exprcore_extended_numbers import (
    Add, E, Eq, ExtendedNumberKind, I, Lt, Mul, NonFinite, Pow, Sub, log, nan, oo, pi, re, sin, tan,
    zoo,
)

accept_plain_values(ExtendedNumberKind)
x, y = symbols("x y", ExtendedNumberKind)


def number(value):
    return literal_constant(value, ExtendedNumberKind)


def is_extended(e, head, *args):
    return e.kind is ExtendedNumberKind and e.head is head and e.args == args


def test_the_three_values_are_distinct_literal_constants():
    values = [oo, zoo, nan]
    assert [e.literal.value for e in values] == list(NonFinite)
    assert all(e.is_literal_constant and e.kind is ExtendedNumberKind for e in values)
    assert len(set(values)) == 3
    assert repr(values) == "[oo, zoo, nan]"


def test_negative_infinity_is_minus_one_times_infinity():
    assert is_extended(-oo, Mul, number(-1), oo)
    assert -oo == Mul(-1, oo) and not (-oo).is_atom
    assert not hasattr(NonFinite, "NegativeInfinity")


def test_the_finite_literals_are_those_of_number_kind():
    assert ExtendedNumberKind.literals == (int, Fraction, NonFinite)
    assert number(Fraction(6, 3)).literal.value == 2 and type(number(Fraction(6, 3)).literal.value) is int
    assert repr(number(Fraction(-1, 2))) == "Rational(-1, 2)"
    with pytest.raises(TypeError, match="ExtendedNumberKind takes"):
        ExtendedNumberKind("oo")


def test_finite_literals_come_before_the_others_and_keep_their_order():
    ordered = [number(-3), number(Fraction(1, 2)), number(7), oo, zoo, nan]
    for smaller, larger in zip(ordered, ordered[1:]):
        assert _compare_expressions(smaller, larger) == -1
        assert _compare_expressions(larger, smaller) == 1


@pytest.mark.parametrize(
    "built, head, args",
    [
        (I * oo, Mul, (I, oo)),
        (Mul(oo, I), Mul, (oo, I)),
        (Mul(-oo, I), Mul, (Mul(-1, oo), I)),
        (Mul(-1, oo, I), Mul, (number(-1), oo, I)),
        (Mul(oo, 1 + I), Mul, (oo, Add(1, I))),
        (oo + I, Add, (oo, I)),
        (1 + oo * I, Add, (number(1), Mul(oo, I))),
        (oo + oo * I, Add, (oo, Mul(oo, I))),
        (oo - oo * I, Add, (oo, Mul(-1, Mul(oo, I)))),
        (oo * x, Mul, (oo, x)),
        (-oo * x, Mul, (Mul(-1, oo), x)),
        (zoo * x, Mul, (zoo, x)),
        (oo * (x + 1), Mul, (oo, Add(x, 1))),
        (oo**x, Pow, (oo, x)),
        (x**oo, Pow, (x, oo)),
        (I**oo, Pow, (I, oo)),
        (Mul(oo, Pow(-1, Fraction(1, 3))), Mul, (oo, Pow(-1, number(Fraction(1, 3))))),
        (Pow(0, -1), Pow, (number(0), number(-1))),
        (x / 0, Mul, (x, Pow(0, -1))),
        (Mul(zoo, x), Mul, (zoo, x)),
        (oo + 1, Add, (oo, number(1))),
        (oo - oo, Add, (oo, Mul(-1, oo))),
        (log(0), log, (number(0),)),
    ],
)
def test_each_infinite_value_of_sympy_is_an_extended_number(built, head, args):
    assert is_extended(built, head, *args)


def test_the_two_kinds_stay_separate():
    n = symbol("x", exprcore_numbers.NumberKind)
    assert n != x and n.name == x.name
    with pytest.raises(TypeError, match="Add expects ExtendedNumberKind, got NumberKind: x"):
        Add(n, 1)
    with pytest.raises(TypeError, match="Add expects NumberKind, got ExtendedNumberKind: x"):
        exprcore_numbers.Add(x, 1)
    with pytest.raises(TypeError, match="expects NumberKind, got ExtendedNumberKind: oo"):
        exprcore_numbers.sin(oo)
    with pytest.raises(TypeError):
        n + x
    with pytest.raises(TypeError, match="have different kinds"):
        _compare_expressions(n, x)


def test_each_declaration_of_number_kind_has_a_counterpart_of_the_same_name():
    import exprcore_extended_numbers

    for name in ["Add", "Mul", "Pow", "re", "Eq", "Ne", "Lt", "Gt", "Le", "Ge", "sin", "cos", "tan", "exp", "log",
                 "pi", "E", "I"]:
        original, counterpart = getattr(exprcore_numbers, name), getattr(exprcore_extended_numbers, name)
        assert counterpart is not original and counterpart.name == original.name == name
        assert counterpart.names == original.names
    assert (x - y, x / y, -x) == (Add(x, Mul(-1, y)), Mul(x, Pow(y, -1)), Mul(-1, x))
    assert (x < y).head is Lt and (x < y).kind is BoolKind
    assert Sub(x, y) == x - y


def test_the_kinds_of_the_counterparts():
    assert Add.kind == FunctionKind((Many(ExtendedNumberKind),), ExtendedNumberKind)
    assert Eq.kind == FunctionKind((ExtendedNumberKind, ExtendedNumberKind), BoolKind)
    assert pi.kind is E.kind is I.kind is ExtendedNumberKind


def test_add_mul_pow_log_and_tan_have_a_value_everywhere():
    assert [domain(f) for f in (Add, Mul, Pow, log, tan, sin, re)] == [true] * 7
    assert domain(exprcore_numbers.Pow) != true and domain(exprcore_numbers.log) != true


def test_the_domain_of_a_comparison_is_carried_over_in_the_extended_kind():
    lhs, rhs = symbols("lhs rhs", ExtendedNumberKind)
    condition = domain(Lt)
    assert repr(condition) == repr(domain(exprcore_numbers.Lt))
    assert condition.args[0] == Eq(re(lhs), lhs) and condition.args[1] == Eq(re(rhs), rhs)


def test_finite_literals_are_evaluated_as_in_number_kind():
    half, two = ExtendedNumberKind(Fraction(1, 2)), ExtendedNumberKind(2)
    assert evaluate(Add, [half, two]) == ExtendedNumberKind(Fraction(5, 2))
    assert evaluate(Mul, [half, two]) == ExtendedNumberKind(1)
    assert evaluate(Pow, [two, ExtendedNumberKind(-1)]) == half
    assert evaluate(Lt, [half, two]) == BoolKind(True)
    assert evaluate(re, [half]) == half


def test_the_other_literals_are_not_evaluated():
    infinity, zero = ExtendedNumberKind(NonFinite.Infinity), ExtendedNumberKind(0)
    assert evaluate(Add, [infinity, ExtendedNumberKind(1)]) is None
    assert evaluate(Mul, [infinity, zero]) is None
    assert evaluate(Pow, [zero, ExtendedNumberKind(-1)]) is None
    assert evaluate(re, [ExtendedNumberKind(NonFinite.ComplexInfinity)]) is None


def test_a_lambda_and_a_function_symbol_over_the_extended_kind():
    square = Lambda(x, x * x)
    f = symbol("f", FunctionKind((ExtendedNumberKind,), ExtendedNumberKind))
    assert square.kind == f.kind == FunctionKind((ExtendedNumberKind,), ExtendedNumberKind)
    assert square(oo).kind is f(zoo).kind is ExtendedNumberKind
    with pytest.raises(TypeError):
        Lambda(symbol("x", exprcore_numbers.NumberKind), symbol("x", exprcore_numbers.NumberKind))(oo)


def test_a_plain_value_of_the_new_literal_type_is_accepted():
    assert x + NonFinite.ComplexInfinity == Add(x, zoo)
    assert sin(NonFinite.NaN) == sin(nan)
