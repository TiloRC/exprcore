import threading

import exprcore_numbers as nr
import pytest
from exprcore_numbers import (
    BoolKind,
    Expr,
    FunctionKind,
    Lambda,
    Many,
    NumberKind,
    Symbol,
    is_lambda,
)
from exprcore.core import declare_function, literal_constant, symbol, symbols
from exprcore.essentials import functions

x, y = symbols("x y", NumberKind)
p = symbol("p", BoolKind)
NumToNum = FunctionKind((NumberKind,), NumberKind)
f = symbol("f", NumToNum)
Apply = declare_function("Apply", symbol("fn", NumToNum), symbol("point", NumberKind), returns=NumberKind)
Derivative = declare_function("Derivative", NumberKind, Symbol(NumberKind), returns=NumberKind)


def test_a_declared_function_is_an_expression_of_a_function_kind():
    assert type(nr.sin) is Expr
    assert nr.sin.kind is NumToNum
    assert nr.Eq.kind is FunctionKind((NumberKind, NumberKind), BoolKind)
    assert (NumToNum.inputs, NumToNum.output) == ((NumberKind,), NumberKind)
    assert (nr.sin.name, nr.sin.head, nr.sin.args, nr.sin.is_symbol) == ("sin", None, (), False)
    assert repr(nr.sin) == "sin"
    assert repr(FunctionKind((Many(NumberKind),), NumberKind)) == "FunctionKind((Many(NumberKind),), NumberKind)"
    assert NumberKind.inputs is None and NumberKind.output is None


def test_function_kinds_are_compared_by_identity_and_nest():
    assert FunctionKind((NumberKind,), NumberKind) is NumToNum
    assert FunctionKind((NumberKind,), BoolKind) is not NumToNum
    assert FunctionKind((Many(NumberKind),), NumberKind) is not FunctionKind((), NumberKind)
    higher = FunctionKind((NumToNum,), NumToNum)
    assert higher.inputs[0] is NumToNum and higher.output is NumToNum
    assert nr.declare_kind_family("Box", params=1)(NumToNum).params == (NumToNum,)
    with pytest.raises(TypeError, match="^FunctionKind: inputs must be a tuple of kinds, got NumberKind$"):
        FunctionKind(NumberKind, NumberKind)


def test_declared_and_unknown_functions_can_be_passed_and_applied():
    assert repr(Apply(nr.sin, x)) == "Apply(sin, x)"
    assert repr(Apply(f, x)) == "Apply(f, x)"
    assert f.is_symbol and f.kind is NumToNum
    assert f(x).head is f and f(x).args == (x,) and f(x).kind is NumberKind
    assert repr(f(f(x)) + y) == "Add(f(f(x)), y)"
    g = symbol("g", FunctionKind((NumToNum,), NumToNum))
    assert repr(g(nr.sin)(x)) == "g(sin)(x)"
    assert g(nr.sin)(x).head.head is g


def test_wrong_kind_wrong_count_and_calling_a_non_function():
    with pytest.raises(TypeError, match=r"^f expects NumberKind, got BoolKind: p$"):
        f(p)
    with pytest.raises(TypeError, match=r"^f takes 1 arguments, got 2$"):
        f(x, y)
    with pytest.raises(TypeError, match=r"^Apply expects FunctionKind\(\(NumberKind,\), NumberKind\), got FunctionKind\(\(NumberKind, NumberKind\), BoolKind\): Lt$"):
        Apply(nr.Lt, x)
    with pytest.raises(TypeError, match=r"^x is of kind NumberKind, which is not a function kind, so it cannot be called$"):
        x(y)
    with pytest.raises(TypeError, match=r"^Add\(x, y\) is of kind NumberKind, "):
        (x + y)(y)


def test_a_run_of_arguments():
    Max = declare_function("Max", NumberKind, Many(NumberKind), returns=NumberKind)
    assert Max.kind is FunctionKind((NumberKind, Many(NumberKind)), NumberKind)
    assert Max.params == (NumberKind, Many(NumberKind))
    assert repr(Max(x, y, x)) == "Max(x, y, x)"
    with pytest.raises(TypeError, match=r"^Max takes at least 1 arguments, got 0$"):
        Max()
    with pytest.raises(TypeError, match=r"^Max expects NumberKind, got BoolKind: p$"):
        Max(x, p)


def test_a_run_variable_is_a_symbol_of_a_run_kind():
    terms = symbol("terms", Many(NumberKind))
    assert terms.is_symbol and terms.kind is Many(NumberKind)
    assert Many(NumberKind).family is Many and Many(NumberKind).params == (NumberKind,)
    assert nr.Add.kind is FunctionKind((Many(NumberKind),), NumberKind)
    assert nr.Add.names == ("terms",)
    assert nr.Add(x, y, 1).terms == (x, y, literal_constant(1, NumberKind)) and nr.Add().terms == ()
    Shift = declare_function("Shift", symbol("by", NumberKind), symbol("values", Many(NumberKind)), returns=NumberKind)
    assert (Shift(x, y, 1).by, Shift(x, y, 1).values) == (x, (y, literal_constant(1, NumberKind)))


def test_a_run_variable_is_not_an_argument():
    terms = symbol("terms", Many(NumberKind))
    with pytest.raises(TypeError, match=r"^Add expects NumberKind, got Many\(NumberKind\): terms$"):
        nr.Add(x, terms)
    with pytest.raises(TypeError, match=r"^Ne expects NumberKind, got Many\(NumberKind\): terms$"):
        nr.Ne(terms, 0)


def test_where_a_run_kind_is_refused():
    with pytest.raises(TypeError, match=r"^a run can only be the last input, got Many\(NumberKind\) at position 0$"):
        FunctionKind((Many(NumberKind), NumberKind), NumberKind)
    with pytest.raises(TypeError, match=r"^a function cannot return a run, got Many\(NumberKind\)$"):
        declare_function("f", x, returns=Many(NumberKind))
    with pytest.raises(TypeError, match=r"^Many\(Many\(NumberKind\)\) is a run of runs, which is not supported$"):
        FunctionKind((Many(Many(NumberKind)),), NumberKind)
    with pytest.raises(TypeError, match=r"^f: a run cannot be marked Symbol\(Many\(NumberKind\)\)$"):
        declare_function("f", Symbol(Many(NumberKind)), returns=NumberKind)
    with pytest.raises(TypeError, match=r"^Many\(NumberKind\) takes no literals, got int: 1$"):
        Many(NumberKind)(1)


def test_two_declarations_with_the_same_name_are_different():
    a = declare_function("a", NumberKind, returns=NumberKind)
    b = declare_function("a", NumberKind, returns=NumberKind)
    assert a.kind is b.kind
    assert a != b and a == a
    assert a(x) != b(x) and a(x) == a(x)
    assert repr(a(x)) == repr(b(x)) == "a(x)"


def test_symbol_positions():
    assert Derivative.kind is FunctionKind((NumberKind, NumberKind), NumberKind)
    assert Derivative.kind.inputs == (NumberKind, NumberKind)
    assert repr(Derivative.params) == "(NumberKind, Symbol(NumberKind))"
    assert Derivative.params[1].kind is NumberKind
    assert nr.sin.params == (NumberKind,) and x.params is None
    assert repr(Derivative(nr.sin(x), x)) == "Derivative(sin(x), x)"
    with pytest.raises(TypeError, match=r"^Derivative expects a NumberKind symbol, got NumberKind: sin\(x\)$"):
        Derivative(x, nr.sin(x))
    with pytest.raises(TypeError, match=r"^Derivative expects NumberKind, got BoolKind: p$"):
        Derivative(x, p)
    unknown = symbol("unknown", Derivative.kind)
    assert repr(unknown(x, nr.sin(x))) == "unknown(x, sin(x))"


def test_lambda_is_an_application_of_a_function_named_lambda():
    one = Lambda(x, nr.sin(x))
    assert is_lambda(one) and one.kind is NumToNum
    assert one.args == (x, nr.sin(x)) and one.head.name == "Lambda"
    assert repr(one.head.params) == "(Symbol(NumberKind), NumberKind)"
    assert repr(one) == "Lambda(x, sin(x))"
    two = Lambda((x, y), x < y)
    assert two.kind is FunctionKind((NumberKind, NumberKind), BoolKind)
    assert repr(two) == "Lambda(x, y, Lt(x, y))"
    assert Lambda(y, nr.cos(y)).head is one.head
    assert Lambda((x,), x) == Lambda(x, x)
    assert not is_lambda(nr.sin(x)) and not is_lambda(x) and not is_lambda(1)
    assert repr(Apply(Lambda(x, x * x), y)) == "Apply(Lambda(x, Mul(x, x)), y)"


def test_lambda_errors():
    with pytest.raises(TypeError, match=r"^Lambda expects a NumberKind symbol, got NumberKind: Add\(x, y\)$"):
        Lambda(x + y, x)
    with pytest.raises(TypeError, match=r"^Lambda expects a FunctionKind\(\(NumberKind,\), NumberKind\) symbol, "):
        Lambda(nr.sin, x)
    with pytest.raises(ValueError, match=r"^Lambda variables must have different names, got x more than once$"):
        Lambda((x, y, symbol("x", NumberKind)), x)
    with pytest.raises(ValueError, match=r"^Lambda variables must have different names"):
        Lambda((x, symbol("x", BoolKind)), x)
    with pytest.raises(TypeError, match=r"^Lambda takes at least one variable"):
        Lambda((), x)
    with pytest.raises(TypeError, match=r"^the body of a Lambda must be an expression, got 1$"):
        Lambda(x, 1)


def test_applying_a_lambda_is_inert():
    square = Lambda(x, x * x)
    applied = square(y)
    assert applied.head is square and applied.args == (y,)
    assert applied.kind is NumberKind and not is_lambda(applied)
    assert repr(applied) == "Lambda(x, Mul(x, x))(y)"
    assert applied != y * y
    with pytest.raises(TypeError, match=r"^Lambda\(x, Mul\(x, x\)\) expects NumberKind, got BoolKind: p$"):
        square(p)


def test_equality_and_hash_across_forms():
    named = symbol("sin", NumberKind)
    sin_x = nr.sin(x)
    forms = [named, nr.sin, sin_x, Lambda(x, sin_x), symbol("sin", NumToNum), nr.Add(), symbol("Add", NumberKind)]
    for i, a in enumerate(forms):
        for j, b in enumerate(forms):
            assert (a == b) is (i == j)
    assert repr(nr.Add()) == repr(symbol("Add", NumberKind)) == "Add"
    assert len(set(forms)) == len(forms)
    assert hash(nr.sin(x)) == hash(sin_x) and hash(symbol("sin", NumberKind)) == hash(named)
    assert hash(Lambda(x, sin_x)) == hash(Lambda(symbol("x", NumberKind), nr.sin(x)))
    assert Lambda(x, x) != Lambda(y, y)
    assert hash(f(x)) == hash(symbol("f", NumToNum)(x)) and f(x) == symbol("f", NumToNum)(x)


def test_a_function_takes_kinds_or_distinctly_named_symbols():
    with pytest.raises(ValueError, match="f has two parameters named x"):
        declare_function("f", x, symbol("x", BoolKind), returns=NumberKind)
    with pytest.raises(TypeError, match="either every parameter of f is a symbol or none is"):
        declare_function("f", x, Symbol(NumberKind), returns=NumberKind)
    with pytest.raises(TypeError, match="names cannot be given with symbol parameters"):
        declare_function("f", x, returns=NumberKind, names=("other",))
    with pytest.raises(ValueError, match="f has two parameters named x"):
        declare_function("f", NumberKind, BoolKind, returns=NumberKind, names=("x", "x"))
    with pytest.raises(TypeError, match="domain"):
        declare_function("f", x, returns=NumberKind, domain=p)


def test_named_arguments_come_from_the_head():
    a = Apply(nr.sin, x)
    assert (a.fn, a.point) == (nr.sin, x)
    assert nr.Eq(x, y).lhs == x
    assert Apply.names == ("fn", "point") and nr.sin.names == ("x",)
    assert Derivative.names == ()
    with pytest.raises(AttributeError):
        f(x).lhs


def test_set_operator_takes_any_expression_of_a_function_kind():
    Point = nr.declare_kind("Point")
    join = symbol("join", FunctionKind((Point, Point), Point))
    nr.set_operator(join, "+")
    P, Q = symbols("P Q", Point)
    assert repr(P + Q) == "join(P, Q)" and (P + Q).head is join
    with pytest.raises(TypeError, match=r"^set_operator expects an expression of a function kind or a function macro, got x$"):
        nr.set_operator(x, "*")


def test_the_same_function_kind_from_many_threads():
    Fresh = nr.declare_kind("Fresh")
    barrier = threading.Barrier(8)
    made = []

    def make():
        barrier.wait()
        made.append([FunctionKind((Fresh, NumberKind, Many(Fresh)), Fresh) for _ in range(200)])

    threads = [threading.Thread(target=make) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(made) == 8 and all(kind is made[0][0] for batch in made for kind in batch)


def test_is_lambda_of_what_is_not_a_lambda_is_false():
    named_lambda = declare_function("Lambda", Symbol(NumberKind), NumberKind, returns=NumToNum)
    Listed = nr.declare_kind("Listed")
    nr.declare_literal(list, kind=Listed)
    node = literal_constant([1], Listed)
    from_list = declare_function("from_list", Listed, returns=NumToNum)
    unhashable = [node, from_list(node), from_list(node)(x)]
    others = [f(x), named_lambda(x, x), Lambda(x, x).head, Lambda(x, x)(y), nr.sin, nr.Add(), literal_constant(1, NumberKind)]
    for e in [*unhashable, *others, None, [], Listed([1]), NumberKind, nr.Sub, Lambda]:
        assert is_lambda(e) is False


def test_the_first_lambdas_of_a_kind_from_many_threads_have_one_head():
    for _ in range(100):
        fresh = symbol("fresh", nr.declare_kind("Fresh"))
        barrier = threading.Barrier(4)
        made = []

        def make():
            barrier.wait()
            e = Lambda(fresh, fresh)
            made.append((e, is_lambda(e)))

        threads = [threading.Thread(target=make) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(made) == 4 and all(found for _, found in made)
        assert all(e.head is made[0][0].head and e == made[0][0] for e, _ in made)
    assert functions._lambda_heads == set(functions._lambda_functions.values())


def test_a_declared_constant_of_a_function_kind_is_a_function_without_names():
    c = nr.declare_constant("c", FunctionKind((NumberKind,), NumberKind))
    x = symbol("x", NumberKind)
    assert c.is_constant and c.names == () and c.params == (NumberKind,)
    assert repr(c(x)) == "c(x)"


def test_pow_with_a_modulus_is_refused():
    with pytest.raises(TypeError, match="modulus"):
        pow(2, symbol("x", NumberKind), 3)
    with pytest.raises(TypeError, match="modulus"):
        pow(symbol("x", NumberKind), 2, 3)
