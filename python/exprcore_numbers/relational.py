from exprcore._core import set_operator
from exprcore.domains import declare_function
from exprcore.kinds import BoolKind
from exprcore.logic import And, true

from ._numbers import (
    are_different, are_equal, is_at_least, is_at_most, is_greater, is_less, real_part_of_a_number,
)
from .kinds import NumberKind

__all__ = ["Eq", "Ge", "Gt", "Le", "Lt", "Ne", "re"]

x = NumberKind("x")
lhs, rhs = NumberKind("lhs"), NumberKind("rhs")


re = declare_function(
    "re", x, returns=NumberKind, domain=true, evaluate_ground=real_part_of_a_number,
)
Eq = declare_function(
    "Eq", lhs, rhs, returns=BoolKind, domain=true, evaluate_ground=are_equal,
)
Ne = declare_function(
    "Ne", lhs, rhs, returns=BoolKind, domain=true, evaluate_ground=are_different,
)
both_real = And(Eq(re(lhs), lhs), Eq(re(rhs), rhs))
Lt = declare_function(
    "Lt", lhs, rhs, returns=BoolKind, domain=both_real, evaluate_ground=is_less,
)
Gt = declare_function(
    "Gt", lhs, rhs, returns=BoolKind, domain=both_real, evaluate_ground=is_greater,
)
Le = declare_function(
    "Le", lhs, rhs, returns=BoolKind, domain=both_real, evaluate_ground=is_at_most,
)
Ge = declare_function(
    "Ge", lhs, rhs, returns=BoolKind, domain=both_real, evaluate_ground=is_at_least,
)

set_operator(NumberKind, "<", Lt)
set_operator(NumberKind, ">", Gt)
set_operator(NumberKind, "<=", Le)
set_operator(NumberKind, ">=", Ge)
