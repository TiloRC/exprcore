import operator

from exprcore.core import declare_function, symbol, symbols
from exprcore.definedness import register_domain
from exprcore.essentials.booleans import BoolKind, true
from exprcore.essentials.syntax import set_operator
from exprcore.evaluating import register_literal_evaluator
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

register_domain(re, true)
register_domain(Eq, true)
register_domain(Ne, true)
both_real = And(Eq(re(lhs), lhs), Eq(re(rhs), rhs))
register_domain(Lt, both_real)
register_domain(Gt, both_real)
register_domain(Le, both_real)
register_domain(Ge, both_real)

register_literal_evaluator(re, keep_literal)
register_literal_evaluator(Eq, compare_literals_with(operator.eq))
register_literal_evaluator(Ne, compare_literals_with(operator.ne))
register_literal_evaluator(Lt, compare_literals_with(operator.lt))
register_literal_evaluator(Gt, compare_literals_with(operator.gt))
register_literal_evaluator(Le, compare_literals_with(operator.le))
register_literal_evaluator(Ge, compare_literals_with(operator.ge))

set_operator(Lt, "<")
set_operator(Gt, ">")
set_operator(Le, "<=")
set_operator(Ge, ">=")
