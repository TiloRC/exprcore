from enum import Enum
from fractions import Fraction

import exprcore_numbers
import pytest
from exprcore.assumptions import BoolKind, _has_a_value, domain, evaluate
from exprcore.core import (
    Expr, FunctionKind, FunctionMacro, Lambda, Many, _compare_expressions, accept_plain_values, base_kind, extend_kind,
    extended, extended_from, literal_constant, symbol, symbols,
)
from exprcore_logic import And
from exprcore_numbers import NumberKind, calculus


class Infinite(Enum):
    Infinity = "oo"
    ComplexInfinity = "zoo"


class Undefined(Enum):
    NaN = "nan"


def printed(value):
    return value.value


ExtendedNumberKind = extend_kind(
    "ExtendedNumberKind", NumberKind, Infinite, print_literal=printed, literal_sort_key=list(Infinite).index,
)
oo, zoo = (literal_constant(value, ExtendedNumberKind) for value in Infinite)
Add, Mul, Pow, Sub, log, sin, re, Eq, Lt, I, pi = (
    extended(getattr(exprcore_numbers, name), ExtendedNumberKind)
    for name in ("Add", "Mul", "Pow", "Sub", "log", "sin", "re", "Eq", "Lt", "I", "pi")
)
accept_plain_values(ExtendedNumberKind)
x, y = symbols("x y", ExtendedNumberKind)


def number(value):
    return literal_constant(value, ExtendedNumberKind)


def cannot_tell(condition):
    return None


def is_extended(e, head, *args):
    return e.kind is ExtendedNumberKind and e.head is head and e.args == args


def test_the_two_infinite_values_are_distinct_literal_constants():
    assert [e.literal.value for e in (oo, zoo)] == list(Infinite)
    assert all(e.is_literal_constant and e.kind is ExtendedNumberKind for e in (oo, zoo))
    assert oo != zoo and repr([oo, zoo]) == "[oo, zoo]"


def test_negative_infinity_is_minus_one_times_infinity():
    assert is_extended(-oo, Mul, number(-1), oo)
    assert -oo == Mul(-1, oo) and not (-oo).is_atom


def test_the_finite_literals_are_those_of_number_kind():
    assert ExtendedNumberKind.literals == (int, Fraction, Infinite)
    assert base_kind(ExtendedNumberKind) is NumberKind
    assert number(Fraction(6, 3)).literal.value == 2 and type(number(Fraction(6, 3)).literal.value) is int
    assert repr(number(Fraction(-1, 2))) == "Rational(-1, 2)"
    with pytest.raises(TypeError, match="ExtendedNumberKind takes"):
        ExtendedNumberKind("oo")


def test_finite_literals_come_before_the_infinite_ones_and_keep_their_order():
    ordered = [number(-3), number(Fraction(1, 2)), number(7), oo, zoo]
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
        (oo + 1, Add, (oo, number(1))),
        (oo - oo, Add, (oo, Mul(-1, oo))),
        (log(0), log, (number(0),)),
    ],
)
def test_each_infinite_value_of_sympy_is_an_extended_number(built, head, args):
    assert is_extended(built, head, *args)


def test_every_function_constant_and_macro_of_exprcore_numbers_is_extended_without_listing_them():
    def is_declared(value):
        return isinstance(value, FunctionMacro) or (isinstance(value, Expr) and value.is_declared_constant)

    names = [
        name for name in exprcore_numbers.__all__
        if is_declared(getattr(exprcore_numbers, name))
        and extended(getattr(exprcore_numbers, name), ExtendedNumberKind) is not getattr(exprcore_numbers, name)
    ]
    assert set(names) >= {
        "Add", "Mul", "Pow", "Sub", "Div", "Neg", "re", "Eq", "Ne", "Lt", "Gt", "Le", "Ge", "sin", "cos", "tan", "exp",
        "log", "pi", "E", "I",
    }
    for name in names:
        original, made = getattr(exprcore_numbers, name), extended(getattr(exprcore_numbers, name), ExtendedNumberKind)
        assert made.name == original.name == name
        assert extended_from(made) == (original, ExtendedNumberKind)
    assert extended(And, ExtendedNumberKind) is And


def test_the_calculus_functions_are_extended_too():
    Integral = extended(calculus.Integral, ExtendedNumberKind)
    function = FunctionKind((ExtendedNumberKind,), ExtendedNumberKind)
    assert Integral.kind.inputs[0] is function
    assert Integral(Lambda(x, x * x), 0, oo).kind is ExtendedNumberKind
    assert extended(calculus.Derivative, ExtendedNumberKind)(Lambda(x, sin(x))).kind is function


def test_the_operators_build_the_extended_functions():
    assert (x - y, x / y, -x) == (Add(x, Mul(-1, y)), Mul(x, Pow(y, -1)), Mul(-1, x))
    assert (x < y).head is Lt and (x < y).kind is BoolKind
    assert Sub(x, y) == x - y
    assert Add.kind == FunctionKind((Many(ExtendedNumberKind),), ExtendedNumberKind)
    assert Eq.kind == FunctionKind((ExtendedNumberKind, ExtendedNumberKind), BoolKind)
    assert pi.kind is I.kind is ExtendedNumberKind


def test_number_kind_and_its_functions_stay_as_they_were():
    n, m = symbols("n m", NumberKind)
    assert exprcore_numbers.Add.kind == FunctionKind((Many(NumberKind),), NumberKind)
    assert (n + m).head is exprcore_numbers.Add and (n - m).head is exprcore_numbers.Add
    assert repr(domain(exprcore_numbers.Pow)) == "Or(Ne(base, 0), Gt(re(exp), 0))"
    assert domain(exprcore_numbers.Pow).args[0].args[0].kind is NumberKind
    assert exprcore_numbers.Mul.properties.absorbing_element == literal_constant(0, NumberKind)
    assert NumberKind.literals == (int, Fraction)
    with pytest.raises(TypeError, match="NumberKind takes"):
        NumberKind(Infinite.Infinity)


def test_the_two_kinds_stay_separate():
    n = symbol("x", NumberKind)
    assert n != x and n.name == x.name
    with pytest.raises(TypeError, match="Add expects ExtendedNumberKind, got NumberKind: x"):
        Add(n, 1)
    with pytest.raises(TypeError, match="Add expects NumberKind, got ExtendedNumberKind: x"):
        exprcore_numbers.Add(x, 1)
    with pytest.raises(TypeError, match="expects NumberKind, got ExtendedNumberKind: oo"):
        exprcore_numbers.sin(oo)
    with pytest.raises(TypeError):
        n + x


def test_a_domain_is_that_of_number_kind_written_over_the_extended_kind():
    base, exp = symbols("base exp", ExtendedNumberKind)
    assert repr(domain(Pow)) == repr(domain(exprcore_numbers.Pow))
    assert domain(Pow).args[0] == extended(exprcore_numbers.Ne, ExtendedNumberKind)(base, 0)
    assert domain(Lt).args[0] == Eq(re(symbol("lhs", ExtendedNumberKind)), symbol("lhs", ExtendedNumberKind))


def test_a_function_has_no_value_at_an_infinite_value():
    assert _has_a_value(sin(number(1)), cannot_tell) and _has_a_value(Add(1, sin(2)), cannot_tell)
    assert _has_a_value(oo, cannot_tell) and _has_a_value(zoo, cannot_tell)
    for infinite in (oo, zoo):
        assert not _has_a_value(sin(infinite), cannot_tell)
        assert not _has_a_value(Add(infinite, 1), cannot_tell)
        assert not _has_a_value(Mul(-1, infinite), cannot_tell)
        assert not _has_a_value(log(infinite), lambda condition: True)
    assert not _has_a_value(Pow(0, -1), cannot_tell)
    assert _has_a_value(log(number(2)), lambda condition: True)


def test_finite_literals_are_evaluated_as_in_number_kind():
    half, two = ExtendedNumberKind(Fraction(1, 2)), ExtendedNumberKind(2)
    assert evaluate(Add, [half, two]) == ExtendedNumberKind(Fraction(5, 2))
    assert evaluate(Mul, [half, two]) == ExtendedNumberKind(1)
    assert evaluate(Pow, [two, ExtendedNumberKind(-1)]) == half
    assert evaluate(Lt, [half, two]) == BoolKind(True)
    assert evaluate(re, [half]) == half


def test_the_infinite_literals_are_not_evaluated():
    infinity, zero = ExtendedNumberKind(Infinite.Infinity), ExtendedNumberKind(0)
    assert evaluate(Add, [infinity, ExtendedNumberKind(1)]) is None
    assert evaluate(Mul, [infinity, zero]) is None
    assert evaluate(re, [ExtendedNumberKind(Infinite.ComplexInfinity)]) is None


def test_the_properties_of_add_and_mul_are_not_carried_over():
    assert repr(Add.properties) == repr(Mul.properties) == "Properties()"
    assert exprcore_numbers.Add.properties.is_commutative


def test_a_lambda_and_a_function_symbol_over_the_extended_kind():
    square = Lambda(x, x * x)
    f = symbol("f", FunctionKind((ExtendedNumberKind,), ExtendedNumberKind))
    assert square.kind == f.kind == FunctionKind((ExtendedNumberKind,), ExtendedNumberKind)
    assert square(oo).kind is f(zoo).kind is ExtendedNumberKind


def test_a_plain_value_of_the_new_literal_type_is_accepted():
    assert x + Infinite.ComplexInfinity == Add(x, zoo)
    assert sin(Infinite.Infinity) == sin(oo)


WithNaN = extend_kind("WithNaN", ExtendedNumberKind, Undefined, print_literal=printed)
nan = literal_constant(Undefined.NaN, WithNaN)


def test_the_extended_kind_is_extended_again_with_nan():
    assert WithNaN.literals == (int, Fraction, Infinite, Undefined)
    assert base_kind(WithNaN) is ExtendedNumberKind
    values = [literal_constant(value, WithNaN) for value in (Fraction(1, 2), *Infinite, Undefined.NaN)]
    assert repr(values) == "[Rational(1, 2), oo, zoo, nan]"
    for smaller, larger in zip(values, values[1:]):
        assert _compare_expressions(smaller, larger) == -1
    with pytest.raises(TypeError, match="ExtendedNumberKind takes"):
        ExtendedNumberKind(Undefined.NaN)
    with pytest.raises(TypeError, match="expects ExtendedNumberKind, got WithNaN: nan"):
        sin(nan)


def test_the_functions_of_number_kind_are_extended_to_the_kind_with_nan():
    add, mul = extended(exprcore_numbers.Add, WithNaN), extended(exprcore_numbers.Mul, WithNaN)
    assert add is extended(Add, WithNaN) and extended_from(add) == (Add, WithNaN)
    assert add.kind == FunctionKind((Many(WithNaN),), WithNaN)
    z, infinity = symbol("z", WithNaN), literal_constant(Infinite.Infinity, WithNaN)
    assert nan + z == add(nan, z) and nan * infinity == mul(nan, infinity)
    assert extended(exprcore_numbers.sin, WithNaN)(nan).kind is WithNaN
    assert extended(oo - oo, WithNaN) == add(infinity, mul(literal_constant(-1, WithNaN), infinity))
    assert extended(symbol("n", NumberKind), WithNaN) == symbol("n", WithNaN)


def test_over_the_kind_with_nan_a_function_has_a_value_only_at_the_values_of_number_kind():
    add, one = extended(exprcore_numbers.Add, WithNaN), literal_constant(1, WithNaN)
    assert evaluate(add, [WithNaN(1), WithNaN(2)]) == WithNaN(3)
    assert evaluate(add, [WithNaN(1), WithNaN(Infinite.Infinity)]) is None
    assert evaluate(add, [WithNaN(1), WithNaN(Undefined.NaN)]) is None
    assert _has_a_value(add(one, add(one, one)), cannot_tell)
    assert not _has_a_value(add(one, nan), cannot_tell)
    assert not _has_a_value(add(one, literal_constant(Infinite.Infinity, WithNaN)), cannot_tell)
    assert _has_a_value(nan, cannot_tell)
