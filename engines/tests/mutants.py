from types import SimpleNamespace
from typing import NamedTuple

import engines.system
from engines.conformance import conformance_cases, engine_failures
from engines.system import always_holds, functions_for, system_of
from exprcore.assumptions import domain, true

CHOSEN = [case for case in conformance_cases() if case[0].startswith("chosen")]


def _with(system, **changes):
    fields = {name: getattr(system, name) for name in ("functions", "associative", "commutative", "evaluators", "rules")}
    return SimpleNamespace(**{**fields, **changes, "in_order": system.in_order})


class _RuleWithoutErased(NamedTuple):
    pattern: object
    replacement: object
    condition: object
    variables: tuple
    name: str
    erased: tuple = ()


def _without_erased(r):
    return _RuleWithoutErased(r.pattern, r.replacement, r.condition, r.variables, r.name)


def _wrapping(evaluator):
    def wrapped(*arguments):
        result = evaluator(*arguments)
        if result is None or not isinstance(result.value, int) or isinstance(result.value, bool):
            return result
        return result.kind((result.value + 2**63) % 2**64 - 2**63)

    return wrapped


def mutants(engine):
    def changing_ask(change):
        return type("Mutant", (engine,), {"reduce": lambda self, e, ask=None: engine.reduce(self, e, change(ask))})

    def changing_system(name, change):
        return type("Mutant", (engine,), {"__init__": lambda self, system: engine.__init__(self, _with(system, **{name: change(system)}))})

    def changing_has_a_value(change):
        def reduce(self, e, ask=None):
            kept = engines.system._has_a_value
            engines.system._has_a_value = change(kept)
            try:
                return engine.reduce(self, e, ask)
            finally:
                engines.system._has_a_value = kept

        return type("Mutant", (engine,), {"reduce": reduce})

    yield "ask True", changing_ask(lambda ask: lambda condition: True)
    yield "ask ignored", changing_ask(lambda ask: None)
    yield "False holds", changing_ask(lambda ask: ask and (lambda condition: ask(condition) is not None))
    yield "no evaluators", changing_system("evaluators", lambda system: {})
    yield "erased unchecked where always_holds", changing_system("rules", lambda system: tuple(
        _without_erased(r) if always_holds(r, system) else r for r in system.rules))
    yield "only the head of an erased argument checked", changing_has_a_value(
        lambda has_a_value: lambda e, holds: e.is_atom or domain(e.head) == true or has_a_value(e, holds))
    yield "integers wrap at 2**63", changing_system("evaluators", lambda system: {F: _wrapping(f) for F, f in system.evaluators.items()})
    for name in sorted({r.name for _, e, _, _ in CHOSEN for r in system_of(*functions_for(e)).rules}):
        yield f"without {name}", changing_system("rules", lambda system, name=name: tuple(r for r in system.rules if r.name != name))


def unseen_mutants(engine, cases=CHOSEN):
    own = {name for name, *_ in engine_failures(engine, cases)}
    return [name for name, mutant in mutants(engine) if not {name for name, *_ in engine_failures(mutant, cases)} - own]
