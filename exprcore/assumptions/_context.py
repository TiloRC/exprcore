import operator

from exprcore.core import Expr, Literal, _register_argument_type
from exprcore.essentials.booleans import BoolKind

__all__ = ["CExpr", "Context", "extend", "map"]


_NODES_PRINTED_IN_AN_ERROR = 1000


def _has_too_many_nodes(e):
    count, pending = 1, [e]
    while pending and count <= _NODES_PRINTED_IN_AN_ERROR:
        e = pending.pop()
        if not e.is_atom:
            count += 1 + len(e.args)
            pending += [e.head, *e.args]
    return count > _NODES_PRINTED_IN_AN_ERROR


def _printed(value):
    if isinstance(value, Context):
        return f"Context({', '.join([_printed(assumption) for assumption in value.assumptions])})"
    if isinstance(value, CExpr):
        return f"CExpr({_printed(value.expr)}, {_printed(value.context)})"
    if not isinstance(value, Expr) or not _has_too_many_nodes(value):
        return repr(value)
    while not value.is_atom:
        value = value.head
    return f"{value!r}(...)"


def _described(value):
    return f"{value.kind if isinstance(value, Expr) else type(value).__name__}: {_printed(value)}"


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


def _way_to_wrap(value):
    if isinstance(value, Expr):
        return "wrap an expression with ctx(expr)"
    return "wrap an expression with ctx(expr) and a plain value with ctx(literal_constant(value, kind))"


class _Unchangeable:
    __slots__ = ()

    def __setattr__(self, name, value):
        raise AttributeError(f"a {type(self).__name__} cannot be changed")

    def __delattr__(self, name):
        raise AttributeError(f"a {type(self).__name__} cannot be changed")

    def __reduce_ex__(self, protocol):
        raise TypeError(f"a {type(self).__name__} cannot be copied or pickled, because an expression cannot")


class Context(_Unchangeable):
    """An immutable set of assumptions, each an expression of BoolKind.

    >>> from exprcore.core import declare_function, declare_kind, symbols
    >>> from exprcore.essentials.syntax import set_operator
    >>> Item = declare_kind("Item")
    >>> x, y, z = symbols("x y z", Item)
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

    Give each comparison by itself, because Python keeps only the last comparison of x < y < z.

    >>> set_operator(declare_function("Less", Item, Item, returns=BoolKind), "<")
    >>> Context(x < y, y < z), Context(x < y < z)
    (Context(Less(x, y), Less(y, z)), Context(Less(y, z)))
    """

    __slots__ = ("_set", "assumptions")

    def __init_subclass__(cls):
        raise TypeError("Context cannot be subclassed")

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

    >>> from exprcore.core import declare_function, declare_kind, symbol, symbols
    >>> from exprcore.essentials.syntax import set_operator
    >>> Item = declare_kind("Item")
    >>> x = symbol("x", Item)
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

    Functions, macros and operators keep the context of the first CExpr, and refuse a bare expression or a different context beside it.

    >>> Pair = declare_function("Pair", Item, Item, returns=Item)
    >>> set_operator(Pair, "+")
    >>> Pair(e, ctx(x)), e + e, (e + e).context is ctx, ctx(Pair)(e, e) == e + e
    (CExpr(Pair(x, x), Context(p)), CExpr(Pair(x, x), Context(p)), True, True)
    >>> x + e
    Traceback (most recent call last):
        ...
    TypeError: + expects a CExpr on both sides, got Item: x; wrap an expression with ctx(expr)
    >>> other = Context(q)(x)
    >>> e + other
    Traceback (most recent call last):
        ...
    TypeError: + expects operands with equal contexts, got Context(p) and Context(q); wrap each .expr again with one context, as in (ctx1 & ctx2)(a.expr)
    >>> both = e.context & other.context
    >>> both(e.expr) + both(other.expr)
    CExpr(Pair(x, x), Context(p, q))
    """

    __slots__ = ("context", "expr")

    def __init_subclass__(cls):
        raise TypeError("CExpr cannot be subclassed")

    def __new__(cls, expr, context):
        _check_expression("CExpr expects", expr)
        if type(context) is not Context:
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

    def __bool__(self):
        raise TypeError(
            "a CExpr has no truth value; write a < b < c as the two comparisons a < b, b < c, "
            "and join conditions with a function such as And, not with and, or, not"
        )

    def __repr__(self):
        return f"CExpr({self.expr!r}, {self.context!r})"

    def __call__(self, *arguments):
        operands = (self, *arguments)
        context = _shared_context(
            operands, lambda: _printed(self), "a CExpr for every argument", "a function and arguments"
        )
        return CExpr(self.expr(*[argument.expr for argument in arguments]), context)

    def __add__(self, other):
        return _operated("+", operator.add, self, other)

    def __radd__(self, other):
        return _operated("+", operator.add, other, self)

    def __sub__(self, other):
        return _operated("-", operator.sub, self, other)

    def __rsub__(self, other):
        return _operated("-", operator.sub, other, self)

    def __mul__(self, other):
        return _operated("*", operator.mul, self, other)

    def __rmul__(self, other):
        return _operated("*", operator.mul, other, self)

    def __truediv__(self, other):
        return _operated("/", operator.truediv, self, other)

    def __rtruediv__(self, other):
        return _operated("/", operator.truediv, other, self)

    def __pow__(self, other, *modulus):
        return _operated("**", pow, self, other, *modulus)

    def __rpow__(self, other, *modulus):
        return _operated("**", pow, other, self, *modulus)

    def __neg__(self):
        return CExpr(-self.expr, self.context)

    def __lt__(self, other):
        return _operated("<", operator.lt, self, other)

    def __le__(self, other):
        return _operated("<=", operator.le, self, other)

    def __gt__(self, other):
        return _operated(">", operator.gt, self, other)

    def __ge__(self, other):
        return _operated(">=", operator.ge, self, other)


def _shared_context(operands, caller, expected, role="operands"):
    for operand in operands:
        if type(operand) is not CExpr:
            raise TypeError(f"{caller()} expects {expected}, got {_described(operand)}; {_way_to_wrap(operand)}")
    context = operands[0].context
    for operand in operands:
        if operand.context != context:
            raise TypeError(
                f"{caller()} expects {role} with equal contexts, got {_printed(context)} and {_printed(operand.context)}; "
                f"wrap each .expr again with one context, as in (ctx1 & ctx2)(a.expr)"
            )
    return context


def _operated(sign, apply, left, right, *modulus):
    context = _shared_context((left, right), lambda: sign, "a CExpr on both sides")
    return CExpr(apply(left.expr, right.expr, *modulus), context)


def _called(f, arguments):
    context = _shared_context(arguments, lambda: _printed(f), "a CExpr for every argument or for none", "arguments")
    return CExpr(f(*[argument.expr for argument in arguments]), context)


_register_argument_type(CExpr, _called)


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
    context = _shared_context(operands, lambda: "map", "CExpr operands")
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
        raise TypeError(f"extend expects a CExpr, got {_described(e)}; {_way_to_wrap(e)}")
    result = g(e)
    _check_expression("the function given to extend must return", result)
    return CExpr(result, e.context)
