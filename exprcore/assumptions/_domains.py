"""domain looks up the condition registered for a function.

    >>> from exprcore.assumptions import domain, domain_of, register_domain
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
    >>> f = declare_function("f", t, returns=NumberKind)
    >>> register_domain(f, log(y))
    Traceback (most recent call last):
        ...
    TypeError: the domain of f must be a BoolKind expression, got log(y)
    >>> register_domain(f, Ne(y, 0))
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
    "domain", "domain_of", "evaluate_literals", "literal_evaluator", "register_domain", "register_literal_evaluator",
]

_domains = {}
_literal_evaluators = {}


def register_domain(head, condition, *, parameters=None):
    """Register the condition under which applications of head have a value.

    Parameters
    ==========

    head : function
        A declared function. A second registration for the same head raises ValueError.
    condition : expression
        A BoolKind expression whose symbols are all parameters. Use true for
        a function defined on every input.
    parameters : sequence of symbols, optional
        One symbol per input, in order, with matching kinds and distinct names.
        By default, use the symbols from the declaration of head. If head
        has no parameter names, supply parameters when condition uses symbols.

    >>> from exprcore.assumptions import domain_of, register_domain
    >>> from exprcore.core import declare_function, literal_constant, symbols
    >>> from exprcore_numbers import Ne, NumberKind
    >>> x, y = symbols("x y", NumberKind)
    >>> zero = literal_constant(0, NumberKind)
    >>> f = declare_function("f", NumberKind, returns=NumberKind)
    >>> e = f(y)
    >>> domain_of(e) is None
    True
    >>> register_domain(f, Ne(x, zero), parameters=(x,))
    >>> domain_of(e)
    Ne(y, 0)
    """
    if not _is_declared_function(head):
        raise TypeError(f"register_domain expects a declared function, got {head!r}")
    if head in _domains:
        raise ValueError(f"a domain for {head!r} is already registered")
    if not (isinstance(condition, Expr) and condition.kind is BoolKind):
        raise TypeError(f"the domain of {head!r} must be a BoolKind expression, got {condition!r}")
    parameters = _domain_parameters(head, parameters)
    for e in _subexpressions(condition):
        if e.is_symbol and e not in parameters:
            raise ValueError(
                f"the domain of {head!r} mentions {e!r}, which is not one of its parameters"
            )
    _domains[head] = condition, parameters


def _domain_parameters(head, parameters):
    inputs = head.kind.inputs
    if parameters is None:
        return tuple(symbol(name, kind) for name, kind in zip(head.names, inputs))
    parameters = tuple(parameters)
    if len(parameters) != len(inputs):
        raise ValueError(f"the domain of {head!r} needs {len(inputs)} parameters, got {len(parameters)}")
    names = set()
    for parameter, kind in zip(parameters, inputs):
        if not (isinstance(parameter, Expr) and parameter.is_symbol and parameter.kind is kind):
            raise TypeError(f"the domain of {head!r} expects a {kind!r} symbol, got {parameter!r}")
        if parameter.name in names:
            raise ValueError(f"the domain of {head!r} has two parameters named {parameter.name}")
        names.add(parameter.name)
    return parameters


def _subexpressions(e):
    yield e
    if not e.is_atom:
        yield from _subexpressions(e.head)
        for arg in e.args:
            yield from _subexpressions(arg)


def _is_declared_function(e):
    return isinstance(e, Expr) and core._is_function_declaration(e)


def domain(function):
    """Look up the domain registered for a function.

    Parameters
    ==========

    function : function
        A declared function.

    Returns
    =======

    expression or None
        The condition passed to register_domain, or None if none was registered.

    >>> from exprcore.assumptions import BoolKind, domain, register_domain, true
    >>> from exprcore.core import declare_function
    >>> Flip = declare_function("Flip", BoolKind, returns=BoolKind)
    >>> domain(Flip) is None
    True
    >>> register_domain(Flip, true)
    >>> domain(Flip)
    true
    """
    if not _is_declared_function(function):
        raise TypeError(f"domain expects a declared function, got {function!r}")
    return _domain(function)


def _domain(function):
    return _domains.get(function, (None,))[0]


core._set_function_attribute("domain", _domain, declared_only=True)


def domain_of(e):
    """Substitute the arguments of e into the domain of e.head.

    Parameters
    ==========

    e : expression
        An application of a declared function.

    Returns
    =======

    expression or None
        The condition with each parameter replaced by its argument,
        or None if no domain was registered for e.head.

    >>> from exprcore.assumptions import domain, domain_of
    >>> from exprcore.core import symbol
    >>> from exprcore_numbers import NumberKind, log
    >>> y = symbol("y", NumberKind)
    >>> domain(log), domain_of(log(y))
    (Ne(x, 0), Ne(y, 0))
    """
    if not (isinstance(e, Expr) and _is_declared_function(e.head)):
        raise TypeError(f"domain_of expects an application of a declared function, got {e!r}")
    if e.head not in _domains:
        return None
    condition, parameters = _domains[e.head]
    return _replace(condition, dict(zip(parameters, e.args)))


def _replace(e, replacements):
    if e.is_symbol:
        return replacements.get(e, e)
    if e.is_atom:
        return e
    return _replace(e.head, replacements)(*(_replace(arg, replacements) for arg in e.args))


def register_literal_evaluator(head, evaluator):
    """Register the callable that evaluate_literals uses for head.

    Parameters
    ==========

    head : function
        A declared function. A second registration for the same head raises ValueError.
    evaluator : callable
        Called as evaluator(*args) with the literals passed to evaluate_literals.
        Return a literal of head.kind.output or None.

    >>> from exprcore.assumptions import BoolKind, evaluate_literals, register_literal_evaluator, true
    >>> from exprcore.core import declare_function
    >>> Flip = declare_function("Flip", BoolKind, returns=BoolKind)
    >>> evaluate_literals(Flip, [BoolKind(True)]) is None
    True
    >>> register_literal_evaluator(Flip, lambda p: BoolKind(not p.value))
    >>> Flip(true), evaluate_literals(Flip, [BoolKind(True)])
    (Flip(true), BoolKind(False))
    """
    if not _is_declared_function(head):
        raise TypeError(f"register_literal_evaluator expects a declared function, got {head!r}")
    if head in _literal_evaluators:
        raise ValueError(f"an evaluator for {head!r} is already registered")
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
        The callable passed to register_literal_evaluator, or None if none was registered.

    >>> from exprcore.assumptions import BoolKind, literal_evaluator, register_literal_evaluator
    >>> from exprcore.core import declare_function
    >>> Keep = declare_function("Keep", BoolKind, returns=BoolKind)
    >>> literal_evaluator(Keep) is None
    True
    >>> def keep(p):
    ...     return p
    >>> register_literal_evaluator(Keep, keep)
    >>> literal_evaluator(Keep) is keep
    True
    """
    if not _is_declared_function(head):
        raise TypeError(f"literal_evaluator expects a declared function, got {head!r}")
    return _literal_evaluators.get(head)


core._set_function_attribute("literal_evaluator", _literal_evaluators.get, declared_only=True)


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
        or None if no evaluator was registered.

    >>> from exprcore.assumptions import evaluate_literals, register_literal_evaluator
    >>> from exprcore.core import Many, declare_function, declare_kind, declare_literal, literal_constant
    >>> Count = declare_kind("Count")
    >>> declare_literal(int, kind=Count)
    >>> Size = declare_function("Size", Many(Count), returns=Count)
    >>> register_literal_evaluator(Size, lambda *terms: Count(len(terms)))
    >>> evaluate_literals(Size, [Count(5), Count(7)])
    Count(2)
    >>> evaluate_literals(Size, [Count(5), literal_constant(7, Count)])
    Traceback (most recent call last):
        ...
    TypeError: evaluate_literals of Size expects a literal of Count, got 7
    >>> Length = declare_function("Length", Many(Count), returns=Count)
    >>> register_literal_evaluator(Length, lambda *terms: len(terms))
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
