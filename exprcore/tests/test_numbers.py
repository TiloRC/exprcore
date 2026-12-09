from fractions import Fraction

import exprcore_numbers as nr
import pytest
from exprcore.assumptions import true
from exprcore_logic import And
from exprcore_numbers import BoolKind, NumberKind, Symbol, declare_function, declare_kind, symbol, symbols
from exprcore.core import literal_constant

x, y = symbols("x y", NumberKind)
p = symbol("p", BoolKind)


def test_a_kind_declares_its_literal_types():
    assert NumberKind.literals == (int, Fraction) and BoolKind.literals == (bool,)
    assert declare_kind("K", literals=(int, float)).literals == (int, float)
    assert nr.FunctionKind((NumberKind,), NumberKind).literals == ()
    assert nr.declare_kind_family("Box")(NumberKind).literals == ()
    with pytest.raises(ValueError, match="^S: str cannot be a literal type"):
        declare_kind("S", literals=(int, str))
    with pytest.raises(TypeError, match="^T: literals must be a type or a tuple of types, got 3$"):
        declare_kind("T", literals=3)


def test_literal_constant_makes_a_leaf_that_holds_a_literal():
    three = literal_constant(3, NumberKind)
    assert three.is_literal_constant and not three.is_symbol and not x.is_literal_constant
    assert (three.literal, three.kind, three.name, three.head, three.args) == (NumberKind(3), NumberKind, None, NumberKind(3), ())
    assert repr(three) == "3" and isinstance(three, nr.Expr)
    with pytest.raises(TypeError, match=r"^NumberKind takes a literal of type int or Fraction, got bool: True$"):
        literal_constant(True, NumberKind)
    with pytest.raises(TypeError, match="^NumberKind takes .*, got float: 1.5$"):
        literal_constant(1.5, NumberKind)
    with pytest.raises(TypeError, match=r"^BoolKind takes a literal of type bool, got int: 1$"):
        literal_constant(1, BoolKind)


def test_literal_constant_equality_and_hash():
    assert literal_constant(3, NumberKind) == literal_constant(3, NumberKind) and hash(literal_constant(3, NumberKind)) == hash(literal_constant(3, NumberKind))
    assert literal_constant(3, NumberKind) != symbol("3", NumberKind) and (literal_constant(3, NumberKind) == 3) is False
    assert literal_constant(10**30, NumberKind) == literal_constant(10**30, NumberKind)
    Other = declare_kind("Other", literals=(int, float))
    assert Other(3) != literal_constant(3, NumberKind)
    assert Other(1) != Other(1.0)
    assert len({literal_constant(1, NumberKind), literal_constant(1, NumberKind), Other(1), Other(1.0)}) == 3


def test_a_value_takes_the_kind_of_its_position():
    assert nr.sin(1) == nr.sin(literal_constant(1, NumberKind))
    assert nr.Add(x, 1, 2).args == (x, literal_constant(1, NumberKind), literal_constant(2, NumberKind))
    assert repr(nr.Pow(x, 2)) == "Pow(x, 2)"
    with pytest.raises(TypeError, match="^And expects BoolKind, got int: 1$"):
        And(p, 1)
    with pytest.raises(TypeError, match="^Add expects NumberKind, got bool: True$"):
        nr.Add(x, True)
    D = declare_function("D", NumberKind, Symbol(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(TypeError, match="^D expects a NumberKind symbol, got NumberKind: 1$"):
        D(x, 1)


def test_operators_with_an_int_build_inert_trees():
    assert x + 1 == nr.Add(x, 1)
    assert repr(x - 1) == "Add(x, Mul(-1, 1))"
    assert repr(x / 2) == "Mul(x, Pow(2, -1))"
    assert x ** 2 == nr.Pow(x, 2) and (x < 1) == nr.Lt(x, 1)
    assert (1 < x) == nr.Gt(x, 1)
    assert repr(literal_constant(2, NumberKind) + 3) == "Add(2, 3)"


def test_reflected_operators():
    assert 1 + x == nr.Add(1, x)
    assert repr(1 - x) == "Add(1, Mul(-1, x))"
    assert (2 * x, 2 ** x) == (nr.Mul(2, x), nr.Pow(2, x))
    assert repr(1 / x) == "Mul(1, Pow(x, -1))"
    for value in (1.5, True):
        with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for \+"):
            value + x
    with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for \*"):
        2 * p


def test_lambda_with_a_literal_body():
    assert repr(nr.Lambda(x, literal_constant(1, NumberKind))) == "Lambda(x, 1)"
    with pytest.raises(TypeError, match="^the body of a Lambda must be an expression, got 1$"):
        nr.Lambda(x, 1)
