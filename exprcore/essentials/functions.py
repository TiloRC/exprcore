"""A lambda of one variable has a function kind.

    >>> from exprcore.core import symbols
    >>> from exprcore.essentials.functions import Lambda, is_lambda
    >>> from exprcore_numbers import NumberKind
    >>> x, y = symbols("x y", NumberKind)
    >>> square = Lambda(x, x * x)
    >>> square, square.kind
    (Lambda(x, Mul(x, x)), FunctionKind((NumberKind,), NumberKind))

Several variables are given as a tuple.

    >>> Lambda((x, y), x < y)
    Lambda(x, y, Lt(x, y))

The arguments of a lambda are its variables and then its body.

    >>> square.args[:-1], square.args[-1], is_lambda(square)
    ((x,), Mul(x, x), True)

Calling a function macro builds its body with the arguments in place of its parameters.

    >>> from exprcore.essentials.functions import declare_function_macro
    >>> from exprcore.essentials.syntax import accept_plain_values, set_operator
    >>> from exprcore_numbers import Add, Mul, Rational
    >>> accept_plain_values(NumberKind)
    >>> a, b = symbols("a b", NumberKind)
    >>> Mean = declare_function_macro("Mean", a, b, body=Mul(Add(a, b), Rational(1, 2)))
    >>> Mean, Mean(x, 3), Mean(x, 3).head is Mul
    (Mean, Mul(Add(x, 3), Rational(1, 2)), True)
    >>> Mean(x, x < 3)
    Traceback (most recent call last):
        ...
    TypeError: Mean expects NumberKind, got BoolKind: Lt(x, 3)

set_operator reads the kinds of the two operands from a function macro as it does from a function.

    >>> from exprcore.core import declare_function, declare_kind, symbol
    >>> Vector = declare_kind("Vector")
    >>> v, c = symbol("v", Vector), symbol("c", NumberKind)
    >>> Scale = declare_function("Scale", NumberKind, Vector, returns=Vector)
    >>> set_operator(declare_function_macro("ScaleOnTheRight", v, c, body=Scale(c, v)), "*")
    >>> v * x, x * x
    (Scale(x, v), Mul(x, x))
"""

from exprcore.core import Expr, FunctionKind, Symbol, declare_function
from exprcore.core import _declare_function_macro as declare_function_macro
from exprcore.core import _FunctionMacro as FunctionMacro

__all__ = ["FunctionMacro", "Lambda", "declare_function_macro", "is_lambda"]

for _native in (FunctionMacro, declare_function_macro):
    _native.__module__ = __name__

_lambda_functions = {}
_lambda_heads = set()


def _lambda_function(variable_kinds, body_kind):
    key = (*variable_kinds, body_kind)
    function = _lambda_functions.get(key)
    if function is None:
        declared = declare_function(
            "Lambda",
            *(Symbol(kind) for kind in variable_kinds),
            body_kind,
            returns=FunctionKind(variable_kinds, body_kind),
        )
        _lambda_heads.add(declared)
        function = _lambda_functions.setdefault(key, declared)
        if function is not declared:
            _lambda_heads.discard(declared)
    return function


def Lambda(variables, body):
    if not isinstance(variables, tuple):
        variables = (variables,)
    if not variables:
        raise TypeError("Lambda takes at least one variable, got ()")
    for variable in variables:
        if not isinstance(variable, Expr):
            raise TypeError(f"Lambda variables must be symbols, got {variable!r}")
    if not isinstance(body, Expr):
        raise TypeError(f"the body of a Lambda must be an expression, got {body!r}")

    names = set()
    for variable in variables:
        if variable.is_symbol:
            if variable.name in names:
                raise ValueError(
                    f"Lambda variables must have different names, got {variable.name} more than once"
                )
            names.add(variable.name)

    variable_kinds = tuple(variable.kind for variable in variables)
    return _lambda_function(variable_kinds, body.kind)(*variables, body)


def is_lambda(e):
    if not isinstance(e, Expr) or e.is_atom:
        return False
    head = e.head
    return head.is_declared_constant and head in _lambda_heads
