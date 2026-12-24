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
    """An immutable set of assumptions, each an expression of BoolKind.

    >>> from exprcore.core import declare_kind, symbol, symbols
    >>> x = symbol("x", declare_kind("Item"))
    >>> p, q = symbols("p q", BoolKind)
    >>> ctx = Context(p)
    >>> ctx(x), ctx & Context(q, p), Context().assumptions, Context(q, p, q).assumptions
    (CExpr(x, Context(p)), Context(p, q), (), (q, p))

    Contexts with the same assumptions are equal in any order, and nothing is deduced from the assumptions.

    >>> Context(p, q) == Context(q, p), Context(p, q) == Context(p)
    (True, False)
    >>> Context(True)
    Traceback (most recent call last):
        ...
    TypeError: Context expects BoolKind expressions, got bool: True; literal_constant(True, BoolKind) is the expression that holds it
    """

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
    """A constrained expression: an expression paired with a context.

    >>> from exprcore.core import declare_kind, symbol, symbols
    >>> x = symbol("x", declare_kind("Item"))
    >>> p, q = symbols("p q", BoolKind)
    >>> ctx = Context(p)
    >>> e = CExpr(x, ctx)
    >>> e.expr, e.context, e.kind, e == ctx(x)
    (x, Context(p), Item, True)

    It equals neither the bare expression nor the same expression in another context.

    >>> e == x, e == CExpr(x, Context(p, q))
    (False, False)
    >>> CExpr(e, ctx)
    Traceback (most recent call last):
        ...
    TypeError: CExpr expects an expression, got CExpr: CExpr(x, Context(p))
    """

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
        return self.context == other.context and self.expr == other.expr

    def __hash__(self):
        return hash((self.expr, self.context))

    def __repr__(self):
        return f"CExpr({self.expr!r}, {self.context!r})"


def map(f, *operands):
    """Apply a function of plain expressions to constrained expressions.

    Parameters
    ==========

    f : callable
        Called as f(a.expr, b.expr) for operands a and b. Must return an
        expression. Anything else, including a CExpr, raises TypeError.
    operands : CExpr
        One or more, all with equal contexts. Anything else raises TypeError.

    Returns
    =======

    CExpr
        What f returned, paired with the first operand's context.

    >>> from exprcore.core import declare_function, declare_kind, symbols
    >>> Item = declare_kind("Item")
    >>> Pair = declare_function("Pair", Item, Item, returns=Item)
    >>> x, y = symbols("x y", Item)
    >>> p, q = symbols("p q", BoolKind)
    >>> ctx = Context(p)
    >>> map(Pair, ctx(x), ctx(y))
    CExpr(Pair(x, y), Context(p))
    >>> map(Pair, ctx(x), Context(q)(y))
    Traceback (most recent call last):
        ...
    TypeError: map expects operands with equal contexts, got Context(p) and Context(q); wrap each .expr again with one context, as in (ctx1 & ctx2)(a.expr)
    """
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
    """Apply a function that reads the assumptions to a constrained expression.

    Parameters
    ==========

    g : callable
        Called as g(e) with the CExpr itself. Must return an expression.
        Anything else, including a CExpr, raises TypeError.
    e : CExpr
        Passed to g unchanged.

    Returns
    =======

    CExpr
        What g returned, paired with e.context.

    >>> from exprcore.core import declare_function, declare_kind, symbol
    >>> Item = declare_kind("Item")
    >>> x, p = symbol("x", Item), symbol("p", BoolKind)
    >>> Open = declare_function("Open", Item, returns=Item)
    >>> def open_if_p(e):
    ...     return Open(e.expr) if p in e.context.assumptions else e.expr
    >>> extend(open_if_p, Context(p)(x)), extend(open_if_p, Context()(x))
    (CExpr(Open(x), Context(p)), CExpr(x, Context()))
    """
    if not isinstance(e, CExpr):
        raise TypeError(f"extend expects a CExpr, got {_described(e)}; wrap an expression with ctx(expr)")
    result = g(e)
    _check_expression("the function given to extend must return", result)
    return CExpr(result, e.context)
