"""For a Matrix, + builds MatAdd and * builds MatMul.

    >>> from exprcore_numbers import NumberKind, symbol, symbols
    >>> from exprcore_matrices import Determinant, Matrix, Transpose
    >>> A, B = symbols("A B", Matrix)
    >>> x = symbol("x", NumberKind)
    >>> Transpose(A + B) * A
    MatMul(Transpose(MatAdd(A, B)), A)

Determinant returns a number.

    >>> Determinant(A * B) + x
    Add(Determinant(MatMul(A, B)), x)

A number is not accepted where a matrix is expected.

    >>> Determinant(x)
    Traceback (most recent call last):
        ...
    TypeError: Determinant expects MatrixKind(NumberKind), got NumberKind: x
"""

from exprcore.core import Many, declare_function, declare_kind_family
from exprcore.essentials.syntax import set_operator
from exprcore_numbers.kinds import NumberKind

__all__ = [
    "MatrixKind", "Matrix",
    "MatAdd", "MatMul", "Transpose", "Inverse", "Determinant", "Trace",
]

MatrixKind = declare_kind_family("MatrixKind", params=1)

Matrix = MatrixKind(NumberKind)

MatAdd = declare_function("MatAdd", Many(Matrix), returns=Matrix)
MatMul = declare_function("MatMul", Many(Matrix), returns=Matrix)
Transpose = declare_function("Transpose", Matrix, returns=Matrix)
Inverse = declare_function("Inverse", Matrix, returns=Matrix)
Determinant = declare_function("Determinant", Matrix, returns=NumberKind)
Trace = declare_function("Trace", Matrix, returns=NumberKind)

set_operator(MatAdd, "+")
set_operator(MatMul, "*")
