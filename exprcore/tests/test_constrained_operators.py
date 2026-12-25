import operator
import re

import pytest
from exprcore.core import Many, declare_function, declare_kind, declare_literal, literal_constant, symbol, symbols
from exprcore.essentials.booleans import BoolKind, false
from exprcore.essentials.context import CExpr, Context, extend, map
from exprcore.essentials.functions import Lambda, declare_function_macro
from exprcore.essentials.syntax import accept_plain_values
from exprcore_logic import And
from exprcore_numbers import Add, Gt, Lt, NumberKind, Pow, sin

x, y = symbols("x y", NumberKind)
p, q = symbols("p q", BoolKind)
ctx, other = Context(p), Context(q)
three = literal_constant(3, NumberKind)

Item = declare_kind("Item")
item = symbol("item", Item)
Pair = declare_function("Pair", Item, Item, returns=Item)
Total = declare_function("Total", Many(NumberKind), returns=NumberKind)
Nothing = declare_function("Nothing", returns=NumberKind)
Mean = declare_function_macro("Mean", x, y, body=(x + y) / 2)

ARITHMETIC = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv, "**": operator.pow,
}
COMPARISONS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
MIRRORED = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}
BINARY = pytest.mark.parametrize("sign, apply", [*ARITHMETIC.items(), *COMPARISONS.items()], ids=str)
WRAP = "; wrap an expression with ctx(expr)"
WRAP_A_VALUE = WRAP + " and a plain value with ctx(literal_constant(value, kind))"
JOIN = "; wrap each .expr again with one context, as in (ctx1 & ctx2)(a.expr)"


def raises(message):
    return pytest.raises(TypeError, match=f"^{re.escape(message)}$")


def test_the_example_of_the_design():
    ctx = Context(Gt(x, 0))
    a = CExpr(x, ctx)
    b = ctx(sin(x))
    assert (a + b).context is ctx
    assert a + b == ctx(x + sin(x))
    other = Context(Lt(x, 0))
    with pytest.raises(TypeError):
        a + other(x)


@BINARY
def test_an_operator_gives_what_it_gives_on_the_expressions(sign, apply):
    e = apply(ctx(x), ctx(y))
    assert type(e) is CExpr
    assert e.expr == apply(x, y) and e.context is ctx
    assert e.kind is (BoolKind if sign in COMPARISONS else NumberKind)


def test_minus_gives_what_it_gives_on_the_expression():
    e = -ctx(x)
    assert e == ctx(-x) and e.context is ctx


@BINARY
def test_an_operator_keeps_the_context_object_of_the_left_operand(sign, apply):
    left, right = Context(p, q)(x), Context(q, p)(y)
    assert apply(left, right).context is left.context
    assert apply(right, left).context is right.context


def test_operators_can_be_chained():
    a, b = ctx(x), ctx(y)
    assert (a + b) * -a ** b / a - b == ctx((x + y) * -x ** y / x - y)
    assert map(sin, a + b) == ctx(sin(x + y))


@BINARY
@pytest.mark.parametrize("value, written", [
    (x, "NumberKind: x" + WRAP), (2, "int: 2" + WRAP_A_VALUE), (None, "NoneType: None" + WRAP_A_VALUE),
    (NumberKind(3), "Literal: NumberKind(3)" + WRAP_A_VALUE), (ctx, "Context: Context(p)" + WRAP_A_VALUE),
])
def test_an_operand_that_is_not_constrained_is_refused_on_either_side(sign, apply, value, written):
    with raises(f"{sign} expects a CExpr on both sides, got {written}"):
        apply(ctx(x), value)
    with raises(f"{MIRRORED.get(sign, sign)} expects a CExpr on both sides, got {written}"):
        apply(value, ctx(x))


@BINARY
def test_operands_with_different_contexts_are_refused(sign, apply):
    with raises(f"{sign} expects operands with equal contexts, got Context(p) and Context(q){JOIN}"):
        apply(ctx(x), other(y))
    both = ctx & other
    assert apply(both(ctx(x).expr), both(other(y).expr)) == both(apply(x, y))


def test_an_operator_that_the_expressions_do_not_have_raises_their_error():
    a = ctx(item)
    for apply in (*ARITHMETIC.values(), *COMPARISONS.values()):
        with pytest.raises(TypeError) as plain:
            apply(item, item)
        with raises(str(plain.value)):
            apply(a, a)
    with raises("bad operand type for unary -: an expression of kind Item"):
        -a


def test_pow_with_a_modulus_raises_the_error_of_the_expressions():
    with raises("pow() with a modulus is not supported"):
        pow(ctx(x), ctx(y), 5)
    with raises(f"** expects a CExpr on both sides, got int: 2{WRAP_A_VALUE}"):
        pow(ctx(x), 2, 5)


def test_a_constrained_expression_has_no_truth_value():
    a, b, c, holds = ctx(x), ctx(y), ctx(three), ctx(p)
    for use in (
        lambda: bool(a),
        lambda: bool(ctx(false)),
        lambda: a < b < c,
        lambda: holds and other(q),
        lambda: holds or other(q),
        lambda: not holds,
        lambda: sorted([a, b]),
    ):
        with raises(
            "a CExpr has no truth value; write a < b < c as the two comparisons a < b, b < c, "
            "and join conditions with a function such as And, not with and, or, not"
        ):
            use()
    assert And(a < b, b < c) == ctx(And(x < y, y < three))
    assert a in [a, b] and c not in [a, b]


def test_equality_stays_structural():
    assert (ctx(x) == ctx(x), ctx(x) != ctx(x), ctx(x) == ctx(y), ctx(x) == other(x), ctx(x) == x) == (
        True, False, False, False, False,
    )


@pytest.mark.parametrize("f, operands", [
    (sin, [x]), (Add, [x, y, three]), (Pow, [x, y]), (Total, [x]), (Mean, [x, y]), (Lambda(x, x + 1), [y]),
], ids=repr)
def test_a_function_or_macro_of_constrained_expressions_gives_a_constrained_expression(f, operands):
    e = f(*[ctx(operand) for operand in operands])
    assert type(e) is CExpr
    assert e.expr == f(*operands) and e.context is ctx
    assert e == map(f, *[ctx(operand) for operand in operands])


def test_a_call_keeps_the_context_object_of_the_first_argument():
    left, right = Context(p, q)(x), Context(q, p)(y)
    for f in (Add, Mean):
        assert f(left, right).context is left.context
        assert f(right, left).context is right.context


def test_a_call_without_a_constrained_expression_gives_an_expression():
    assert not isinstance(Nothing(), CExpr) and not isinstance(sin(x), CExpr)
    assert extend(lambda a: sin(a.expr), ctx(x)) == sin(ctx(x))


@pytest.mark.parametrize("f", [Add, Mean], ids=repr)
@pytest.mark.parametrize("value, written", [
    (y, "NumberKind: y" + WRAP), (item, "Item: item" + WRAP), (2, "int: 2" + WRAP_A_VALUE),
    (NumberKind(3), "Literal: NumberKind(3)" + WRAP_A_VALUE),
])
def test_a_call_with_some_arguments_constrained_is_refused(f, value, written):
    for arguments in ([ctx(x), value], [value, ctx(x)]):
        with raises(f"{f} expects a CExpr for every argument or for none, got {written}"):
            f(*arguments)


@pytest.mark.parametrize("f", [Add, Mean], ids=repr)
def test_a_call_with_different_contexts_is_refused(f):
    with raises(f"{f} expects arguments with equal contexts, got Context(p) and Context(q){JOIN}"):
        f(ctx(x), other(y))


@pytest.mark.parametrize("f, arguments", [
    (sin, [x, y]), (Mean, [x]), (sin, [item]), (Mean, [x, item]), (x, [y]), (Nothing, [x]),
], ids=repr)
def test_errors_about_the_number_and_the_kinds_of_arguments_are_those_of_the_call(f, arguments):
    with pytest.raises(TypeError) as plain:
        f(*arguments)
    with raises(str(plain.value)):
        f(*[ctx(argument) for argument in arguments])


@pytest.mark.parametrize("f, operands", [
    (sin, [x]), (Add, [x, y, three]), (Add, []), (Nothing, []), (Lambda((x, y), x + y), [x, y]),
    (symbol("f", sin.kind), [x]),
], ids=repr)
def test_a_constrained_function_is_applied_to_constrained_arguments(f, operands):
    e = ctx(f)(*[ctx(operand) for operand in operands])
    assert type(e) is CExpr
    assert e.expr == f(*operands) and e.context is ctx


def test_a_function_that_a_constrained_call_returns_can_be_applied():
    Shift = declare_function("Shift", NumberKind, returns=sin.kind)
    assert Shift(ctx(x))(ctx(y)) == ctx(Shift)(ctx(x))(ctx(y)) == ctx(Shift(x)(y))


def test_a_constrained_function_keeps_its_own_context_object():
    f, argument = Context(p, q)(sin), Context(q, p)(x)
    assert f(argument).context is f.context


@pytest.mark.parametrize("value, written", [
    (y, "NumberKind: y" + WRAP), (2, "int: 2" + WRAP_A_VALUE), (NumberKind(3), "Literal: NumberKind(3)" + WRAP_A_VALUE),
])
def test_a_constrained_function_refuses_an_argument_that_is_not_constrained(value, written):
    for arguments in ([value], [ctx(x), value], [value, ctx(x)]):
        with raises(f"CExpr(Add, Context(p)) expects a CExpr for every argument, got {written}"):
            ctx(Add)(*arguments)


def test_a_constrained_function_refuses_an_argument_with_another_context():
    for arguments in ([other(x)], [ctx(x), other(y)], [other(x), other(y)]):
        with raises(
            "CExpr(Add, Context(p)) expects a function and arguments with equal contexts, "
            f"got Context(p) and Context(q){JOIN}"
        ):
            ctx(Add)(*arguments)


@pytest.mark.parametrize("f, arguments", [
    (sin, []), (sin, [x, y]), (sin, [item]), (x, []), (x, [y]), (Nothing, [x]),
], ids=repr)
def test_errors_about_a_constrained_function_are_those_of_the_call(f, arguments):
    with pytest.raises(TypeError) as plain:
        f(*arguments)
    with raises(str(plain.value)):
        ctx(f)(*[ctx(argument) for argument in arguments])


def test_a_lambda_does_not_bind_a_constrained_variable():
    with raises("Lambda variables must be symbols, got CExpr(x, Context(p))"):
        Lambda(ctx(x), ctx(x + 1))
    with raises("the body of a Lambda must be an expression, got CExpr(Add(x, 1), Context(p))"):
        Lambda(x, ctx(x + 1))


def test_the_function_that_builds_lambdas_follows_the_rule_of_every_function():
    assert Lambda(x, x).head(ctx(x), ctx(x + 1)) == ctx(Lambda(x, x + 1))


def test_errors_print_only_the_function_of_a_large_expression():
    large = item
    for _ in range(14):
        large = Pair(large, large)
    small = Pair(item, item)
    Holds = declare_function("Holds", Item, returns=BoolKind)
    Choose = declare_function("Choose", Item, returns=Pair.kind)
    a = ctx(item)
    with raises(f"+ expects a CExpr on both sides, got Item: {small}{WRAP}"):
        a + small
    with raises(f"+ expects a CExpr on both sides, got Item: Pair(...){WRAP}"):
        a + large
    with raises(f"Pair expects a CExpr for every argument or for none, got Item: Pair(...){WRAP}"):
        Pair(a, large)
    with raises(f"Choose(...) expects a CExpr for every argument or for none, got Item: item{WRAP}"):
        Choose(large)(a, item)
    with raises(f"map expects operands with equal contexts, got Context(p) and Context(p, Holds(...)){JOIN}"):
        map(Pair, a, Context(p, Holds(large))(item))
    with raises("CExpr expects an expression, got CExpr: CExpr(Pair(...), Context(p))"):
        ctx(ctx(large))


def test_a_plain_value_beside_a_constrained_expression_is_not_converted():
    converted = []
    Word = declare_kind("Word")
    declare_literal(str, kind=Word, convert=lambda value: converted.append(value) or value)
    accept_plain_values(Word)
    word = symbol("word", Word)
    Join = declare_function("Join", Word, Word, returns=Word)
    Join("a", word)
    assert converted == ["a"]
    for arguments in (["b", ctx(word)], [ctx(word), "b"]):
        with raises(f"Join expects a CExpr for every argument or for none, got str: 'b'{WRAP_A_VALUE}"):
            Join(*arguments)
    assert converted == ["a"]


def test_the_fix_in_the_error_about_a_plain_value_works():
    assert ctx(x) + ctx(literal_constant(2, NumberKind)) == ctx(x + 2)
    assert ctx(x) + ctx(literal_constant(NumberKind(2), NumberKind)) == ctx(x + 2)
