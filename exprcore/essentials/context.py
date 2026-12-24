from exprcore.core import Expr, Literal

from .booleans import BoolKind

__all__ = ["CExpr", "Context", "extend", "map"]


def _described(value):
    return f"{value.kind if isinstance(value, Expr) else type(value).__name__}: {value!r}"


def _hint(arguments):
    return f"; literal_constant({arguments}) is the expression that holds it"


def _check_expression(expected, value):
    if not isinstance(value, Expr):
        hint = _hint(repr(value)) if isinstance(value, Literal) else ""
        raise TypeError(f"{expected} an expression, got {_described(value)}{hint}")


def _check_assumption(value):
    if not isinstance(value, Expr) or value.kind is not BoolKind:
        hint = ""
        if type(value) is bool:
            hint = _hint(f"{value!r}, BoolKind")
        elif isinstance(value, Literal) and value.kind is BoolKind:
            hint = _hint(repr(value))
        raise TypeError(f"Context expects BoolKind expressions, got {_described(value)}{hint}")
    hash(value)


class _Unchangeable:
    __slots__ = ()

    def __setattr__(self, name, value):
        raise AttributeError(f"a {type(self).__name__} cannot be changed")

    def __delattr__(self, name):
        raise AttributeError(f"a {type(self).__name__} cannot be changed")


class Context(_Unchangeable):
    __slots__ = ("_set", "assumptions")

    def __new__(cls, *assumptions):
        for assumption in assumptions:
            _check_assumption(assumption)
        context = super().__new__(cls)
        object.__setattr__(context, "assumptions", tuple(dict.fromkeys(assumptions)))
        object.__setattr__(context, "_set", frozenset(assumptions))
        return context

    def __call__(self, expr):
        return CExpr(expr, self)

    def __and__(self, other):
        if not isinstance(other, Context):
            return NotImplemented
        return Context(*self.assumptions, *other.assumptions)

    def __eq__(self, other):
        if not isinstance(other, Context):
            return NotImplemented
        return self is other or self._set == other._set

    def __hash__(self):
        return hash(self._set)

    def __repr__(self):
        return f"Context({', '.join(repr(assumption) for assumption in self.assumptions)})"


class CExpr(_Unchangeable):
    __slots__ = ("context", "expr")

    def __new__(cls, expr, context):
        _check_expression("CExpr expects", expr)
        if not isinstance(context, Context):
            raise TypeError(f"CExpr expects a Context, got {_described(context)}")
        e = super().__new__(cls)
        object.__setattr__(e, "expr", expr)
        object.__setattr__(e, "context", context)
        return e

    @property
    def kind(self):
        return self.expr.kind

    def __eq__(self, other):
        if not isinstance(other, CExpr):
            return NotImplemented
        return self.expr == other.expr and self.context == other.context

    def __hash__(self):
        return hash((self.expr, self.context))

    def __repr__(self):
        return f"CExpr({self.expr!r}, {self.context!r})"


def map(f, *operands):
    if not operands:
        raise TypeError("map expects at least one CExpr after the function; ctx(expr) makes one")
    for operand in operands:
        if not isinstance(operand, CExpr):
            raise TypeError(f"map expects CExpr operands, got {_described(operand)}; wrap an expression with ctx(expr)")
    context = operands[0].context
    for operand in operands:
        if operand.context != context:
            raise TypeError(
                f"map expects operands with equal contexts, got {context!r} and {operand.context!r}; "
                f"wrap each .expr again with one context, as in (ctx1 & ctx2)(a.expr)"
            )
    result = f(*(operand.expr for operand in operands))
    _check_expression("the function given to map must return", result)
    return CExpr(result, context)


def extend(g, e):
    if not isinstance(e, CExpr):
        raise TypeError(f"extend expects a CExpr, got {_described(e)}; wrap an expression with ctx(expr)")
    result = g(e)
    _check_expression("the function given to extend must return", result)
    return CExpr(result, e.context)
