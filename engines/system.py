"""An engine is a class: Engine(system) loads the system, and reduce(e, ask=None) returns e simplified.

    >>> from exprcore.core import Lambda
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

A result is right where system.in_order gives what normalise gives, so an engine need not flatten or sort its result.

    >>> system.in_order(engine.reduce(Add(y, Mul(x, 1), 0))) == normalise(Add(y, Mul(x, 1), 0))
    True

A variable under an associative head binds one argument, never several or an application of that head; rewrite binds several.

    >>> normalise(Add(x, y, x, y)), engine.reduce(Add(x, y, x, y))
    (Add(Mul(2, x), Mul(2, y)), Mul(Add(x, y), 2))

A rule holds in every order of a commutative function's arguments and matches any two of more; given in one order, it is refused for an associative-only one.

    >>> [r.pattern for r in system_of(Add).rules][2:4], normalise(Add(0, y, x)), normalise(Add(y, x, y))
    ([Add(a, 0), Add(a, a)], Add(x, y), Add(x, Mul(2, y)))

Rules come more specific first; where two match the same arguments the first is applied, and any order of rewriting until none applies is allowed.

    >>> [r.name for r in system_of(Add).rules if r.name.startswith("add")]
    ['add_copies_and_copies', 'add_copy_and_copies', 'add_identity', 'add_two_copies']
    >>> system.in_order(RewriteEngine(system_of(Add, without_properties=["applied_twice"])).reduce(Add(x, x, x, x)))
    Mul(4, x)

Pattern variables have kinds, and match only expressions of their kind.

    >>> from engines.conformance import abstract
    >>> join, meet, inverse, nonzero, Term, Count, z = abstract("Join", "Meet", "Inverse", "Nonzero", "Term", "Count", "z")
    >>> [(v, v.kind) for v in system_of(join).rules[1].variables]
    [(a, Term), (m, Count)]

Symbols are unknown at load, may have any name, and are distinct across kinds; literals are of the kind's Python types, integers unbounded.

    >>> Term("x") == Count("x"), normalise(join(Term(2**62), Term(2**62), Term("a b")))
    (False, Join(9223372036854775808, a b))

signature(F) gives the kinds of F's arguments, whether it takes any number of them, and the kind it returns.

    >>> signature(join), signature(abstract("Scale")[0])
    (((Term,), True, Term), ((Count, Term), False, Term))

An evaluator takes literals and returns a literal or None; for an associative function it may be given two at a time; in_order evaluates the rest.

    >>> system.evaluators[Add](NumberKind(2), NumberKind(3), NumberKind(4)), system.evaluators[Add](NumberKind(2), NumberKind(3))
    (9, 5)
    >>> normalise(meet(join(Term(2), Term(-1)), z)), system_of(join, meet).in_order(meet(join(Term(2), Term(-1)), z))
    (1, Meet(1, z))

An application of no arguments or one reduces as normalise reduces it.

    >>> normalise(Add()), normalise(Mul()), normalise(Add(x))
    (0, 1, x)

always_holds covers bindings built from the system; an input with another head or a symbol head needs rule_holds, called mid-reduction.

    >>> absorbing = [r for r in system_of(meet).rules if r.name == "meet_absorbing"][0]
    >>> always_holds(absorbing, system_of(meet)), rule_holds(absorbing, {absorbing.variables[0]: inverse(z)})
    (True, False)

ask returns True, False or None, and only True lets a rule apply; it belongs to one call, must not be kept, and may call normalise.

    >>> rule_holds(absorbing, {absorbing.variables[0]: inverse(z)}, lambda c: None), rule_holds(absorbing, {absorbing.variables[0]: inverse(z)}, lambda c: c == nonzero(z))
    (False, True)

Conformance gives an engine inputs with heads outside its system through reduced(..., outside=...).

    >>> reduced(RewriteEngine, meet(inverse(z), 1), outside=(inverse,)), inverse in functions_for(meet(inverse(z), 1))
    (Meet(1, Inverse(z)), True)

Nothing under a Lambda is rewritten.

    >>> normalise(Lambda((x,), Add(x, 0)))
    Lambda(x, Add(x, 0))

Optional: reduce(e, ask) == from_engine(reduce_term(to_engine(e), ask)), callback_seconds sums time in Python called back, close frees the engine.

    >>> OPTIONAL
    ('to_engine', 'reduce_term', 'from_engine', 'callback_seconds', 'close')
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Callable

from exprcore.assumptions import _has_a_value, domain, false, true
from exprcore.assumptions._domains import _evaluations
from exprcore.core import Expr, Many
from exprcore.normalising import normalise, property_rules

__all__ = ["OPTIONAL", "System", "always_holds", "functions_for", "reduced", "rule_holds", "signature", "system_of"]

_constructed = {}
OPTIONAL = ("to_engine", "reduce_term", "from_engine", "callback_seconds", "close")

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


def _size(e):
    stack, size = [e], 0
    while stack:
        e = stack.pop()
        size += 1
        if not e.is_atom:
            stack.extend(e.args)
    return size


class System:
    __slots__ = ("associative", "commutative", "evaluators", "functions", "rules")

    def __init__(self, functions, allows):
        for F in functions:
            if not (isinstance(F, Expr) and _is_declared_function(F)):
                raise TypeError(f"system_of expects declared functions, got {F!r}")
        functions = _closed(functions, allows)
        set_ = object.__setattr__
        set_(self, "functions", functions)
        set_(self, "associative", tuple(F for F in functions if F.properties.is_associative and allows(F, _AC[0])))
        set_(self, "commutative", tuple(F for F in functions if F.properties.is_commutative and allows(F, _AC[1])))
        set_(self, "evaluators", MappingProxyType({F: _evaluations[F] for F in functions if F in _evaluations}))
        rules = [sorted((r for r in property_rules(F) if allows(F, _property_of(F, r))), key=lambda r: -_size(r.pattern)) for F in functions]
        set_(self, "rules", tuple(r for group in rules for r in group))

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
    """Gather what the functions, and those in the replacements of their rules, declare, after the chosen properties filter it.

    >>> from exprcore_logic import And
    >>> from exprcore_numbers import Add, NumberKind, Pow, log
    >>> system = system_of(Add, And, Pow, log)
    >>> system.functions, system.associative, system.commutative
    ((Add, And, Pow, log, Mul), (Add, And, Mul), (Add, And, Mul))
    >>> list(system.evaluators), system.evaluators[Pow](NumberKind(2), NumberKind(3))
    ([Add, Pow, Mul], 8)
    >>> [r.name for r in system.rules][:8]
    ['add_copies_and_copies', 'add_copy_and_copies', 'add_identity', 'add_two_copies', 'and_identity', 'and_absorbing', 'and_idempotent', 'pow_applied_twice']
    >>> [r.name for r in system_of(Add, And, without_properties=["repetition", ("absorbing_element", And)]).rules]
    ['add_identity', 'and_identity']

    A rule is data. Each symbol in it is a variable; each symbol in an expression to reduce is a constant.

    >>> r = system.rules[1]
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


def signature(F: Expr) -> tuple:
    """The kinds of F's arguments, whether it takes any number of them, and the kind it returns.

    >>> from exprcore_numbers import Add, Pow
    >>> signature(Add), signature(Pow)
    (((NumberKind,), True, NumberKind), ((NumberKind, NumberKind), False, NumberKind))
    """
    variadic = [getattr(p, "family", None) is Many for p in F.kind.inputs]
    kinds = tuple(p.params[0] if many else p for p, many in zip(F.kind.inputs, variadic))
    return kinds, any(variadic), F.kind.output


def always_holds(rule, system: System) -> bool:
    """Whether rule_holds is True for every binding to expressions of the system's functions, symbols and literals.

    >>> from exprcore_numbers import Add, Mul, log
    >>> from engines.conformance import abstract
    >>> [(r.name, always_holds(r, system_of(*abstract("Meet")))) for r in system_of(*abstract("Meet")).rules]
    [('meet_identity', True), ('meet_absorbing', True), ('meet_idempotent', True)]
    >>> [r.name for r in system_of(Mul, log).rules if not always_holds(r, system_of(Mul, log))]
    ['mul_copies_and_copies', 'mul_copy_and_copies', 'mul_absorbing', 'pow_applied_twice']
    """
    return rule.condition is None and (not rule.erased or all(domain(F) == true for F in system.functions))


def _substituted(e, bindings):
    if e.is_symbol:
        return bindings.get(e, e)
    if e.is_atom:
        return e
    return _substituted(e.head, bindings)(*(_substituted(arg, bindings) for arg in e.args))


def reduced(engine: type, e: Expr, ask: Callable[[Expr], bool | None] | None = None, outside=(), **chosen) -> Expr:
    """engine(system).reduce(e, ask) in exprcore's order, for the system of functions_for(e) less those outside; each engine is constructed once per system.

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
    functions = tuple(F for F in functions_for(e, **chosen) if F not in outside)
    key = (engine, functions, repr(chosen))
    if key not in _constructed:
        system = system_of(*functions, **chosen)
        _constructed[key] = (system, engine(system))
    system, instance = _constructed[key]
    return system.in_order(instance.reduce(e, ask))
