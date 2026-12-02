from __future__ import annotations

from types import MappingProxyType
from typing import Callable, Protocol

from exprcore.assumptions import _evaluator_of
from exprcore.core import Expr
from exprcore.rewriting import _check_declared_function

from ._properties import property_rules

__all__ = ["CompiledSystem", "Engine", "System", "system_of"]


class System:
    __slots__ = ("associative", "commutative", "evaluators", "functions", "rules")

    def __init__(self, *functions):
        for F in functions:
            _check_declared_function("system_of", F)
        functions = tuple(dict.fromkeys(functions))
        evaluators = {F: _evaluator_of(F) for F in functions if _evaluator_of(F) is not None}
        set_ = object.__setattr__
        set_(self, "functions", functions)
        set_(self, "associative", tuple(F for F in functions if F.properties.is_associative))
        set_(self, "commutative", tuple(F for F in functions if F.properties.is_commutative))
        set_(self, "evaluators", MappingProxyType(evaluators))
        set_(self, "rules", tuple(rule for F in functions for rule in property_rules(F)))

    def __setattr__(self, attribute, value):
        raise AttributeError("a System cannot be changed")

    def __repr__(self):
        return f"System({', '.join(map(repr, self.functions))})"


def system_of(*functions: Expr) -> System:
    """Gather what the functions declare, as the data that an engine rewrites with.

    Parameters
    ==========

    *functions : function
        Declared functions. No other function is in the system, so name every
        function of the expressions to rewrite.

    Returns
    =======

    System
        Has functions, associative, commutative, evaluators and rules, and
        cannot be changed.

    >>> from exprcore.normalising import system_of
    >>> from exprcore_logic import And
    >>> from exprcore_numbers import Add, NumberKind, Pow, log
    >>> system = system_of(Add, And, Pow, log)
    >>> system.functions, system.associative, system.commutative
    ((Add, And, Pow, log), (Add, And), (Add, And))

    evaluators has the evaluate given to declare_function, which is called with literals.

    >>> list(system.evaluators), system.evaluators[Pow](NumberKind(2), NumberKind(3))
    ([Add, Pow], 8)

    rules has the property_rules of each function.

    >>> system.rules[0], [rule.name for rule in system.rules]
    (Rule(Add(a, 0), a, name='add_identity'), ['add_identity', 'and_identity', 'and_absorbing', 'and_idempotent'])

    The repetition of Add is applied by normalise and is in no rule yet.

    >>> Add.properties.repetition
    Lambda(count, term, Mul(count, term))
    """
    return System(*functions)


class CompiledSystem(Protocol):
    """reduce(e, ask) is normalise(e, ask, only_functions=system.functions) up to the order of commutative arguments.

    >>> from exprcore.normalising import normalise, system_of
    >>> from exprcore_numbers import Add, Mul, NumberKind
    >>> class Unsorted:
    ...     def compile(self, system):
    ...         self.functions = system.functions
    ...         return self
    ...     def reduce(self, e, ask=None):
    ...         return normalise(e, ask, only_functions=self.functions, without_properties=["is_commutative"])
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> system, e = system_of(Add, Mul), Add(y, Mul(y, x, 1), x, x, 0)
    >>> result, expected = Unsorted().compile(system).reduce(e), normalise(e, only_functions=system.functions)
    >>> result, expected
    (Add(y, Mul(y, x), Mul(2, x)), Add(y, Mul(2, x), Mul(x, y)))

    The result is right where sorting the arguments of its commutative functions, and nothing else, gives expected.

    >>> normalise(result, only_properties=["is_commutative"]) == expected
    True
    """

    def reduce(self, e: Expr, ask: Callable[[Expr], bool | None] | None = None) -> Expr: ...


class Engine(Protocol):
    """An engine is any object with compile(system), which returns an object with reduce(e, ask).

    >>> from exprcore.normalising import normalise, system_of
    >>> from exprcore_numbers import Add, Mul, Ne, NumberKind, log
    >>> class Compiled:
    ...     def __init__(self, system):
    ...         self.functions = system.functions
    ...     def reduce(self, e, ask=None):
    ...         return normalise(e, ask, only_functions=self.functions)
    >>> class Default:
    ...     def compile(self, system):
    ...         return Compiled(system)
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> compiled = Default().compile(system_of(Add, Mul, log))

    A system is compiled once, and the result reduces any number of expressions.

    >>> compiled.reduce(Add(y, Mul(y, x, 1), x, x, 0)), compiled.reduce(log(x) * 0)
    (Add(y, Mul(2, x), Mul(x, y)), Mul(0, log(x)))
    >>> compiled.reduce(log(x) * 0, lambda condition: condition == Ne(x, 0))
    0

    Not applied yet, so refused with NotImplementedError: normalise reduces with the engine it is given.

    >>> normalise(Add(y, x, 0), engine=Default())  # doctest: +SKIP
    Add(x, y)
    """

    def compile(self, system: System) -> CompiledSystem: ...
