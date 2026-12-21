import operator

from exprcore.assumptions import BoolKind, declare_domain, declare_literal_evaluator, true
from exprcore.core import declare_function, set_operator, symbol, symbols
from exprcore_logic import And

from ._numbers import compare_literals_with, keep_literal
from .kinds import NumberKind

__all__ = ["Eq", "Ge", "Gt", "Le", "Lt", "Ne", "re"]

x = symbol("x", NumberKind)
lhs, rhs = symbols("lhs rhs", NumberKind)

re = declare_function("re", x, returns=NumberKind)
Eq = declare_function("Eq", lhs, rhs, returns=BoolKind)
Ne = declare_function("Ne", lhs, rhs, returns=BoolKind)
Lt = declare_function("Lt", lhs, rhs, returns=BoolKind)
Gt = declare_function("Gt", lhs, rhs, returns=BoolKind)
Le = declare_function("Le", lhs, rhs, returns=BoolKind)
Ge = declare_function("Ge", lhs, rhs, returns=BoolKind)

declare_domain(re, true)
declare_domain(Eq, true)
declare_domain(Ne, true)
both_real = And(Eq(re(lhs), lhs), Eq(re(rhs), rhs))
declare_domain(Lt, both_real)
declare_domain(Gt, both_real)
declare_domain(Le, both_real)
declare_domain(Ge, both_real)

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
