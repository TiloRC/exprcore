import pickle

import pytest

import exprcore_numbers as nr
from exprcore.core import Expr, Many, declare_function, symbol, symbols
from exprcore.essentials.functions import FunctionMacro, declare_function_macro
from exprcore_numbers import Add, BoolKind, Mul, NumberKind, Pow, Rational, sin
from exprcore.core import literal_constant

a, b = symbols("a b", NumberKind)
x, y = symbols("x y", NumberKind)
p = symbol("p", BoolKind)

Mean = declare_function_macro("Mean", a, b, body=Mul(Add(a, b), Rational(1, 2)))
Keep = declare_function("Keep", NumberKind, BoolKind, returns=NumberKind)
KeepIf = declare_function_macro("KeepIf", p, a, body=Keep(a, p))


def test_calling_a_macro_builds_its_body_with_the_arguments():
    assert Mean(x, y) == Mul(Add(x, y), Rational(1, 2))
    assert repr(Mean(sin(x), y)) == "Mul(Add(sin(x), y), Rational(1, 2))"


def test_no_node_is_built_for_the_macro():
    built = Mean(x, y)
    assert built.head is Mul and built.args[0].head is Add and "Mean" not in repr(built)


def test_the_macro_objects_have_their_public_names():
    assert (FunctionMacro.__name__, declare_function_macro.__name__) == ("FunctionMacro", "declare_function_macro")
    for native in (FunctionMacro, declare_function_macro):
        assert native.__module__ == "exprcore.essentials.functions" and pickle.loads(pickle.dumps(native)) is native


def test_a_macro_is_not_an_expression():
    assert type(Mean) is FunctionMacro and not isinstance(Mean, Expr)
    assert (Mean.name, Mean.params, Mean.body, repr(Mean)) == ("Mean", (a, b), Mul(Add(a, b), Rational(1, 2)), "Mean")
    with pytest.raises(TypeError, match=r"^Add expects NumberKind, got FunctionMacro: Mean$"):
        Add(Mean, x)


def test_a_macro_converts_a_python_value_like_a_function_does():
    assert Mean(x, 3) == Mul(Add(x, literal_constant(3, NumberKind)), Rational(1, 2))
    assert Mean(1, 2).args[0].args == (literal_constant(1, NumberKind), literal_constant(2, NumberKind))


def test_a_macro_checks_the_kinds_of_its_arguments():
    with pytest.raises(TypeError, match=r"^Mean expects NumberKind, got BoolKind: Lt\(x, y\)$"):
        Mean(x, x < y)
    with pytest.raises(TypeError, match=r"^Mean expects NumberKind, got str: 'x'$"):
        Mean("x", y)
    with pytest.raises(TypeError, match=r"^KeepIf expects BoolKind, got NumberKind: x$"):
        KeepIf(x, y)


def test_a_macro_takes_as_many_arguments_as_it_has_parameters():
    with pytest.raises(TypeError, match="^Mean takes 2 arguments, got 1$"):
        Mean(x)
    with pytest.raises(TypeError, match="^Mean takes 2 arguments, got 3$"):
        Mean(x, y, x)


def test_parameters_may_be_of_different_kinds_and_in_another_order_than_the_body():
    assert KeepIf(x < y, x) == Keep(x, nr.Lt(x, y))


def test_every_occurrence_of_a_parameter_is_replaced():
    Twice = declare_function_macro("Twice", a, body=Add(a, Mul(a, a)))
    assert Twice(sin(x)) == Add(sin(x), Mul(sin(x), sin(x)))


def test_the_arguments_are_put_in_all_at_once():
    Swapped = declare_function_macro("Swapped", a, b, body=Pow(b, a))
    assert Swapped(b, a) == Pow(a, b)
    assert Swapped(Add(a, b), b) == Pow(b, Add(a, b))


def test_a_parameter_that_the_body_does_not_use_is_still_checked():
    First = declare_function_macro("First", a, b, body=a)
    assert First(x, y) is x
    with pytest.raises(TypeError, match=r"^First expects NumberKind, got BoolKind: p$"):
        First(x, p)


def test_a_body_with_no_parameter_in_it_is_returned_as_it_is():
    Two = declare_function_macro("Two", a, body=literal_constant(2, NumberKind))
    assert Two(x) == literal_constant(2, NumberKind)


def test_a_macro_can_be_used_in_the_body_of_another():
    Difference = declare_function_macro("Difference", a, b, body=nr.Sub(Mean(a, b), b))
    assert Difference(x, y) == Add(Mul(Add(x, y), Rational(1, 2)), Mul(-1, y))


def test_the_parameters_must_be_different_symbols():
    with pytest.raises(TypeError, match=r"^a parameter of Broken must be a symbol, got Add\(a, b\)$"):
        declare_function_macro("Broken", Add(a, b), body=a)
    with pytest.raises(TypeError, match="^a parameter of Broken must be a symbol, got NumberKind$"):
        declare_function_macro("Broken", NumberKind, body=a)
    with pytest.raises(ValueError, match="^Broken has two parameters named a$"):
        declare_function_macro("Broken", a, symbol("a", BoolKind), body=a)


def test_a_parameter_cannot_be_a_run():
    terms = symbol("terms", Many(NumberKind))
    with pytest.raises(TypeError, match=r"^a parameter of Broken cannot be a run, got terms of kind Many\(NumberKind\)$"):
        declare_function_macro("Broken", terms, body=literal_constant(0, NumberKind))


def test_the_body_must_be_an_expression_in_the_parameters():
    with pytest.raises(TypeError, match="^the body of Broken must be an expression, got 3$"):
        declare_function_macro("Broken", a, body=3)
    with pytest.raises(ValueError, match="^the body of Broken mentions x, which is not one of its parameters$"):
        declare_function_macro("Broken", a, body=Add(a, x))
    with pytest.raises(ValueError, match="^the body of Broken mentions a, which is not one of its parameters$"):
        declare_function_macro("Broken", symbol("a", BoolKind), body=Add(a, 1))
    with pytest.raises(TypeError, match="missing 1 required keyword argument: 'body'"):
        declare_function_macro("Broken", a)


def test_subtraction_division_and_negation_of_numbers_are_macros():
    assert all(type(macro) is FunctionMacro for macro in (nr.Sub, nr.Div, nr.Neg))
    assert nr.Sub(x, y) == Add(x, Mul(-1, y)) == x - y
    assert nr.Div(x, y) == Mul(x, Pow(y, -1)) == x / y
    assert nr.Neg(x) == Mul(-1, x) == -x
    assert 2 - x == Add(2, Mul(-1, x)) and x / 2 == Mul(x, Pow(2, -1))


def test_a_parameter_of_a_function_kind_can_be_the_head_of_the_body():
    function = symbol("function", nr.FunctionKind((NumberKind,), NumberKind))
    Twice = declare_function_macro("Twice", function, a, body=function(function(a)))
    assert Twice(sin, x) == sin(sin(x))
    assert Twice(nr.Lambda(y, y * y), x) == nr.Lambda(y, y * y)(nr.Lambda(y, y * y)(x))
