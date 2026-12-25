"""rewrite applies the rules until none applies.

    >>> from exprcore.rewriting import rewrite
    >>> from exprcore_numbers import NumberKind, accept_plain_values, log, sin, symbols
    >>> from exprcore_numbers.arithmetic_rules import rules
    >>> accept_plain_values(NumberKind)
    >>> x, y = symbols("x y", NumberKind)
    >>> rewrite((x + 0) * 1 + y * 0, rules)
    x

The rule a * 0 -> 0 applies when the erased part has a value.

    >>> rewrite(sin(x) * 0, rules)
    0

It does not apply when the erased part may have no value.

    >>> rewrite(log(x) * 0, rules)               # log(0) * 0 has no value
    Mul(log(x), 0)

A condition holds when ask returns True for it.

    >>> rewrite(x / x, rules), rewrite(x / x, rules, ask=lambda condition: True)
    (Mul(x, Pow(x, -1)), 1)
"""

from exprcore.assumptions import _has_a_value, _holds
from exprcore.core import Expr
from exprcore.essentials.functions import is_lambda
from exprcore.essentials.registration import _is_declared_function

from ._rules import is_flat, is_unordered

__all__ = ["rewrite"]


def rewrite(e, rules, ask=None):
    """Apply the rules to e until none applies.

    Args:
        e: The expression to rewrite.
        rules: The rules to try, in order.
        ask: Called as ask(condition). Returns True if condition holds, False if it does
            not, and None if it cannot tell. A rule that needs condition applies only where
            ask returns True.

    Returns:
        The rewritten expression.
    """
    if not isinstance(e, Expr):
        raise TypeError(f"rewrite expects an expression, got {e!r}")
    return _rewrite(e, tuple(rules), ask or (lambda condition: False))


def _rewrite(e, rules, ask):
    if e.is_atom or is_lambda(e):
        return e
    head = _rewrite(e.head, rules, ask)
    args = tuple(_rewrite(arg, rules, ask) for arg in e.args)
    if head != e.head or args != e.args:
        e = head(*args)
    flat_e = _flatten(e)
    for rule in rules:
        result = _apply(rule, flat_e, ask)
        if result is not None and result != flat_e:
            return _rewrite(result, rules, ask)
    return e


def _apply(rule, e, ask):
    for bindings, used in _match_top(rule.pattern, e):
        condition = rule.condition
        if condition is not None and not _holds(_substitute(condition, bindings), ask):
            continue
        if not all(_has_a_value(bindings[v], ask) for v in rule.erased):
            continue
        replacement = _substitute(rule.replacement, bindings)
        if used is None:
            return replacement
        first = min(used)
        args = [replacement if i == first else arg
                for i, arg in enumerate(e.args) if i == first or i not in used]
        return _flatten(e.head(*args))
    return None


def _flatten(e):
    if not (_is_declared_function(e.head) and is_flat(e.head)):
        return e
    if not any(arg.head == e.head for arg in e.args):
        return e
    args = []
    for arg in e.args:
        args.extend(arg.args if arg.head == e.head else (arg,))
    return e.head(*args)


def _match_top(pattern, e):
    head = pattern.head
    if not (_is_declared_function(head) and is_unordered(head) and is_flat(head)):
        for bindings in _match(pattern, e, {}):
            yield bindings, None
        return
    if e.head != head:
        return
    for bindings, used in _match_unordered(pattern.args, e.args, {}, ()):
        if len(used) == len(e.args):
            yield bindings, None
        elif used:
            yield bindings, set(used)


def _match(pattern, e, bindings):
    if pattern.is_symbol:
        if pattern.kind != e.kind:
            return
        if pattern not in bindings:
            yield {**bindings, pattern: e}
        elif bindings[pattern] == e:
            yield bindings
    elif pattern.is_atom:
        if pattern == e:
            yield bindings
    elif not e.is_atom:
        for with_head in _match(pattern.head, e.head, bindings):
            if _is_declared_function(pattern.head) and is_unordered(pattern.head):
                for new, used in _match_unordered(pattern.args, e.args, with_head, ()):
                    if len(used) == len(e.args):
                        yield new
            elif len(pattern.args) == len(e.args):
                yield from _match_in_order(pattern.args, e.args, with_head)


def _match_in_order(patterns, args, bindings):
    if not patterns:
        yield bindings
        return
    for new in _match(patterns[0], args[0], bindings):
        yield from _match_in_order(patterns[1:], args[1:], new)


def _match_unordered(patterns, args, bindings, used):
    if not patterns:
        yield bindings, used
        return
    for i, arg in enumerate(args):
        if i not in used:
            for new in _match(patterns[0], arg, bindings):
                yield from _match_unordered(patterns[1:], args, new, used + (i,))


def _substitute(e, bindings):
    if e.is_symbol:
        return bindings.get(e, e)
    if e.is_atom:
        return e
    return _substitute(e.head, bindings)(*(_substitute(arg, bindings) for arg in e.args))
