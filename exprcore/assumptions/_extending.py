import operator
from functools import cmp_to_key

from exprcore import core
from exprcore.core import (
    Expr,
    FunctionKind,
    FunctionMacro,
    Kind,
    Lambda,
    Many,
    Symbol,
    _compare_expressions,
    declare_function_macro,
    is_lambda,
    literal_constant,
    set_operator,
    symbol,
)

from ._domains import _check_domain, _domains, _evaluations, domain, evaluate

__all__ = ["extend_kind"]

_OPERATORS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
    "**": operator.pow,
    "neg": operator.neg,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
}


def extend_kind(name, kind, literals, declarations, domains=None, print_literal=None, literal_sort_key=None):
    """Declare a kind whose literals are those of kind and more, with a counterpart of each declaration of kind.

    >>> from enum import Enum
    >>> from fractions import Fraction
    >>> from exprcore.assumptions import domain, evaluate, true
    >>> from exprcore.core import literal_constant, symbol
    >>> import exprcore_numbers as numbers
    >>> class Unbounded(Enum):
    ...     infinity = "infinity"
    >>> WithInfinity, counterparts = extend_kind(
    ...     "WithInfinity", numbers.NumberKind, Unbounded,
    ...     [getattr(numbers, name) for name in numbers.__all__],
    ...     domains={numbers.Pow: true}, print_literal=lambda value: value.value,
    ... )
    >>> Add, Pow, Sub, log, pi = (counterparts[f] for f in (numbers.Add, numbers.Pow, numbers.Sub, numbers.log, numbers.pi))
    >>> x, infinity = symbol("x", WithInfinity), literal_constant(Unbounded.infinity, WithInfinity)
    >>> x + infinity, (x - pi).head is Add, Add is numbers.Add, Add.kind
    (Add(x, infinity), True, False, FunctionKind((Many(WithInfinity),), WithInfinity))
    >>> x + symbol("y", numbers.NumberKind)
    Traceback (most recent call last):
        ...
    TypeError: Add expects WithInfinity, got NumberKind: y

    The literals of kind keep their standard form and their printing.

    >>> literal_constant(Fraction(4, 2), WithInfinity), literal_constant(Fraction(1, 2), WithInfinity)
    (2, Rational(1, 2))

    A domain is carried over unless one is given.

    >>> domain(log), domain(log).args[0].kind, domain(numbers.Pow), domain(Pow)
    (Ne(x, 0), WithInfinity, Or(Ne(base, 0), Gt(re(exp), 0)), true)

    A counterpart evaluates where its arguments are literals of kind.

    >>> evaluate(Add, [WithInfinity(1), WithInfinity(Fraction(1, 2))])
    WithInfinity(Fraction(3, 2))
    >>> evaluate(Add, [WithInfinity(1), WithInfinity(Unbounded.infinity)]) is None
    True

    A declaration that needs another is refused without it.

    >>> extend_kind("Broken", numbers.NumberKind, Unbounded, [numbers.log])
    Traceback (most recent call last):
        ...
    ValueError: Broken: the domain of log mentions Ne, which has no counterpart; add Ne to the declarations
    """
    if not isinstance(kind, Kind):
        raise TypeError(f"extend_kind expects a kind to extend, got {kind!r}")
    added = literals if isinstance(literals, tuple) else (literals,)
    for literal_type in added:
        if literal_type in kind.literals:
            raise ValueError(f"{name}: {literal_type.__name__} is already a literal type of {kind!r}")
    found = _declarations_mentioning(declarations, kind)
    domains = dict(domains or {})
    for function, condition in domains.items():
        if not any(function is d for d in found if isinstance(d, Expr) and d.kind.inputs is not None):
            raise ValueError(f"{name}: domains has {function!r}, which is not a function among the declarations")
        _check_domain(function.name, condition, _parameters(function))
    _check_each_has_what_it_needs(name, found, domains, kind)

    new = core.declare_kind(
        name,
        literals=kind.literals + added,
        literal_sort_key=_sort_key(kind, literal_sort_key),
        convert={literal_type: lambda value: kind(value).value for literal_type in kind.literals},
        print_literal=_printer(kind, print_literal),
    )

    def counterpart_kind(k):
        if k is kind:
            return new
        if k.inputs is not None:
            return FunctionKind(tuple(map(counterpart_kind, k.inputs)), counterpart_kind(k.output))
        if k.family is not None:
            return k.family(*map(counterpart_kind, k.params))
        return k

    counterparts = {}

    def translated(e):
        if e.is_symbol:
            return symbol(e.name, counterpart_kind(e.kind))
        if e.is_literal_constant:
            return literal_constant(e.literal.value, new) if e.kind is kind else e
        if e.is_declared_constant:
            return counterparts.get(e, e)
        if is_lambda(e):
            return Lambda(tuple(map(translated, e.args[:-1])), translated(e.args[-1]))
        return translated(e.head)(*map(translated, e.args))

    for d in found:
        if isinstance(d, FunctionMacro):
            continue
        if d.kind.inputs is None:
            counterparts[d] = core.declare_constant(d.name, counterpart_kind(d.kind))
            continue
        parameters = [
            Symbol(counterpart_kind(p.kind)) if isinstance(p, Symbol) else counterpart_kind(p) for p in d.params
        ]
        counterparts[d] = core.declare_function(
            d.name, *parameters, returns=counterpart_kind(d.kind.output), names=d.names,
        )

    for d, function in list(counterparts.items()):
        if function.kind.inputs is None:
            continue
        condition = domains[d] if d in domains else domain(d)
        if condition is not None:
            _domains[function] = translated(condition)
        if d in _evaluations:
            _evaluations[function] = _evaluating_in(d, kind, new)

    for d in found:
        if isinstance(d, FunctionMacro):
            counterparts[d] = declare_function_macro(d.name, *map(translated, d.params), body=translated(d.body))

    taken = set()
    for d in found:
        for operator_symbol, apply in _OPERATORS.items():
            kinds = _operand_kinds(d, 1 if operator_symbol == "neg" else 2)
            if kinds is None or (operator_symbol, *kinds) in taken or not _has_operator(d, kinds, apply):
                continue
            taken.add((operator_symbol, *kinds))
            set_operator(counterparts[d], operator_symbol)
    return new, counterparts


def _parameters(function):
    return [symbol(n, k) for n, k in zip(function.names, function.kind.inputs)]


def _kind_mentions(k, kind):
    """
    >>> from exprcore.core import FunctionKind, Many
    >>> from exprcore.assumptions import BoolKind
    >>> from exprcore_numbers import NumberKind
    >>> [_kind_mentions(k, NumberKind) for k in (Many(NumberKind), FunctionKind((BoolKind,), NumberKind), BoolKind)]
    [True, True, False]
    """
    if k is kind:
        return True
    if k.inputs is not None:
        return any(_kind_mentions(input, kind) for input in k.inputs) or _kind_mentions(k.output, kind)
    return any(_kind_mentions(param, kind) for param in k.params)


def _declarations_mentioning(declarations, kind):
    found = []
    for d in declarations:
        if isinstance(d, FunctionMacro):
            mentions = any(_kind_mentions(p.kind, kind) for p in d.params) or _kind_mentions(d.body.kind, kind)
        elif isinstance(d, Expr) and d.is_declared_constant:
            mentions = _kind_mentions(d.kind, kind)
        else:
            mentions = False
        if mentions and not any(d is f for f in found):
            found.append(d)
    return found


def _declarations_in(e):
    if is_lambda(e):
        for arg in e.args:
            yield from _declarations_in(arg)
    elif e.is_declared_constant:
        yield e
    elif not e.is_atom:
        yield from _declarations_in(e.head)
        for arg in e.args:
            yield from _declarations_in(arg)


def _check_each_has_what_it_needs(name, found, domains, kind):
    for d in found:
        if isinstance(d, FunctionMacro):
            where, e = f"the body of {d!r}", d.body
        elif d.kind.inputs is not None:
            where, e = f"the domain of {d!r}", domains[d] if d in domains else domain(d)
        else:
            continue
        if e is not None:
            for used in _declarations_in(e):
                if _kind_mentions(used.kind, kind) and not any(used is f for f in found):
                    raise ValueError(
                        f"{name}: {where} mentions {used!r}, which has no counterpart; add {used!r} to the declarations"
                    )


def _sort_key(kind, literal_sort_key):
    in_order_of_kind = cmp_to_key(
        lambda a, b: _compare_expressions(literal_constant(a, kind), literal_constant(b, kind))
    )

    def sort_key(value):
        if type(value) in kind.literals:
            return (0, in_order_of_kind(value))
        return (1, value if literal_sort_key is None else literal_sort_key(value))

    return sort_key


def _printer(kind, print_literal):
    def printed(value):
        if type(value) in kind.literals:
            return repr(literal_constant(value, kind))
        return repr(value) if print_literal is None else print_literal(value)

    return printed


def _evaluating_in(original, kind, new):
    def evaluate_literals(*args):
        args_of_kind = []
        for arg in args:
            if arg.kind is new:
                if type(arg.value) not in kind.literals:
                    return None
                arg = kind(arg.value)
            args_of_kind.append(arg)
        result = evaluate(original, args_of_kind)
        if result is not None and result.kind is kind:
            return new(result.value)
        return result

    return evaluate_literals


def _operand_kinds(d, count):
    """
    >>> from exprcore_numbers import Add, Neg, Pow, sin
    >>> _operand_kinds(Add, 2), _operand_kinds(Pow, 2), _operand_kinds(sin, 2), _operand_kinds(Neg, 1)
    ([NumberKind, NumberKind], [NumberKind, NumberKind], None, [NumberKind])
    """
    if isinstance(d, FunctionMacro):
        kinds = [p.kind for p in d.params]
        return kinds if len(kinds) == count else None
    inputs = d.kind.inputs
    if inputs is None:
        return None
    run = inputs[-1].params[0] if inputs and inputs[-1].family is Many else None
    fixed = len(inputs) - (run is not None)
    if fixed > count or (fixed < count and run is None):
        return None
    return [inputs[i] if i < fixed else run for i in range(count)]


def _has_operator(d, kinds, apply):
    """
    >>> import operator
    >>> from exprcore_numbers import NumberKind, Sub, Add
    >>> kinds = [NumberKind, NumberKind]
    >>> _has_operator(Sub, kinds, operator.sub), _has_operator(Add, kinds, operator.sub), _has_operator(Add, kinds, operator.add)
    (True, False, True)
    """
    operands = [symbol(n, k) for n, k in zip("ab", kinds)]
    try:
        return apply(*operands) == d(*operands)
    except TypeError:
        return False
