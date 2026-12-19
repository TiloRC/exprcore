import operator

from exprcore.assumptions import BoolKind, declare_function, declare_literal_evaluator, true
from exprcore.core import set_operator, symbol, symbols
from exprcore_logic import And

from ._numbers import compare_literals_with, keep_literal
from .kinds import NumberKind

__all__ = ["Eq", "Ge", "Gt", "Le", "Lt", "Ne", "re"]

x = symbol("x", NumberKind)
lhs, rhs = symbols("lhs rhs", NumberKind)

re = declare_function("re", x, returns=NumberKind, domain=true)
Eq = declare_function("Eq", lhs, rhs, returns=BoolKind, domain=true)
Ne = declare_function("Ne", lhs, rhs, returns=BoolKind, domain=true)
both_real = And(Eq(re(lhs), lhs), Eq(re(rhs), rhs))
Lt = declare_function("Lt", lhs, rhs, returns=BoolKind, domain=both_real)
Gt = declare_function("Gt", lhs, rhs, returns=BoolKind, domain=both_real)
Le = declare_function("Le", lhs, rhs, returns=BoolKind, domain=both_real)
Ge = declare_function("Ge", lhs, rhs, returns=BoolKind, domain=both_real)

declare_literal_evaluator(re, keep_literal)
declare_literal_evaluator(Eq, compare_literals_with(operator.eq))
declare_literal_evaluator(Ne, compare_literals_with(operator.ne))
declare_literal_evaluator(Lt, compare_literals_with(operator.lt))
declare_literal_evaluator(Gt, compare_literals_with(operator.gt))
declare_literal_evaluator(Le, compare_literals_with(operator.le))
declare_literal_evaluator(Ge, compare_literals_with(operator.ge))

set_operator(Lt, "<")
set_operator(Gt, ">")
set_operator(Le, "<=")
set_operator(Ge, ">=")
