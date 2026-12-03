from types import SimpleNamespace

from engines.conformance import conformance_cases, engine_failures
from engines.system import functions_for, system_of

CHOSEN = [case for case in conformance_cases() if case[0].startswith("chosen")]


def _with(system, **changes):
    fields = {name: getattr(system, name) for name in ("functions", "associative", "commutative", "evaluators", "rules")}
    return SimpleNamespace(**{**fields, **changes, "in_order": system.in_order})


def mutants(engine):
    def changing_ask(change):
        return type("Mutant", (engine,), {"reduce": lambda self, e, ask=None: engine.reduce(self, e, change(ask))})

    def changing_system(name, change):
        return type("Mutant", (engine,), {"__init__": lambda self, system: engine.__init__(self, _with(system, **{name: change(system)}))})

    yield "ask True", changing_ask(lambda ask: lambda condition: True)
    yield "ask ignored", changing_ask(lambda ask: None)
    yield "False holds", changing_ask(lambda ask: ask and (lambda condition: ask(condition) is not None))
    yield "no evaluators", changing_system("evaluators", lambda system: {})
    for name in sorted({r.name for _, e, _, _ in CHOSEN for r in system_of(*functions_for(e)).rules}):
        yield f"without {name}", changing_system("rules", lambda system, name=name: tuple(r for r in system.rules if r.name != name))


def unseen_mutants(engine, cases=CHOSEN):
    own = {name for name, *_ in engine_failures(engine, cases)}
    return [name for name, mutant in mutants(engine) if not {name for name, *_ in engine_failures(mutant, cases)} - own]
