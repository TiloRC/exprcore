"""Each function has a declared domain.

    >>> from exprcore.assumptions import domain, domain_of, true
    >>> from exprcore_numbers import Ne, NumberKind, Pow, declare_function, log, sin
    >>> domain(log), domain(sin), domain(Pow)
    (Ne(x, 0), true, Or(Ne(base, 0), Gt(re(exp), 0)))

domain_of puts the arguments of an application in place of the parameters.

    >>> y = NumberKind("y")
    >>> domain_of(log(y + 1)), domain_of(Pow(y, -1))
    (Ne(Add(y, 1), 0), Or(Ne(y, 0), Gt(re(-1), 0)))

A domain must be a BoolKind expression whose symbols are all parameters.

    >>> t = NumberKind("t")
    >>> sinc = declare_function("sinc", t, returns=NumberKind, domain=true)
    >>> declare_function("f", t, returns=NumberKind, domain=log(y))
    Traceback (most recent call last):
        ...
    TypeError: the domain of f must be a BoolKind expression, got log(y)
    >>> declare_function("f", t, returns=NumberKind, domain=Ne(y, 0))
    Traceback (most recent call last):
        ...
    ValueError: the domain of f mentions y, which is not one of its parameters

A function declared with evaluate is evaluated where every argument is a literal.

    >>> from exprcore_numbers import Add, Lt, Rational
    >>> half, x = Rational(1, 2), NumberKind("x")
    >>> evaluate(Add, [half, half]), evaluate(Lt, [half, NumberKind(0)]), evaluate(Add, [half, x])
    (1, false, None)
"""

from exprcore import core
from exprcore.core import Expr, _register_domain, _register_evaluation, _reset_native_table

from ._booleans import BoolKind

__all__ = ["declare_function", "domain", "domain_of", "evaluate", "names_awaiting_a_domain"]

_domains = {}
_evaluations = {}
_reset_native_table("domains")
_reset_native_table("evaluations")

names_awaiting_a_domain = set()


def declare_function(name, *parameters, returns, domain, evaluate=None):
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

    if evaluate is not None and not callable(evaluate):
        raise TypeError(f"evaluate of {name} must be a function of its literal arguments, got {evaluate!r}")

    if symbols:
        parameters = [symbol.kind for symbol in symbols]
    function = core.declare_function(
        name, *parameters, returns=returns, names=tuple(names)
    )
    if domain is not None:
        _domains[function] = domain
        _register_domain(function, domain)
    if evaluate is not None:
        _evaluations[function] = evaluate
        _register_evaluation(function, evaluate)
    return function


def _has_evaluator(function):
    return function in _evaluations


def _subexpressions(e):
    yield e
    if not e.is_atom:
        yield from _subexpressions(e.head)
        for arg in e.args:
            yield from _subexpressions(arg)


def _is_declared_function(e):
    return isinstance(e, Expr) and e.is_constant and e.kind.inputs is not None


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
    parameters = [kind(name) for kind, name in zip(e.head.kind.inputs, e.head.names)]
    return _replace(condition, dict(zip(parameters, e.args)))


def _replace(e, replacements):
    if e.is_symbol:
        return replacements.get(e, e)
    if e.is_atom:
        return e
    return _replace(e.head, replacements)(*(_replace(arg, replacements) for arg in e.args))


def evaluate(head, args):
    """The expression that head(*args) is equal to, or None to leave head(*args) as written.

    Args:
        head: A function.
        args: Arguments that head accepts. Unless each is a literal, the result is None.

    Returns:
        What the evaluate given to declare_function for head returns when called as
        evaluate(*args). None if head was declared without evaluate.

    >>> from exprcore.assumptions import true
    >>> from exprcore.core import Many, declare_kind
    >>> Count = declare_kind("Count", literals=int)
    >>> count_terms, count_terms_as_int = lambda *terms: Count(len(terms)), lambda *terms: len(terms)
    >>> Size = declare_function("Size", Many(Count), returns=Count, domain=true, evaluate=count_terms)
    >>> evaluate(Size, [Count(5), Count(7)]), evaluate(Size, [Count(5), Count("n")])
    (2, None)
    >>> Length = declare_function("Length", Many(Count), returns=Count, domain=true, evaluate=count_terms_as_int)
    >>> evaluate(Length, [Count(5), Count(7)])
    Traceback (most recent call last):
        ...
    TypeError: evaluate of Length returned 2, which is not a Count expression
    """
    evaluate_literals = _evaluations.get(head)
    if evaluate_literals is None or not all(arg.is_literal for arg in args):
        return None
    result = evaluate_literals(*args)
    if result is not None and not (isinstance(result, Expr) and result.kind == head.kind.output):
        raise TypeError(
            f"evaluate of {head!r} returned {result!r}, which is not a {head.kind.output!r} expression"
        )
    return result
