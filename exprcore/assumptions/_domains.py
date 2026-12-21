"""Each function has a declared domain.

    >>> from exprcore.assumptions import domain, domain_of, true
    >>> from exprcore_numbers import Ne, NumberKind, Pow, accept_plain_values, declare_function, log, sin, symbol
    >>> accept_plain_values(NumberKind)
    >>> domain(log), domain(sin), domain(Pow)
    (Ne(x, 0), true, Or(Ne(base, 0), Gt(re(exp), 0)))

domain_of puts the arguments of an application in place of the parameters.

    >>> y = symbol("y", NumberKind)
    >>> domain_of(log(y + 1)), domain_of(Pow(y, -1))
    (Ne(Add(y, 1), 0), Or(Ne(y, 0), Gt(re(-1), 0)))

A domain must be a BoolKind expression whose symbols are all parameters.

    >>> t = symbol("t", NumberKind)
    >>> sinc = declare_function("sinc", t, returns=NumberKind, domain=true)
    >>> declare_function("f", t, returns=NumberKind, domain=log(y))
    Traceback (most recent call last):
        ...
    TypeError: the domain of f must be a BoolKind expression, got log(y)
    >>> declare_function("f", t, returns=NumberKind, domain=Ne(y, 0))
    Traceback (most recent call last):
        ...
    ValueError: the domain of f mentions y, which is not one of its parameters

evaluate_literals takes literals and gives a literal or None.

    >>> from fractions import Fraction
    >>> from exprcore_numbers import Add, Lt
    >>> half = NumberKind(Fraction(1, 2))
    >>> evaluate_literals(Add, [half, half]), evaluate_literals(Lt, [half, NumberKind(0)])
    (NumberKind(1), BoolKind(False))
"""

from exprcore import core
from exprcore.core import Expr, Literal, Many, symbol

from ._booleans import BoolKind

__all__ = [
    "declare_function", "declare_literal_evaluator", "domain", "domain_of", "evaluate_literals",
    "literal_evaluator", "names_awaiting_a_domain",
]

_domains = {}
_literal_evaluators = {}

names_awaiting_a_domain = set()


def declare_function(name, *parameters, returns, domain):
    symbols = [p for p in parameters if isinstance(p, Expr) and p.is_symbol]
    if symbols and len(symbols) != len(parameters):
        raise TypeError(
            f"either every parameter of {name} is a symbol or none is, got {parameters!r}"
        )
    names = [symbol.name for symbol in symbols]
    for n in names:
        if names.count(n) > 1:
            raise ValueError(f"{name} has two parameters named {n}")

    if domain is None and name in names_awaiting_a_domain:
        pass
    elif not (isinstance(domain, Expr) and domain.kind is BoolKind):
        raise TypeError(f"the domain of {name} must be a BoolKind expression, got {domain!r}")
    else:
        for e in _subexpressions(domain):
            if e.is_symbol and e not in symbols:
                raise ValueError(
                    f"the domain of {name} mentions {e!r}, which is not one of its parameters"
                )

    if symbols:
        parameters = [symbol.kind for symbol in symbols]
    function = core.declare_function(
        name, *parameters, returns=returns, names=tuple(names)
    )
    if domain is not None:
        _domains[function] = domain
    return function


def _subexpressions(e):
    yield e
    if not e.is_atom:
        yield from _subexpressions(e.head)
        for arg in e.args:
            yield from _subexpressions(arg)


def _is_declared_function(e):
    return isinstance(e, Expr) and e.is_declared_constant and e.kind.inputs is not None


def domain(function):
    if not _is_declared_function(function):
        raise TypeError(f"domain expects a declared function, got {function!r}")
    return _domains.get(function)


def domain_of(e):
    if not (isinstance(e, Expr) and _is_declared_function(e.head)):
        raise TypeError(f"domain_of expects an application of a declared function, got {e!r}")
    condition = domain(e.head)
    if condition is None:
        return None
    parameters = [symbol(name, kind) for kind, name in zip(e.head.kind.inputs, e.head.names)]
    return _replace(condition, dict(zip(parameters, e.args)))


def _replace(e, replacements):
    if e.is_symbol:
        return replacements.get(e, e)
    if e.is_atom:
        return e
    return _replace(e.head, replacements)(*(_replace(arg, replacements) for arg in e.args))


def declare_literal_evaluator(head, evaluator):
    """Declare how evaluate_literals computes a literal for head.

    Parameters
    ==========

    head : function
        A declared function. A second declaration for the same head raises ValueError.
    evaluator : callable
        Called as evaluator(*args) with the literals passed to evaluate_literals.
        Return a literal of head.kind.output or None.

    >>> from exprcore.assumptions import BoolKind, declare_function, declare_literal_evaluator, evaluate_literals, true
    >>> Flip = declare_function("Flip", BoolKind, returns=BoolKind, domain=true)
    >>> evaluate_literals(Flip, [BoolKind(True)]) is None
    True
    >>> declare_literal_evaluator(Flip, lambda p: BoolKind(not p.value))
    >>> Flip(true), evaluate_literals(Flip, [BoolKind(True)])
    (Flip(true), BoolKind(False))
    """
    if not _is_declared_function(head):
        raise TypeError(f"declare_literal_evaluator expects a declared function, got {head!r}")
    if head in _literal_evaluators:
        raise ValueError(f"an evaluator for {head!r} is already declared")
    if not callable(evaluator):
        raise TypeError(f"the evaluator for {head!r} must be callable, got {evaluator!r}")
    _literal_evaluators[head] = evaluator


def literal_evaluator(head):
    """Look up the literal evaluator for head.

    Parameters
    ==========

    head : function
        A declared function.

    Returns
    =======

    callable or None
        The callable passed to declare_literal_evaluator, or None if none was declared.

    >>> from exprcore.assumptions import BoolKind, declare_function, declare_literal_evaluator, literal_evaluator, true
    >>> Keep = declare_function("Keep", BoolKind, returns=BoolKind, domain=true)
    >>> literal_evaluator(Keep) is None
    True
    >>> def keep(p):
    ...     return p
    >>> declare_literal_evaluator(Keep, keep)
    >>> literal_evaluator(Keep) is keep
    True
    """
    if not _is_declared_function(head):
        raise TypeError(f"literal_evaluator expects a declared function, got {head!r}")
    return _literal_evaluators.get(head)


def evaluate_literals(head, args):
    """Evaluate head on literal arguments.

    Parameters
    ==========

    head : function
        A declared function.
    args : sequence of literals
        Literals of the kinds that head takes.

    Returns
    =======

    literal or None
        The result of evaluator(*args) for evaluator = literal_evaluator(head),
        or None if no evaluator was declared.

    >>> from exprcore.assumptions import declare_function, declare_literal_evaluator, evaluate_literals, true
    >>> from exprcore.core import Many, declare_kind, declare_literal, literal_constant
    >>> Count = declare_kind("Count")
    >>> declare_literal(int, kind=Count)
    >>> Size = declare_function("Size", Many(Count), returns=Count, domain=true)
    >>> declare_literal_evaluator(Size, lambda *terms: Count(len(terms)))
    >>> evaluate_literals(Size, [Count(5), Count(7)])
    Count(2)
    >>> evaluate_literals(Size, [Count(5), literal_constant(7, Count)])
    Traceback (most recent call last):
        ...
    TypeError: evaluate_literals of Size expects a literal of Count, got 7
    >>> Length = declare_function("Length", Many(Count), returns=Count, domain=true)
    >>> declare_literal_evaluator(Length, lambda *terms: len(terms))
    >>> evaluate_literals(Length, [Count(5), Count(7)])
    Traceback (most recent call last):
        ...
    TypeError: evaluate_literals of Length returned 2, which is not a literal of Count
    """
    inputs = head.kind.inputs
    for position, arg in enumerate(args):
        kind = inputs[min(position, len(inputs) - 1)] if inputs else None
        if kind is not None and kind.family is Many:
            kind = kind.params[0]
        if not (isinstance(arg, Literal) and arg.kind is kind):
            raise TypeError(f"evaluate_literals of {head!r} expects a literal of {kind!r}, got {arg!r}")
    evaluator = literal_evaluator(head)
    if evaluator is None:
        return None
    result = evaluator(*args)
    if result is not None and not (isinstance(result, Literal) and result.kind is head.kind.output):
        raise TypeError(
            f"evaluate_literals of {head!r} returned {result!r}, which is not a literal of {head.kind.output!r}"
        )
    return result
