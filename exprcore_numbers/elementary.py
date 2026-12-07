from exprcore.assumptions import declare_function, true

from ._numbers import absolute_value_of_literal, keep_literal, sign_of_literal
from .kinds import NumberKind
from .relational import Ne

__all__ = ["Abs", "conjugate", "cos", "exp", "log", "sign", "sin", "tan"]

x = NumberKind("x")

sin = declare_function("sin", x, returns=NumberKind, domain=true)
cos = declare_function("cos", x, returns=NumberKind, domain=true)
tan = declare_function("tan", x, returns=NumberKind, domain=Ne(cos(x), 0))
exp = declare_function("exp", x, returns=NumberKind, domain=true)
log = declare_function("log", x, returns=NumberKind, domain=Ne(x, 0))
Abs = declare_function("Abs", x, returns=NumberKind, domain=true, evaluate=absolute_value_of_literal)
sign = declare_function("sign", x, returns=NumberKind, domain=true, evaluate=sign_of_literal)
conjugate = declare_function("conjugate", x, returns=NumberKind, domain=true, evaluate=keep_literal)
