"""For a Matrix, + builds MatAdd and * builds MatMul.

    >>> from exprcore_numbers import NumberKind
    >>> from exprcore_matrices import Determinant, Matrix, Transpose
    >>> A, B = Matrix("A"), Matrix("B")
    >>> x = NumberKind("x")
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

from exprcore._core import declare_kind_family, set_operator
from exprcore.domains import declare_function, names_awaiting_a_domain
from exprcore.kinds import Many
from exprcore_numbers.kinds import NumberKind

__all__ = [
    "MatrixKind", "Matrix",
    "MatAdd", "MatMul", "Transpose", "Inverse", "Determinant", "Trace",
]

MatrixKind = declare_kind_family("MatrixKind", params=1)

Matrix = MatrixKind(NumberKind)

names_awaiting_a_domain.update({"MatAdd", "MatMul", "Transpose", "Inverse", "Determinant", "Trace"})
MatAdd = declare_function("MatAdd", Many(Matrix), returns=Matrix, domain=None)
MatMul = declare_function("MatMul", Many(Matrix), returns=Matrix, domain=None)
Transpose = declare_function("Transpose", Matrix, returns=Matrix, domain=None)
Inverse = declare_function("Inverse", Matrix, returns=Matrix, domain=None)
Determinant = declare_function("Determinant", Matrix, returns=NumberKind, domain=None)
Trace = declare_function("Trace", Matrix, returns=NumberKind, domain=None)

set_operator(Matrix, "+", MatAdd)
set_operator(Matrix, "*", MatMul)
