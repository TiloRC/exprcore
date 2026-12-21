from exprcore.assumptions import declare_domain, true

from .kinds import NumberKind
from .relational import Ne
from exprcore.core import declare_function, literal_constant, symbol

__all__ = ["cos", "exp", "log", "sin", "tan"]

x, zero = symbol("x", NumberKind), literal_constant(0, NumberKind)

sin = declare_function("sin", x, returns=NumberKind)
cos = declare_function("cos", x, returns=NumberKind)
tan = declare_function("tan", x, returns=NumberKind)
exp = declare_function("exp", x, returns=NumberKind)
log = declare_function("log", x, returns=NumberKind)

declare_domain(sin, true)
declare_domain(cos, true)
declare_domain(tan, Ne(cos(x), zero))
declare_domain(exp, true)
declare_domain(log, Ne(x, zero))
