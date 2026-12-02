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
    return System(*functions)


class CompiledSystem(Protocol):
    def reduce(self, e: Expr, ask: Callable[[Expr], bool | None] | None = None) -> Expr: ...


class Engine(Protocol):
    def compile(self, system: System) -> CompiledSystem: ...
