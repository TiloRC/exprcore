"""The domain attribute holds the condition registered for a function.

    >>> from exprcore.definedness import domain_of, register_domain
    >>> from exprcore_numbers import Ne, NumberKind, Pow, accept_plain_values, declare_function, log, sin, symbol
    >>> accept_plain_values(NumberKind)
    >>> log.domain, sin.domain, Pow.domain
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
"""

from exprcore.core import Expr, symbol
from exprcore.essentials.booleans import BoolKind
from exprcore.essentials.registration import _is_declared_function, declare_function_attribute, registration_handler

__all__ = ["domain_of", "register_domain"]

_domains = {}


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

    >>> from exprcore.core import declare_function, literal_constant, symbols
    >>> from exprcore.definedness import domain_of, register_domain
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
    stack = [e]
    while stack:
        e = stack.pop()
        yield e
        if not e.is_atom:
            stack.extend(reversed((e.head, *e.args)))


def _domain(function):
    return _domains.get(function, (None,))[0]


declare_function_attribute("domain", _domain, declared_only=True)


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

    >>> from exprcore.core import symbol
    >>> from exprcore.definedness import domain_of
    >>> from exprcore_numbers import NumberKind, log
    >>> y = symbol("y", NumberKind)
    >>> log.domain, domain_of(log(y))
    (Ne(x, 0), Ne(y, 0))
    """
    if not (isinstance(e, Expr) and _is_declared_function(e.head)):
        raise TypeError(f"domain_of expects an application of a declared function, got {e!r}")
    if e.head not in _domains:
        return None
    condition, parameters = _domains[e.head]
    return _substitute(condition, dict(zip(parameters, e.args)))


def _substitute(e, replacements):
    pending, built = [(e, False)], []
    while pending:
        e, parts_are_built = pending.pop()
        if parts_are_built:
            start = len(built) - len(e.args) - 1
            head, *args = built[start:]
            built[start:] = [head(*args)]
        elif e.is_atom:
            built.append(replacements.get(e, e) if e.is_symbol else e)
        else:
            pending.append((e, True))
            pending.extend((part, False) for part in reversed((e.head, *e.args)))
    return built.pop()


@registration_handler("domain")
def _register_domain(head, value, undo):
    register_domain(head, value)
    undo(_domains.pop, head)
