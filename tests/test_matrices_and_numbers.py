import pytest

from exprcore.assumptions import true
from exprcore.normalising import declare_properties
from exprcore.normalising.normal_form import normalise
from exprcore_matrices import MatAdd, MatMul, Matrix
from exprcore_numbers import Add, Mul, NumberKind, declare_function

A = Matrix("A")
x = NumberKind("x")

NUMBER_EXPECTED = r"^{} expects NumberKind, got MatrixKind\(NumberKind\): A$"
MATRIX_EXPECTED = r"^{} expects MatrixKind\(NumberKind\), got {}$"


def test_mul_of_numbers_refuses_a_matrix_among_its_factors():
    with pytest.raises(TypeError, match=NUMBER_EXPECTED.format("Mul")):
        Mul(2, A, x)


def test_add_of_numbers_refuses_a_matrix_among_its_terms():
    with pytest.raises(TypeError, match=NUMBER_EXPECTED.format("Add")):
        Add(A, 1)


def test_matmul_refuses_a_number_symbol():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatMul", "NumberKind: x")):
        MatMul(A, x)


def test_matmul_refuses_an_int():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatMul", "int: 2")):
        MatMul(2, A)


def test_matadd_refuses_a_number_symbol():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatAdd", "NumberKind: x")):
        MatAdd(A, x)


def test_matadd_refuses_an_int():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatAdd", "int: 1")):
        MatAdd(A, 1)


def test_a_number_symbol_times_a_matrix_raises():
    with pytest.raises(TypeError, match=NUMBER_EXPECTED.format("Mul")):
        x * A


def test_a_matrix_times_a_number_symbol_raises():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatMul", "NumberKind: x")):
        A * x


def test_a_matrix_times_an_int_raises():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatMul", "int: 2")):
        A * 2


def test_an_int_times_a_matrix_raises():
    with pytest.raises(TypeError):
        2 * A


@pytest.mark.xfail(strict=True, reason="the error is Python's: unsupported operand type(s) for *: 'int' and 'exprcore.Expr'")
def test_an_int_times_a_matrix_says_that_matmul_expects_a_matrix():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatMul", "int: 2")):
        2 * A


def test_a_number_symbol_plus_a_matrix_raises():
    with pytest.raises(TypeError, match=NUMBER_EXPECTED.format("Add")):
        x + A


def test_a_matrix_plus_a_number_symbol_raises():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatAdd", "NumberKind: x")):
        A + x


def test_a_matrix_plus_an_int_raises():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatAdd", "int: 1")):
        A + 1


def test_an_int_plus_a_matrix_raises():
    with pytest.raises(TypeError):
        1 + A


@pytest.mark.xfail(strict=True, reason="the error is Python's: unsupported operand type(s) for +: 'int' and 'exprcore.Expr'")
def test_an_int_plus_a_matrix_says_that_matadd_expects_a_matrix():
    with pytest.raises(TypeError, match=MATRIX_EXPECTED.format("MatAdd", "int: 1")):
        1 + A


def scale(name):
    return declare_function(name, NumberKind, Matrix, returns=Matrix, domain=true)


def test_a_function_of_a_number_and_a_matrix_cannot_be_declared_commutative():
    with pytest.raises(ValueError, match="unordered needs a function whose arguments all have one kind"):
        declare_properties(scale("CommutativeScale"), is_commutative=True)


def test_a_function_of_a_number_and_a_matrix_cannot_be_declared_associative():
    with pytest.raises(ValueError, match="flat needs a function taking any number of arguments of the kind it returns"):
        declare_properties(scale("AssociativeScale"), is_associative=True)


def test_a_function_of_a_number_then_a_matrix_takes_them_in_that_order():
    assert repr(scale("Scale")(x, A)) == "Scale(x, A)"


def test_a_function_of_a_number_then_a_matrix_refuses_them_the_other_way_round():
    with pytest.raises(TypeError, match=NUMBER_EXPECTED.format("ScaleOnTheLeft")):
        scale("ScaleOnTheLeft")(A, x)


def test_normalise_leaves_a_number_then_a_matrix_in_the_order_written():
    Scale = scale("ScaleLeftAsWritten")
    assert normalise(Scale(x, A)) == Scale(x, A)
