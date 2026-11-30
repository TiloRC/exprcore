import operator

from exprcore._core import set_operator
from exprcore.domains import declare_function
from exprcore.kinds import BoolKind
from exprcore.logic import And, true

from ._numbers import compare_literals_with, keep_literal
from .kinds import NumberKind

__all__ = ["Eq", "Ge", "Gt", "Le", "Lt", "Ne", "re"]

x = NumberKind("x")
lhs, rhs = NumberKind("lhs"), NumberKind("rhs")

re = declare_function("re", x, returns=NumberKind, domain=true, evaluate=keep_literal)
Eq = declare_function(
    "Eq", lhs, rhs, returns=BoolKind, domain=true, evaluate=compare_literals_with(operator.eq),
)
Ne = declare_function(
    "Ne", lhs, rhs, returns=BoolKind, domain=true, evaluate=compare_literals_with(operator.ne),
)
both_real = And(Eq(re(lhs), lhs), Eq(re(rhs), rhs))
Lt = declare_function(
    "Lt", lhs, rhs, returns=BoolKind, domain=both_real, evaluate=compare_literals_with(operator.lt),
)
Gt = declare_function(
    "Gt", lhs, rhs, returns=BoolKind, domain=both_real, evaluate=compare_literals_with(operator.gt),
)
Le = declare_function(
    "Le", lhs, rhs, returns=BoolKind, domain=both_real, evaluate=compare_literals_with(operator.le),
)
Ge = declare_function(
    "Ge", lhs, rhs, returns=BoolKind, domain=both_real, evaluate=compare_literals_with(operator.ge),
)

set_operator(NumberKind, "<", Lt)
set_operator(NumberKind, ">", Gt)
set_operator(NumberKind, "<=", Le)
set_operator(NumberKind, ">=", Ge)
