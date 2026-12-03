"""_normalise_streaming gives what normalise gives, keeping the arguments of each associative and commutative function in one sorted list.

    >>> from exprcore.assumptions import false, true
    >>> from exprcore_logic import And, Or
    >>> from exprcore_numbers import BoolKind, Mul, Ne, NumberKind, Pow, log, sin
    >>> x, y, p, q = NumberKind("x"), NumberKind("y"), BoolKind("p"), BoolKind("q")
    >>> _normalise_streaming(y + (x + 0) + x * 1), _normalise_streaming(Pow(y * (2 * x) * 1, 1))
    (Add(y, Mul(2, x)), Pow(Mul(2, x, y), 1))
    >>> _normalise_streaming(And(q, Or(p, false), q, true)), _normalise_streaming(x + 1 + 2)
    (And(p, q), Add(3, x))
    >>> _normalise_streaming(sin(x) * 0), _normalise_streaming(log(x) * 0)
    (0, Mul(0, log(x)))
    >>> _normalise_streaming(log(x) * 0, lambda condition: condition == Ne(x, 0))
    0

An expression that is already normal is returned as it is.

    >>> normal = _normalise_streaming(y + sin(x) + 2 * x)
    >>> normal, _normalise_streaming(normal) is normal
    (Add(y, Mul(2, x), sin(x)), True)

What a count writes is pushed again where normalise leaves it as written.

    >>> from exprcore.normalising import normalise
    >>> e = Mul(x, Pow(Pow(x, 2), 3), Pow(Pow(x, 2), -2))
    >>> normalise(e, lambda condition: True), _normalise_streaming(e, lambda condition: True)
    (Mul(x, Pow(x, 2)), Pow(x, 3))
    >>> _normalise_streaming(e, lambda condition: True, pushes_again=False)
    Mul(x, Pow(x, 2))
"""

from __future__ import annotations

from typing import Callable

from exprcore.assumptions import _has_a_value, _has_evaluator, _holds, domain, domain_of, evaluate, true
from exprcore.core import Expr, _Streaming, is_lambda

from ._combining import combine_arguments
from ._properties import _properties_of, _properties_of_function

__all__ = []

_specs = {}
_unknown = None, None, False


def _normalise_streaming(
    e: Expr, ask: Callable[[Expr], bool | None] | None = None, pushes_again: bool = True,
) -> Expr:
    if not isinstance(e, Expr):
        raise TypeError(f"normalise expects an expression, got {e!r}")
    return _Streaming(ask or _nothing_known, _Hooks, pushes_again).walk(e)


def _nothing_known(condition: Expr) -> bool:
    return False


def _holding(streaming: _Streaming) -> Callable[[Expr], bool]:
    return lambda condition: _holds(streaming.walk(condition), streaming.ask)


class _Hooks:
    evaluate = staticmethod(evaluate)
    is_lambda = staticmethod(is_lambda)

    @staticmethod
    def spec_of(head: Expr) -> tuple | None:
        return _spec_of(head)

    @staticmethod
    def has_a_value(streaming: _Streaming, e: Expr) -> bool:
        return _has_a_value(e, _holding(streaming))

    @staticmethod
    def defined(streaming: _Streaming, written: Expr) -> bool:
        condition = domain_of(written)
        return condition is not None and _holds(condition, _holding(streaming))

    @staticmethod
    def at_node(streaming: _Streaming, head: Expr, args: list[Expr]) -> Expr:
        literal = evaluate(head, args)
        if literal is None:
            return combine_arguments(head, args, _holding(streaming), streaming.node, _properties_of)
        return literal


def _spec_of(head: Expr) -> tuple | None:
    """
    >>> from exprcore_logic import And
    >>> from exprcore_numbers import Add, Mul, NumberKind, Pow, sin
    >>> _spec_of(sin), _spec_of(Pow), _spec_of(NumberKind("x"))
    (None, None, None)
    >>> _spec_of(And)
    (True, True, true, false, False, True)
    >>> _spec_of(Add)
    (True, True, 0, None, True, (Mul, True, NumberKind, 1, 0, True, True, True))
    >>> _spec_of(Mul)
    (True, True, 1, 0, True, (Pow, False, NumberKind, 1, 0, False, False, False))
    """
    spec, written, declared = _specs.get(head, _unknown)
    if spec is not None and (written in _properties_of_function) == declared:
        return spec
    if head not in _properties_of_function:
        return None
    properties = _properties_of(head)
    repetition, written = _written_by(properties.repetition)
    spec = (
        properties.is_associative, properties.is_commutative, properties.identity_element,
        properties.absorbing_element, _has_evaluator(head), repetition,
    )
    _specs[head] = spec, written, written in _properties_of_function
    return spec


def _written_by(template: Expr | None) -> tuple[object, Expr | None]:
    if template is None:
        return None, None
    count, base, written = template.args
    if written == base:
        return True, None
    function = written.head
    properties = _properties_of(function)
    always_defined = function.is_constant and domain(function) == true
    return (
        function, written.args[0] == count, count.kind, count.kind(1).value, count.kind(0).value,
        always_defined, properties.is_commutative, properties.is_associative,
    ), function
