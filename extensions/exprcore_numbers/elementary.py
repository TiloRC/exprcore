from exprcore.definedness import register_domain
from exprcore.essentials.booleans import true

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

register_domain(sin, true)
register_domain(cos, true)
register_domain(tan, Ne(cos(x), zero))
register_domain(exp, true)
register_domain(log, Ne(x, zero))
