"""An engine is a class: Engine(system) loads the system, and reduce(e, ask=None) returns e simplified.

    >>> from exprcore.rewriting import rewrite
    >>> from exprcore_numbers import Add, Mul, Ne, NumberKind, log
    >>> class RewriteEngine:
    ...     def __init__(self, system):
    ...         self.rules = system.rules
    ...     def reduce(self, e, ask=None):
    ...         return rewrite(e, self.rules, ask)
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> system = system_of(*functions_for(log(x) * 0 + Add(y, Mul(x, 1), 0)))
    >>> engine = RewriteEngine(system)
    >>> engine.reduce(Add(y, Mul(x, 1), 0)), engine.reduce(log(x) * 0, lambda condition: condition == Ne(x, 0))
    (Add(y, x), 0)

A result is right where system.in_order gives what normalise gives.

    >>> system.in_order(engine.reduce(Add(y, Mul(x, 1), 0))) == normalise(Add(y, Mul(x, 1), 0))
    True
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Callable

from exprcore.assumptions import _has_a_value, domain, false, true
from exprcore.assumptions._domains import _evaluations
from exprcore.core import Expr
from exprcore.normalising import normalise, property_rules

__all__ = ["System", "always_holds", "functions_for", "reduced", "rule_holds", "system_of"]

_constructed = {}

_AC = ("is_associative", "is_commutative")
_PROPERTY_OF_RULE = {
    "identity": "identity_element", "absorbing": "absorbing_element", "idempotent": "repetition",
    "two_copies": "repetition", "copy_and_copies": "repetition", "copies_and_copies": "repetition",
    "applied_twice": "applied_twice",
}


def _property_of(F, rule):
    return _PROPERTY_OF_RULE[rule.name.removeprefix(F.name.lower() + "_")]


def _allows(only_properties, without_properties):
    if only_properties is not None and without_properties is not None:
        raise ValueError("give only_properties or without_properties, not both")
    chosen = only_properties if only_properties is not None else without_properties
    if chosen is None:
        return lambda F, name: True
    items = [(item, None) if isinstance(item, str) else (item[0], set(item[1:])) for item in chosen]

    def mentioned(F, name):
        return any(given == name and (functions is None or F in functions) for given, functions in items)

    return (lambda F, name: mentioned(F, name)) if only_properties is not None else (lambda F, name: not mentioned(F, name))


def _is_declared_function(e):
    return e.is_atom and e.is_constant and e.kind.inputs is not None


def _functions_in(e):
    stack, found = [e], {}
    while stack:
        e = stack.pop()
        if e.is_atom:
            if _is_declared_function(e):
                found[e] = None
        else:
            stack.extend((e.head, *e.args))
    return found


class System:
    __slots__ = ("_allows", "associative", "commutative", "evaluators", "functions", "rules")

    def __init__(self, functions, allows):
        functions = tuple(dict.fromkeys(functions))
        for F in functions:
            if not (isinstance(F, Expr) and _is_declared_function(F)):
                raise TypeError(f"system_of expects declared functions, got {F!r}")
        set_ = object.__setattr__
        set_(self, "functions", functions)
        set_(self, "associative", tuple(F for F in functions if F.properties.is_associative and allows(F, _AC[0])))
        set_(self, "commutative", tuple(F for F in functions if F.properties.is_commutative and allows(F, _AC[1])))
        set_(self, "evaluators", MappingProxyType({F: _evaluations[F] for F in functions if F in _evaluations}))
        set_(self, "rules", tuple(r for F in functions for r in property_rules(F) if allows(F, _property_of(F, r))))
        set_(self, "_allows", allows)

    def __setattr__(self, attribute, value):
        raise AttributeError("a System cannot be changed")

    def __repr__(self):
        return f"System({', '.join(map(repr, self.functions))})"

    def in_order(self, e: Expr) -> Expr:
        """e with the arguments of associative functions flattened, of commutative ones sorted, and literals evaluated.

        >>> from exprcore_numbers import Add, Mul, NumberKind
        >>> x, y = NumberKind("x"), NumberKind("y")
        >>> system_of(Add, Mul).in_order(Add(Mul(y, x), Add(2, x), 0, 1))
        Add(3, x, Mul(x, y))
        """
        chosen = [(name, *Fs) for name, Fs in zip(_AC, (self.associative, self.commutative)) if Fs]
        return normalise(e, only_properties=chosen)


def system_of(*functions: Expr, only_properties=None, without_properties=None) -> System:
    """Gather what the functions declare, after the chosen properties filter it, as the data an engine rewrites with.

    >>> from exprcore_logic import And
    >>> from exprcore_numbers import Add, NumberKind, Pow, log
    >>> system = system_of(Add, And, Pow, log)
    >>> system.functions, system.associative, system.commutative
    ((Add, And, Pow, log), (Add, And), (Add, And))
    >>> list(system.evaluators), system.evaluators[Pow](NumberKind(2), NumberKind(3))
    ([Add, Pow], 8)
    >>> [r.name for r in system.rules]
    ['add_identity', 'add_two_copies', 'add_copy_and_copies', 'add_copies_and_copies', 'and_identity', 'and_absorbing', 'and_idempotent', 'pow_applied_twice']
    >>> [r.name for r in system_of(Add, And, without_properties=["repetition", ("absorbing_element", And)]).rules]
    ['add_identity', 'and_identity']

    A rule is data. Each symbol in it is a variable; each symbol in an expression to reduce is a constant.

    >>> r = system.rules[2]
    >>> r.pattern, r.replacement, r.condition, r.variables, r.erased
    (Add(a, Mul(m, a)), Mul(Add(1, m), a), None, (a, m), ())
    """
    return System(functions, _allows(only_properties, without_properties))


def functions_for(e: Expr, only_properties=None, without_properties=None) -> tuple:
    """The functions of e and of the replacements of their chosen rules, until no new one comes.

    >>> from exprcore_numbers import Add, NumberKind
    >>> x = NumberKind("x")
    >>> functions_for(Add(x, x)), functions_for(Add(x, x), only_properties=["identity_element"])
    ((Add, Mul, Pow), (Add,))
    """
    return _closed(_functions_in(e), _allows(only_properties, without_properties))


def _closed(functions, allows=lambda F, name: True):
    functions = dict.fromkeys(functions)
    unseen = list(functions)
    while unseen:
        F = unseen.pop()
        for r in property_rules(F):
            if allows(F, _property_of(F, r)):
                for G in _functions_in(r.replacement):
                    if G not in functions:
                        functions[G] = None
                        unseen.append(G)
    return tuple(functions)


def rule_holds(rule, bindings: dict, ask: Callable[[Expr], bool | None] | None = None) -> bool:
    """Whether the rule may replace what its pattern matched: its condition, with literals evaluated, holds and erased variables have values.

    >>> from exprcore.rewriting import rule
    >>> from exprcore_numbers import IsInteger, Mul, Ne, NumberKind, Pow, Rational, log
    >>> a, b, x = NumberKind("a"), NumberKind("b"), NumberKind("x")
    >>> integer_power = rule(Pow(Pow(a, 2), b), Pow(a, Mul(2, b)), when=IsInteger(b))
    >>> rule_holds(integer_power, {a: x, b: NumberKind(3)}), rule_holds(integer_power, {a: x, b: Rational(1, 2)}, lambda c: True)
    (True, False)
    >>> absorbing = rule(Mul(a, 0), 0)
    >>> rule_holds(absorbing, {a: log(x)}), rule_holds(absorbing, {a: log(x)}, lambda condition: condition == Ne(x, 0))
    (False, True)
    >>> rule_holds(absorbing, {a: Pow(x, 2)}), rule_holds(absorbing, {a: log(2)}), rule_holds(absorbing, {a: log(0)}, lambda c: True)
    (True, True, False)
    """
    ask = ask or (lambda condition: False)

    def holds(condition):
        condition = normalise(condition)
        return condition == true or (condition != false and ask(condition) is True)

    if rule.condition is not None and not holds(_substituted(rule.condition, bindings)):
        return False
    return all(_has_a_value(bindings[v], holds) for v in rule.erased)


def always_holds(rule, system: System) -> bool:
    """Whether rule_holds is True for every binding to expressions of the system's functions, symbols and literals.

    >>> from exprcore_numbers import Add, Mul, log
    >>> [(r.name, always_holds(r, system_of(Add, Mul))) for r in system_of(Add, Mul).rules][:2]
    [('add_identity', True), ('add_two_copies', True)]
    >>> [r.name for r in system_of(Mul, log).rules if not always_holds(r, system_of(Mul, log))]
    ['mul_absorbing', 'mul_copy_and_copies', 'mul_copies_and_copies']
    """
    return rule.condition is None and (not rule.erased or all(domain(F) == true for F in system.functions))


def _substituted(e, bindings):
    if e.is_symbol:
        return bindings.get(e, e)
    if e.is_atom:
        return e
    return _substituted(e.head, bindings)(*(_substituted(arg, bindings) for arg in e.args))


def reduced(engine: type, e: Expr, ask: Callable[[Expr], bool | None] | None = None, **chosen) -> Expr:
    """engine(system).reduce(e, ask) in exprcore's order, for the system of functions_for(e); each engine is constructed once per system.

    >>> from exprcore.rewriting import rewrite
    >>> from exprcore_numbers import Add, Mul, NumberKind
    >>> class RewriteEngine:
    ...     def __init__(self, system):
    ...         self.rules = system.rules
    ...     def reduce(self, e, ask=None):
    ...         return rewrite(e, self.rules, ask)
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> reduced(RewriteEngine, Add(y, Mul(x, 1), 0)), reduced(RewriteEngine, Add(y, x, x), only_properties=["is_commutative"])
    (Add(x, y), Add(x, x, y))
    """
    functions = functions_for(e, **chosen)
    key = (engine, functions, repr(chosen))
    if key not in _constructed:
        system = system_of(*functions, **chosen)
        _constructed[key] = (system, engine(system))
    system, instance = _constructed[key]
    return system.in_order(instance.reduce(e, ask))
