import subprocess
import sys

import exprcore_numbers as nr
import pytest
from exprcore import core
from exprcore_numbers import BoolKind, Expr, Kind, NumberKind, declare_function, declare_kind, set_operator, symbol, symbols

SetKind = declare_kind("SetKind")

Union = declare_function("Union", nr.Many(SetKind), returns=SetKind)
Interval = declare_function("Interval", symbol("start", NumberKind), symbol("end", NumberKind), returns=SetKind)
Contains = declare_function("Contains", NumberKind, SetKind, returns=BoolKind)
set_operator(Union, "+")

x, y = symbols("x y", NumberKind)


def test_the_core_defines_no_kind_and_no_named_function():
    public = {name for name in dir(core) if not name.startswith("_")}
    assert public == set(core.__all__) == {
        "Expr",
        "FunctionKind",
        "FunctionMacro",
        "Kind",
        "KindFamily",
        "Lambda",
        "Literal",
        "LiteralDeclaration",
        "Many",
        "Symbol",
        "declare_constant",
        "declare_function",
        "declare_function_macro",
        "declare_kind",
        "declare_kind_family",
        "declare_literal",
        "is_lambda",
        "literal_constant",
        "literal_declarations",
        "symbol",
        "symbols",
    }
    assert not any(isinstance(getattr(core, name), (Kind, Expr)) for name in dir(core))


def test_a_kind_is_an_object_declared_with_declare_kind():
    for declared, name in ((NumberKind, "NumberKind"), (BoolKind, "BoolKind"), (SetKind, "SetKind")):
        assert type(declared) is Kind
        assert declared.name == name
        assert repr(declared) == name
    assert NumberKind is not BoolKind


def test_every_call_of_declare_kind_makes_a_different_kind():
    a, b = declare_kind("Twin"), declare_kind("Twin")
    assert a is not b
    f = declare_function("f", a, returns=a)
    with pytest.raises(TypeError, match=r"^f expects Twin, got Twin: t$"):
        f(symbol("t", b))
    assert symbol("t", a) != symbol("t", b)


def test_calling_a_kind_makes_a_leaf_of_that_kind():
    s = symbol("S", SetKind)
    assert type(s) is Expr
    assert s.kind is SetKind
    assert (s.head, s.name, s.args, repr(s)) == (None, "S", (), "S")
    with pytest.raises(TypeError):
        SetKind(1)
    with pytest.raises(TypeError):
        SetKind()


def test_calling_a_kind_takes_only_one_value():
    message = r"^{} takes 1 argument, the value of a literal, got {}$"
    with pytest.raises(TypeError, match=message.format("NumberKind", 4)):
        NumberKind("Add", x, 1, [2])
    with pytest.raises(TypeError, match=message.format("NumberKind", 3)):
        NumberKind("Add", x, y)
    with pytest.raises(TypeError, match=message.format("NumberKind", 2)):
        NumberKind("sin", x < y)
    with pytest.raises(TypeError, match=message.format("SetKind", 2)):
        SetKind("S", "T")
    with pytest.raises(TypeError):
        NumberKind("x", args=(y,))


def test_a_leaf_has_no_arguments_and_nodes_are_built_by_functions():
    for leaf in (x, symbol("x", NumberKind), symbol("p", BoolKind), symbol("S", SetKind)):
        assert leaf.args == ()
    assert nr.Add(x, y) == x + y
    assert nr.Add(x, y).args == (x, y)
    assert nr.sin(x).args == (x,)
    assert Contains(x, symbol("S", SetKind)).args == (x, symbol("S", SetKind))
    stack = [nr.Eq(nr.sin(x) * y + x, nr.Pow(x, y)), Contains(x, Union(Interval(x, y)))]
    while stack:
        node = stack.pop()
        assert type(node) is Expr
        stack.extend(node.args)


def test_expr_cannot_be_called_or_subclassed():
    with pytest.raises(TypeError):
        Expr("x")
    with pytest.raises(TypeError):
        class Sub(Expr):
            pass


def test_kind_is_read_only():
    with pytest.raises(AttributeError):
        x.kind = BoolKind
    with pytest.raises(AttributeError):
        x.head = "y"


def test_a_new_kind_in_signatures():
    s = symbol("S", SetKind)
    i = Interval(x, y)
    assert i.kind is SetKind
    assert (i.start, i.end) == (x, y)
    u = Union(i, s, s)
    assert u.kind is SetKind
    assert repr(u) == "Union(Interval(x, y), S, S)"
    c = Contains(x, u)
    assert c.kind is BoolKind
    assert repr(c) == "Contains(x, Union(Interval(x, y), S, S))"


def test_a_new_kind_is_checked_against_the_others():
    s = symbol("S", SetKind)
    with pytest.raises(TypeError, match=r"^Union expects SetKind, got NumberKind: x$"):
        Union(s, x)
    with pytest.raises(TypeError, match=r"^Contains expects NumberKind, got SetKind: S$"):
        Contains(s, s)
    with pytest.raises(TypeError, match=r"^sin expects NumberKind, got SetKind: S$"):
        nr.sin(s)
    with pytest.raises(TypeError, match=r"^Contains expects SetKind, got BoolKind: Lt\(x, y\)$"):
        Contains(x, x < y)
    assert symbol("p", SetKind) != symbol("p", NumberKind)
    assert symbol("p", SetKind) != symbol("p", BoolKind)
    assert hash(symbol("p", SetKind)) != hash(symbol("p", NumberKind))


def test_operators_are_registered_for_each_kind():
    s, t = symbols("S T", SetKind)
    assert repr(s + t) == "Union(S, T)"
    assert repr(x + y) == "Add(x, y)"
    assert (s + t).kind is SetKind
    with pytest.raises(TypeError, match=r"^Union expects SetKind, got NumberKind: x$"):
        s + x
    with pytest.raises(TypeError, match=r"^Add expects NumberKind, got SetKind: S$"):
        x + s
    with pytest.raises(TypeError, match="unsupported operand"):
        s * t
    with pytest.raises(TypeError, match="not supported between instances"):
        s < t


def test_set_operator_once_for_each_kind_and_operator():
    with pytest.raises(ValueError, match=r"^the \+ operator is already set for NumberKind$"):
        set_operator(nr.Add, "+")
    with pytest.raises(ValueError, match=r"^the \+ operator is already set for SetKind$"):
        set_operator(Union, "+")
    with pytest.raises(ValueError, match='^unknown operator "%"$'):
        set_operator(nr.Add, "%")
    with pytest.raises(TypeError):
        set_operator("Mul", "*")


def test_only_a_kind_is_accepted_where_a_kind_is_expected():
    for not_a_kind, text in ((Expr, "<class 'exprcore.Expr'>"), (int, "<class 'int'>"), (x + 1, r"Add\(x, 1\)"), ("NumberKind", "'NumberKind'"), (Kind, "<class 'exprcore.Kind'>")):
        with pytest.raises(TypeError, match=f"^expected a kind, got {text}$"):
            declare_function("f", not_a_kind, returns=NumberKind)
        with pytest.raises(TypeError, match=f"^expected a kind, got {text}$"):
            nr.Many(not_a_kind)
        with pytest.raises(ValueError, match=f"^returns must be a kind, got {text}$"):
            declare_function("f", NumberKind, returns=not_a_kind)


def test_an_argument_must_be_an_expression():
    for value, text in ((1.5, "float: 1.5"), ("x", "str: 'x'"), (NumberKind, "Kind: NumberKind"), (None, "NoneType: None")):
        with pytest.raises(TypeError, match=f"^sin expects NumberKind, got {text}$"):
            nr.sin(value)


FINALIZER_THAT_BUILDS_THE_KIND_BEING_BUILT = """
import gc
from exprcore.core import FunctionKind, declare_kind, declare_kind_family

class BuildsWhenFreed:
    def __init__(self, build):
        self.build, self.itself = build, self

    def __del__(self):
        built.append(self.build())

built = []
Family = declare_kind_family("Family")
for build in (lambda: Family(K), lambda: FunctionKind((K,), K)):
    for allocations_before_a_collection in range(1, 60):
        K = declare_kind("K")
        gc.collect()
        BuildsWhenFreed(build)
        gc.set_threshold(allocations_before_a_collection)
        kind = build()
        gc.set_threshold(0)
        gc.collect()
        assert built.pop() is kind and not built
print("done")
"""


def test_a_finalizer_may_build_the_kind_that_is_being_built():
    run = subprocess.run(
        [sys.executable, "-c", FINALIZER_THAT_BUILDS_THE_KIND_BEING_BUILT],
        check=True, capture_output=True, text=True, timeout=30,
    )
    assert run.stdout == "done\n"
