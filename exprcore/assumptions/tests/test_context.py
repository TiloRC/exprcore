import copy
import pickle
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import partial

import pytest
from exprcore.assumptions import CExpr, Context, extend, map
from exprcore.core import (
    Expr, Many, declare_function, declare_kind, declare_literal, literal_constant, symbol, symbols,
)
from exprcore.essentials.booleans import BoolKind, true

Item = declare_kind("Item")
declare_literal(int, kind=Item)
Box = declare_kind("Box")
declare_literal(list, kind=Box)
x, y = symbols("x y", Item)
p, q = symbols("p q", BoolKind)
f = declare_function("f", Item, returns=Item)
g = declare_function("g", Item, Item, returns=Item)
Both = declare_function("Both", Many(BoolKind), returns=BoolKind)
Holds = declare_function("Holds", Item, returns=BoolKind)
IsOpen = declare_function("IsOpen", Box, returns=BoolKind)
ctx, other = Context(p), Context(q)
three = literal_constant(3, Item)
unhashable = literal_constant([1], Box)


WRAP = "; wrap an expression with ctx(expr)"
WRAP_A_VALUE = WRAP + " and a plain value with ctx(literal_constant(value, kind))"


def raises(message):
    return pytest.raises(TypeError, match=f"^{re.escape(message)}$")


def test_the_example_of_the_design_loads_only_the_core_the_booleans_and_the_context():
    code = """
from exprcore.assumptions import CExpr, Context
from exprcore.core import declare_kind, symbol
from exprcore.essentials import BoolKind

Item = declare_kind("Item")
x = symbol("x", Item)
p = symbol("p", BoolKind)
ctx = Context(p)
e = CExpr(x, ctx)

assert e.expr is x
assert e.kind is Item
assert e.context is ctx

import sys
print(*sorted(name for name in sys.modules if name.startswith("exprcore") and not name.startswith("exprcore.core.")))
"""
    run = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    assert run.stdout.split() == [
        "exprcore", "exprcore.assumptions", "exprcore.assumptions._context", "exprcore.core", "exprcore.essentials",
        "exprcore.essentials.booleans",
    ]


def test_a_context_keeps_its_assumptions_in_order_and_once_each():
    assert Context().assumptions == ()
    assert Context(q, p, q, Holds(x), p).assumptions == (q, p, Holds(x))
    assert Context(true).assumptions == (true,)


@pytest.mark.parametrize("value, written", [
    (True, "bool: True; literal_constant(True, BoolKind) is the expression that holds it"),
    (BoolKind(True), "Literal: BoolKind(True); literal_constant(BoolKind(True)) is the expression that holds it"),
    (Item(3), "Literal: Item(3)"),
    (x, "Item: x"),
    (Holds, f"{Holds.kind!r}: Holds"),
    (3, "int: 3"),
    (None, "NoneType: None"),
    ((p, q), "tuple: (p, q)"),
    (ctx, "Context: Context(p)"),
    (CExpr(p, ctx), "CExpr: CExpr(p, Context(p))"),
])
def test_an_assumption_must_be_an_expression_of_bool_kind(value, written):
    with raises(f"Context expects BoolKind expressions, got {written}"):
        Context(p, value)


def test_an_assumption_that_cannot_be_hashed_raises_the_error_of_the_expression():
    with raises("unhashable literal in expression"):
        hash(IsOpen(unhashable))
    with raises("unhashable literal in expression"):
        Context(IsOpen(unhashable))


def test_contexts_are_equal_when_they_have_the_same_set_of_assumptions():
    assert Context(p, q) == Context(q, p) and hash(Context(p, q)) == hash(Context(q, p))
    assert Context(p, p) == Context(p) and hash(Context(p, p)) == hash(Context(p))
    assert Context() == Context() and hash(Context()) == hash(Context())
    assert Context(Holds(x)) == Context(Holds(x))
    assert len({Context(p, q), Context(q, p), Context(p)}) == 2


def test_different_assumptions_with_the_same_hash_stay_apart():
    a, b = Holds(literal_constant(-1, Item)), Holds(literal_constant(-2, Item))
    assert hash(a) == hash(b) and a != b
    assert Context(a, b).assumptions == (a, b)
    assert Context(a) != Context(b)
    with pytest.raises(TypeError, match="^map expects operands with equal contexts"):
        map(never, Context(a)(x), Context(b)(x))


def test_contexts_are_compared_without_inference():
    assert Context(p) != Context(q) and Context(p) != Context(p, q) and Context(p) != Context()
    assert Context(p) != Context(Both(p, p)) and Context(p, q) != Context(Both(p, q))
    assert Context() != Context(true)


def test_a_context_equals_nothing_else():
    assert Context(p) != p and Context(p) != (p,) and Context(p) != frozenset({p}) and Context() != ()


def test_and_joins_the_assumptions_of_two_contexts():
    joined = Context(p, q) & Context(Holds(x), p)
    assert type(joined) is Context
    assert joined.assumptions == (p, q, Holds(x))
    assert ctx & other == other & ctx == Context(p, q)
    assert ctx & ctx == ctx & Context() == Context() & ctx == ctx
    assert (ctx.assumptions, other.assumptions) == ((p,), (q,))


@pytest.mark.parametrize("value", [p, True, (p,), None, CExpr(x, ctx)])
def test_and_joins_only_contexts(value):
    with pytest.raises(TypeError, match="unsupported operand"):
        ctx & value
    with pytest.raises(TypeError, match="unsupported operand"):
        value & ctx


def test_calling_a_context_pairs_an_expression_with_it():
    e = ctx(f(x))
    assert type(e) is CExpr
    assert e == CExpr(f(x), ctx)
    assert e.context is ctx and e.expr == f(x)


@pytest.mark.parametrize("e", [x, three, f, f(x), p, Holds(x), unhashable])
def test_a_constrained_expression_has_the_kind_of_its_expression(e):
    paired = CExpr(e, ctx)
    assert paired.expr is e and paired.context is ctx and paired.kind is e.kind
    assert not isinstance(paired, Expr)


@pytest.mark.parametrize("value, written", [
    (3, "int: 3"),
    (True, "bool: True"),
    (Item(3), "Literal: Item(3); literal_constant(Item(3)) is the expression that holds it"),
    (Item, "Kind: Item"),
    (ctx, "Context: Context(p)"),
    (ctx(x), "CExpr: CExpr(x, Context(p))"),
])
def test_only_an_expression_is_paired_with_a_context(value, written):
    for pair in (ctx, lambda value: CExpr(value, ctx)):
        with raises(f"CExpr expects an expression, got {written}"):
            pair(value)


@pytest.mark.parametrize("value, written", [
    (p, "BoolKind: p"), ((p,), "tuple: (p,)"), (None, "NoneType: None"), (ctx(x), "CExpr: CExpr(x, Context(p))"),
])
def test_an_expression_is_paired_only_with_a_context(value, written):
    with raises(f"CExpr expects a Context, got {written}"):
        CExpr(x, value)


@pytest.mark.parametrize("base", [Context, CExpr])
def test_contexts_and_constrained_expressions_cannot_be_subclassed(base):
    with raises(f"{base.__name__} cannot be subclassed"):
        type("Child", (base,), {})


def test_a_context_cannot_be_given_the_equality_of_a_dataclass():
    with raises("Context cannot be subclassed"):
        @dataclass(frozen=True, init=False)
        class Child(Context):
            pass


def test_a_subclass_that_a_mixin_lets_through_is_not_used():
    class Mixin:
        __slots__ = ()

        def __init_subclass__(cls):
            pass

    @dataclass(frozen=True, init=False)
    class ChildContext(Mixin, Context):
        pass

    class ChildCExpr(Mixin, CExpr):
        pass

    assert ChildContext(p) == ChildContext(q)
    for pair in (ChildContext(p), lambda e: CExpr(e, ChildContext(p))):
        with pytest.raises(TypeError, match="^CExpr expects a Context, got ChildContext: "):
            pair(x)
    with pytest.raises(TypeError, match="^map expects CExpr operands, got ChildCExpr: "):
        map(never, ChildCExpr(x, ctx))


def test_constrained_expressions_are_equal_when_both_parts_are():
    a, b = ctx(x), other(x)
    assert a.expr == b.expr
    assert a != b
    assert len({a, b, ctx(x)}) == 2
    assert ctx(x) == Context(p)(x) and hash(ctx(x)) == hash(Context(p)(x))
    assert Context(p, q)(x) == Context(q, p)(x) and hash(Context(p, q)(x)) == hash(Context(q, p)(x))
    assert ctx(x) != ctx(y)


def test_expressions_in_different_contexts_are_not_compared():
    class NeverCompared:
        def __eq__(self, other):
            raise ArithmeticError("compared")

        def __hash__(self):
            return 0

    Odd = declare_kind("Odd")
    declare_literal(NeverCompared, kind=Odd)
    a, b = literal_constant(NeverCompared(), Odd), literal_constant(NeverCompared(), Odd)
    with pytest.raises(ArithmeticError, match="^compared$"):
        a == b
    assert ctx(a) != other(b)


def test_a_constrained_expression_never_equals_an_expression():
    for context in (ctx, Context()):
        assert context(x) != x and x != context(x)
        assert not context(x) == x and not x == context(x)
    assert ctx(x) != (x, ctx) and ctx(x) != ctx


def test_a_constrained_expression_that_cannot_be_hashed_can_be_compared():
    assert ctx(unhashable) == ctx(literal_constant([1], Box))
    with raises("unhashable literal in expression"):
        hash(ctx(unhashable))


@pytest.mark.parametrize("value, name", [
    (ctx, "assumptions"), (ctx, "new"), (ctx(x), "expr"), (ctx(x), "context"), (ctx(x), "kind"), (ctx(x), "new"),
])
def test_contexts_and_constrained_expressions_cannot_be_changed(value, name):
    message = f"^a {type(value).__name__} cannot be changed$"
    with pytest.raises(AttributeError, match=message):
        setattr(value, name, x)
    with pytest.raises(AttributeError, match=message):
        delattr(value, name)


@pytest.mark.parametrize("value", [Context(), ctx, ctx(x), Context()(x)], ids=repr)
def test_contexts_and_constrained_expressions_cannot_be_copied_or_pickled(value):
    protocols = range(pickle.HIGHEST_PROTOCOL + 1)
    for use in (copy.copy, copy.deepcopy, *(partial(pickle.dumps, protocol=protocol) for protocol in protocols)):
        with raises(f"a {type(value).__name__} cannot be copied or pickled, because an expression cannot"):
            use(value)


def test_calling_init_again_changes_nothing():
    context, e = Context(p), CExpr(x, ctx)
    for value, arguments in ((context, (q,)), (e, (y, other))):
        value.__init__(*arguments)
    assert context == ctx and e == ctx(x)


def test_reprs_read_like_the_constructors():
    assert repr(Context()) == "Context()"
    assert repr(Context(q, Holds(x))) == "Context(q, Holds(x))"
    assert repr(ctx(f(x))) == "CExpr(f(x), Context(p))"


def test_map_applies_a_function_to_the_expressions():
    e = ctx(x)
    assert map(f, e) == ctx(f(x))
    assert map(g, ctx(x), ctx(y)) == ctx(g(x, y))
    assert map(lambda a: a, e) == e
    assert map(lambda *operands: operands[2], ctx(x), ctx(y), ctx(three)) == ctx(three)
    assert map(Holds, e) == ctx(Holds(x))


def test_map_keeps_the_context_object_of_the_first_operand():
    a, b = Context(p, q)(x), Context(q, p)(y)
    assert a.context is not b.context
    assert map(g, a, b).context is a.context
    assert map(g, b, a).context is b.context


def never(*operands):
    raise AssertionError("called")


def test_map_needs_an_operand():
    with raises("map expects at least one CExpr after the function; ctx(expr) makes one"):
        map(never)


@pytest.mark.parametrize("value, written", [
    (x, "Item: x" + WRAP), (3, "int: 3" + WRAP_A_VALUE), (Item(3), "Literal: Item(3)" + WRAP_A_VALUE),
    (ctx, "Context: Context(p)" + WRAP_A_VALUE),
])
def test_map_takes_only_constrained_expressions(value, written):
    for operands in ([value], [ctx(x), value], [value, ctx(x)]):
        with raises(f"map expects CExpr operands, got {written}"):
            map(never, *operands)


def test_map_refuses_operands_with_different_contexts():
    with raises(
        "map expects operands with equal contexts, got Context(p) and Context(q); "
        "wrap each .expr again with one context, as in (ctx1 & ctx2)(a.expr)"
    ):
        map(never, ctx(x), ctx(y), other(x))
    both = ctx & other
    assert map(g, both(ctx(x).expr), both(other(x).expr)) == both(g(x, x))


def test_extend_gives_the_function_the_expression_and_its_context():
    e = ctx(x)
    seen = []

    def given_p(a):
        seen.append(a)
        return f(a.expr) if p in a.context.assumptions else a.expr

    assert extend(lambda a: a.expr, e) == e
    assert extend(given_p, e).expr == given_p(e) == f(x)
    assert extend(given_p, e).context is ctx
    assert extend(given_p, other(x)) == other(x)
    assert seen[0] is e


@pytest.mark.parametrize("value, written", [
    (x, "Item: x" + WRAP), (3, "int: 3" + WRAP_A_VALUE), (ctx, "Context: Context(p)" + WRAP_A_VALUE),
])
def test_extend_takes_a_constrained_expression(value, written):
    with raises(f"extend expects a CExpr, got {written}"):
        extend(never, value)


@pytest.mark.parametrize("result, written", [
    (3, "int: 3"),
    (None, "NoneType: None"),
    (Item(3), "Literal: Item(3); literal_constant(Item(3)) is the expression that holds it"),
    (ctx(x), "CExpr: CExpr(x, Context(p))"),
])
def test_the_functions_given_to_map_and_extend_must_return_an_expression(result, written):
    for name, transform in (("map", map), ("extend", extend)):
        with raises(f"the function given to {name} must return an expression, got {written}"):
            transform(lambda e: result, ctx(x))


def test_errors_of_the_functions_given_to_map_and_extend_pass_through():
    for transform in (map, extend):
        with pytest.raises(AssertionError, match="^called$"):
            transform(never, ctx(x))
