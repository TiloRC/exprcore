import threading

import exprcore_numbers as nr
import pytest
from exprcore_numbers import (
    BoolKind, Expr, Kind, KindFamily, NumberKind, declare_function, declare_kind,
    declare_kind_family, set_operator,
)
from exprcore.assumptions import true
from exprcore.core import symbol, symbols

TupleKind = declare_kind_family("TupleKind")
MatrixKind = declare_kind_family("MatrixKind", params=1)

Pair = TupleKind(NumberKind, BoolKind)
Piece = declare_function("Piece", symbol("expr", NumberKind), symbol("condition", BoolKind), returns=Pair, domain=true)

x, y = symbols("x y", NumberKind)


def test_a_family_is_an_object_declared_with_declare_kind_family():
    assert type(TupleKind) is KindFamily
    assert (TupleKind.name, TupleKind.params) == ("TupleKind", None)
    assert (MatrixKind.name, MatrixKind.params) == ("MatrixKind", 1)
    assert repr(TupleKind) == "<kind family TupleKind>"
    assert repr(MatrixKind) == "<kind family MatrixKind>"


def test_instantiating_a_family_gives_a_kind():
    assert type(Pair) is Kind
    assert type(MatrixKind(NumberKind)) is Kind
    assert Pair.name == repr(Pair) == "TupleKind(NumberKind, BoolKind)"
    assert repr(MatrixKind(NumberKind)) == "MatrixKind(NumberKind)"
    assert repr(TupleKind(NumberKind)) == "TupleKind(NumberKind)"
    assert repr(TupleKind(NumberKind, NumberKind, BoolKind)) == "TupleKind(NumberKind, NumberKind, BoolKind)"


def test_the_same_parameters_give_the_same_kind():
    assert TupleKind(NumberKind, BoolKind) is Pair
    assert MatrixKind(NumberKind) is MatrixKind(NumberKind)
    assert MatrixKind(Pair) is MatrixKind(TupleKind(NumberKind, BoolKind))


def test_different_parameters_give_different_kinds():
    kinds = [
        Pair,
        TupleKind(BoolKind, NumberKind),
        TupleKind(NumberKind),
        TupleKind(NumberKind, BoolKind, BoolKind),
        TupleKind(NumberKind, NumberKind),
        MatrixKind(NumberKind),
        MatrixKind(BoolKind),
    ]
    assert len({id(k) for k in kinds}) == len(kinds)


def test_different_families_give_different_kinds():
    other = declare_kind_family("TupleKind")
    assert other is not TupleKind
    assert other(NumberKind, BoolKind) is not Pair
    assert other(NumberKind, BoolKind).name == Pair.name
    assert TupleKind(NumberKind) is not MatrixKind(NumberKind)


def test_parameters_can_be_parametrised_kinds():
    nested = TupleKind(MatrixKind(NumberKind), Pair)
    assert nested is TupleKind(MatrixKind(NumberKind), TupleKind(NumberKind, BoolKind))
    assert repr(nested) == "TupleKind(MatrixKind(NumberKind), TupleKind(NumberKind, BoolKind))"
    assert nested.params == (MatrixKind(NumberKind), Pair)
    assert nested.params[1].params == (NumberKind, BoolKind)
    deep = MatrixKind(MatrixKind(MatrixKind(NumberKind)))
    assert deep is MatrixKind(MatrixKind(MatrixKind(NumberKind)))
    assert repr(deep) == "MatrixKind(MatrixKind(MatrixKind(NumberKind)))"


def test_parameters_can_be_plain_kinds_declared_anywhere():
    local = declare_kind("Local")
    assert TupleKind(local, local) is TupleKind(local, local)
    assert TupleKind(local) is not TupleKind(declare_kind("Local"))


def test_a_kind_shows_its_family_and_parameters():
    assert Pair.family is TupleKind
    assert Pair.params == (NumberKind, BoolKind)
    assert MatrixKind(BoolKind).family is MatrixKind
    assert MatrixKind(BoolKind).params == (BoolKind,)
    assert NumberKind.family is None
    assert NumberKind.params == ()
    assert declare_kind("Plain").family is None


def test_a_symbol_of_an_instantiated_kind_is_a_leaf():
    A = symbol("A", MatrixKind(NumberKind))
    assert type(A) is Expr
    assert A.kind is MatrixKind(NumberKind)
    assert (A.head, A.name, A.args, repr(A)) == (None, "A", (), "A")
    with pytest.raises(TypeError, match=r"^MatrixKind\(NumberKind\) takes 1 argument, the value of a literal, got 2; "):
        MatrixKind(NumberKind)("MatMul", A)


def test_an_instantiated_kind_in_signatures():
    p = Piece(x, x < y)
    assert p.kind is Pair
    assert repr(p) == "Piece(x, Lt(x, y))"
    assert (p.expr, p.condition) == (x, x < y)
    Matrix = MatrixKind(NumberKind)
    MatAdd = declare_function("MatAdd", nr.Many(Matrix), returns=Matrix, domain=true)
    Trace = declare_function("Trace", Matrix, returns=NumberKind, domain=true)
    First = declare_function("First", Pair, returns=NumberKind, domain=true)
    A, B = symbols("A B", Matrix)
    assert MatAdd(A, B).kind is Matrix
    assert Trace(MatAdd(A, B)).kind is NumberKind
    assert repr(First(p) + x) == "Add(First(Piece(x, Lt(x, y))), x)"
    assert symbol("C", MatrixKind(NumberKind)).kind is Matrix
    assert Trace(symbol("C", MatrixKind(NumberKind))).kind is NumberKind


def test_a_function_shows_what_was_declared():
    Matrix = MatrixKind(NumberKind)
    MatAdd = declare_function("MatAdd", Matrix, nr.Many(Matrix), returns=Matrix, domain=true)
    assert MatAdd.name == "MatAdd"
    assert MatAdd.kind.inputs == (Matrix, nr.Many(Matrix)) and MatAdd.kind.output is Matrix
    assert MatAdd.names == ()
    assert Piece.kind.inputs == (NumberKind, BoolKind)
    assert Piece.kind.output is Pair and Piece.names == ("expr", "condition")
    assert nr.Add.kind.inputs == (nr.Many(NumberKind),)
    with pytest.raises(AttributeError):
        Piece.names = ()


def test_an_instantiated_kind_is_checked():
    Matrix = MatrixKind(NumberKind)
    Trace = declare_function("Trace", Matrix, returns=NumberKind, domain=true)
    with pytest.raises(TypeError, match=r"^Trace expects MatrixKind\(NumberKind\), got MatrixKind\(BoolKind\): P$"):
        Trace(symbol("P", MatrixKind(BoolKind)))
    with pytest.raises(TypeError, match=r"^Trace expects MatrixKind\(NumberKind\), got NumberKind: x$"):
        Trace(x)
    with pytest.raises(TypeError, match=r"^sin expects NumberKind, got TupleKind\(NumberKind, BoolKind\): Piece\(x, Lt\(x, y\)\)$"):
        nr.sin(Piece(x, x < y))
    with pytest.raises(TypeError, match=r"^Piece expects BoolKind, got NumberKind: y$"):
        Piece(x, y)


def test_the_result_kind_is_the_declared_one():
    Wrap = declare_function("Wrap", nr.Many(MatrixKind(NumberKind)), returns=Pair, domain=true)
    assert Wrap(symbol("A", MatrixKind(NumberKind))).kind is Pair


def test_an_instantiated_kind_has_its_own_operators():
    Matrix = MatrixKind(declare_kind("Scalar"))
    MatMul = declare_function("MatMul", nr.Many(Matrix), returns=Matrix, domain=true)
    set_operator(Matrix, "*", MatMul)
    A, B = symbol("A", Matrix), symbol("B", MatrixKind(Matrix.params[0]))
    assert repr(A * B) == "MatMul(A, B)"
    assert (A * B).kind is Matrix
    with pytest.raises(ValueError, match=r"^the \* operator is already set for MatrixKind\(Scalar\)$"):
        set_operator(MatrixKind(Matrix.params[0]), "*", MatMul)
    with pytest.raises(TypeError, match="unsupported operand"):
        symbol("P", MatrixKind(BoolKind)) * symbol("Q", MatrixKind(BoolKind))
    with pytest.raises(TypeError, match="unsupported operand"):
        symbol("p", Pair) + symbol("q", Pair)


def test_equality_and_hash_distinguish_parameters():
    a, b = symbol("p", MatrixKind(NumberKind)), symbol("p", MatrixKind(BoolKind))
    assert a != b
    assert hash(a) != hash(b)
    assert a == symbol("p", MatrixKind(NumberKind))
    assert hash(a) == hash(symbol("p", MatrixKind(NumberKind)))
    assert symbol("p", TupleKind(NumberKind, BoolKind)) != symbol("p", TupleKind(BoolKind, NumberKind))
    assert symbol("p", MatrixKind(NumberKind)) != symbol("p", TupleKind(NumberKind))
    assert symbol("p", MatrixKind(NumberKind)) != symbol("p", NumberKind)
    assert len({a, b, symbol("p", MatrixKind(NumberKind)), symbol("p", NumberKind)}) == 3


def test_wrong_number_of_parameters():
    with pytest.raises(TypeError, match=r"^MatrixKind takes 1 parameter, got 2$"):
        MatrixKind(NumberKind, BoolKind)
    with pytest.raises(TypeError, match=r"^MatrixKind takes 1 parameter, got 0$"):
        MatrixKind()
    Map = declare_kind_family("Map", params=2)
    assert repr(Map(NumberKind, BoolKind)) == "Map(NumberKind, BoolKind)"
    with pytest.raises(TypeError, match=r"^Map takes 2 parameters, got 1$"):
        Map(NumberKind)


def test_zero_parameters():
    with pytest.raises(TypeError, match=r"^TupleKind takes at least 1 parameter, got 0$"):
        TupleKind()
    for params in (0, -1):
        with pytest.raises(ValueError, match=f"^Empty: params must be at least 1, got {params}$"):
            declare_kind_family("Empty", params=params)
    with pytest.raises(TypeError):
        declare_kind_family("Bad", params="1")


def test_a_parameter_must_be_a_kind():
    for not_a_kind, text in (
        (1, "1"),
        ("NumberKind", "'NumberKind'"),
        (x, "x"),
        (MatrixKind, "<kind family MatrixKind>"),
        (Kind, "<class 'exprcore.Kind'>"),
        (None, "None"),
    ):
        with pytest.raises(TypeError, match=f"^expected a kind, got {text}$"):
            TupleKind(NumberKind, not_a_kind)
        with pytest.raises(TypeError, match=f"^expected a kind, got {text}$"):
            MatrixKind(not_a_kind)
    with pytest.raises(TypeError):
        MatrixKind(param=NumberKind)


def test_a_family_is_not_a_kind():
    with pytest.raises(TypeError, match=r"^expected a kind, got <kind family TupleKind>$"):
        declare_function("f", TupleKind, returns=NumberKind, domain=true)
    with pytest.raises(ValueError, match=r"^returns must be a kind, got <kind family TupleKind>$"):
        declare_function("f", NumberKind, returns=TupleKind, domain=true)
    with pytest.raises(TypeError, match=r"^expected a kind, got <kind family TupleKind>$"):
        set_operator(TupleKind, "+", nr.Add)


def test_kinds_and_families_are_read_only():
    with pytest.raises(AttributeError):
        Pair.family = MatrixKind
    with pytest.raises(AttributeError):
        Pair.params = ()
    with pytest.raises(AttributeError):
        TupleKind.params = 3


def test_instantiation_from_many_threads_gives_one_kind():
    Family = declare_kind_family("Family")
    barrier = threading.Barrier(8)
    results = []

    def work():
        barrier.wait()
        results.append([Family(NumberKind, MatrixKind(BoolKind)) for _ in range(200)])

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    first = results[0][0]
    assert all(made is first for batch in results for made in batch)
    assert len(results) == 8
