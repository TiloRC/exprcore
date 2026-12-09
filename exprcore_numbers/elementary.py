from exprcore.assumptions import declare_function, true

from .kinds import NumberKind
from .relational import Ne
from exprcore.core import literal_constant, symbol

__all__ = ["cos", "exp", "log", "sin", "tan"]

x, zero = symbol("x", NumberKind), literal_constant(0, NumberKind)

sin = declare_function("sin", x, returns=NumberKind, domain=true)
cos = declare_function("cos", x, returns=NumberKind, domain=true)
tan = declare_function("tan", x, returns=NumberKind, domain=Ne(cos(x), zero))
exp = declare_function("exp", x, returns=NumberKind, domain=true)
log = declare_function("log", x, returns=NumberKind, domain=Ne(x, zero))
