import pytest

import exprcore_numbers as nr
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_function_macro, declare_kind, set_operator, symbol, symbols
from exprcore_numbers import NumberKind

Vector = declare_kind("VectorOfOperatorTests")
x, c = symbols("x c", NumberKind)
u, v = symbols("u v", Vector)

Scale = declare_function("Scale", NumberKind, Vector, returns=Vector, domain=true)
Join = declare_function("Join", Many(Vector), returns=Vector, domain=true)
Dot = declare_function("Dot", Vector, Vector, returns=NumberKind, domain=true)
ScaleOnTheRight = declare_function_macro("ScaleOnTheRight", v, c, body=Scale(c, v))
Opposite = declare_function_macro("Opposite", v, body=Scale(-1, v))

set_operator(Scale, "*")
set_operator(ScaleOnTheRight, "*")
set_operator(Join, "+")
set_operator(Dot, "**")
set_operator(Opposite, "neg")


def test_the_kinds_of_the_operands_come_from_the_function():
    assert x * u == Scale(x, u)
    assert u + v == Join(u, v)
    assert (u ** v).kind is NumberKind and u ** v == Dot(u, v)


def test_a_macro_gives_the_operands_in_the_other_order():
    assert u * x == Scale(x, u)


def test_a_macro_is_the_unary_minus():
    assert -u == Scale(-1, u)


def test_the_same_operator_is_set_once_for_each_pair_of_kinds():
    assert x * x == nr.Mul(x, x)
    with pytest.raises(ValueError, match=r"^the \* operator is already set for NumberKind and VectorOfOperatorTests$"):
        set_operator(Scale, "*")
    with pytest.raises(ValueError, match=r"^the \* operator is already set for VectorOfOperatorTests and NumberKind$"):
        set_operator(ScaleOnTheRight, "*")
    with pytest.raises(ValueError, match=r"^the \+ operator is already set for VectorOfOperatorTests$"):
        set_operator(Join, "+")
    with pytest.raises(ValueError, match=r"^the neg operator is already set for VectorOfOperatorTests$"):
        set_operator(Opposite, "neg")


def test_a_pair_of_kinds_with_no_operator_is_a_type_error():
    with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for \*"):
        u * v
    with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for -"):
        u - v


def test_where_only_the_left_kind_has_the_operator_its_function_refuses_the_right_operand():
    with pytest.raises(TypeError, match=r"^Join expects VectorOfOperatorTests, got NumberKind: x$"):
        u + x
    with pytest.raises(TypeError, match=r"^Add expects NumberKind, got VectorOfOperatorTests: u$"):
        x + u


def test_a_python_value_is_converted_to_the_kind_of_the_other_operand():
    assert x * 2 == nr.Mul(x, 2) and 2 * x == nr.Mul(2, x)
    with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for \+"):
        2 + u
    with pytest.raises(TypeError, match=r"^Join expects VectorOfOperatorTests, got int: 2$"):
        u + 2


def test_a_function_that_cannot_take_the_operands_is_refused():
    with pytest.raises(TypeError, match=r"^sin cannot be the \+ operator, which takes 2 operands: it takes 1 argument$"):
        set_operator(nr.sin, "+")
    with pytest.raises(TypeError, match=r"^Pow cannot be the neg operator, which takes 1 operand: it takes 2 arguments$"):
        set_operator(nr.Pow, "neg")
    with pytest.raises(TypeError, match=r"^Opposite cannot be the - operator, which takes 2 operands: it takes 1 argument$"):
        set_operator(Opposite, "-")
    with pytest.raises(TypeError, match=r"^ScaleOnTheRight cannot be the neg operator, which takes 1 operand: it takes 2 arguments$"):
        set_operator(ScaleOnTheRight, "neg")
    Three = declare_function("Three", Vector, Vector, Many(Vector), returns=Vector, domain=true)
    with pytest.raises(TypeError, match=r"^Three cannot be the neg operator, which takes 1 operand: it takes at least 2 arguments$"):
        set_operator(Three, "neg")


def test_a_function_of_any_number_of_arguments_can_be_a_unary_or_a_binary_operator():
    Other = declare_kind("OtherKindOfOperatorTests")
    Gather = declare_function("Gather", Many(Other), returns=Other, domain=true)
    set_operator(Gather, "neg")
    set_operator(Gather, "-")
    s, t = symbols("s t", Other)
    assert -s == Gather(s) and s - t == Gather(s, t)


def test_set_operator_takes_a_function_or_a_macro_and_the_name_of_an_operator():
    message = r"^set_operator expects an expression of a function kind or a function macro, got {}$"
    for not_a_function, text in ((x, "x"), (NumberKind, "NumberKind"), ("Mul", "'Mul'")):
        with pytest.raises(TypeError, match=message.format(text)):
            set_operator(not_a_function, "*")
    with pytest.raises(TypeError, match=message.format("<function .*<lambda> at .*>")):
        set_operator(lambda a, b: nr.Add(a, b), "-")
    with pytest.raises(TypeError):
        set_operator(NumberKind, "+", nr.Add)
    with pytest.raises(ValueError, match='^unknown operator "@"$'):
        set_operator(Scale, "@")


def test_a_plain_value_beside_another_kind_becomes_a_literal_of_the_kind_the_function_takes():
    assert 2 * u == Scale(2, u) and u * 2 == Scale(2, u)
    Turn = declare_kind("TurnOfOperatorTests")
    Power = declare_function("Power", Turn, NumberKind, returns=Turn, domain=true)
    set_operator(Power, "**")
    r = symbol("r", Turn)
    assert r ** 3 == Power(r, 3) and (r ** 3).args[1].is_literal_constant
    with pytest.raises(TypeError, match="unsupported operand"):
        r ** "three"
    with pytest.raises(TypeError, match="unsupported operand"):
        3 ** r
