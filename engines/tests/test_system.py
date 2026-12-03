import ast
import doctest
import importlib
from pathlib import Path

import pytest

from engines.conformance import abstract, conformance_cases, engine_failures, selection
from engines.system import functions_for, reduced, system_of
from engines.tests.mutants import CHOSEN, unseen_mutants
from exprcore.normalising import normalise, property_rules
from exprcore.rewriting import rewrite
from exprcore_logic import And
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, log

ROOT = Path(__file__).resolve().parents[2]
x, y = NumberKind("x"), NumberKind("y")


class RewriteEngine:
    def __init__(self, system):
        self.rules = system.rules

    def reduce(self, e, ask=None):
        return rewrite(e, self.rules, ask)


class Recording(RewriteEngine):
    systems, reduced = [], []

    def __init__(self, system):
        super().__init__(system)
        self.systems.append(system)

    def reduce(self, e, ask=None):
        self.reduced.append((e, ask))
        return super().reduce(e, ask)


@pytest.fixture(autouse=True)
def fresh_recording():
    Recording.systems, Recording.reduced = [], []


def test_a_system_gathers_what_its_functions_declare():
    system = system_of(Add, Pow, log, And)
    assert system.functions == (Add, Pow, log, And, Mul)
    assert system.associative == system.commutative == (Add, And, Mul)
    assert set(system.evaluators) == {Add, Pow, Mul}
    assert {repr(r) for r in system.rules} == {repr(r) for F in system.functions for r in property_rules(F)}


def test_a_system_has_the_functions_of_the_replacements_of_its_rules_and_their_rules_more_specific_first():
    join, scale = abstract("Join", "Scale")
    system = system_of(join)
    assert system.functions[:2] == (join, scale) and {F.name for F in system.functions[2:]} == {"CountPlus", "CountTimes"}
    assert [r.name for r in system.rules][:4] == ["join_copies_and_copies", "join_copy_and_copies", "join_identity", "join_two_copies"]


def test_a_system_keeps_the_chosen_properties():
    system = system_of(Add, Mul, without_properties=["is_commutative", "repetition", ("identity_element", Mul)])
    assert system.associative == (Add, Mul) and system.commutative == ()
    assert [r.name for r in system.rules] == ["add_identity", "mul_absorbing"]
    with pytest.raises(ValueError, match="give only_properties or without_properties, not both"):
        system_of(Add, only_properties=[], without_properties=[])


def test_a_system_cannot_be_changed():
    system = system_of(Add)
    with pytest.raises(AttributeError, match="a System cannot be changed"):
        system.rules = ()
    with pytest.raises(TypeError):
        system.evaluators[Mul] = None


@pytest.mark.parametrize("given", [x, Add(x, y)])
def test_a_system_is_of_declared_functions(given):
    with pytest.raises(TypeError, match="system_of expects declared functions"):
        system_of(Add, given)


def test_the_functions_for_an_expression_include_those_of_the_replacements_of_its_rules():
    assert set(functions_for(Add(y, Mul(y, x, 1), x, x, 0))) == {Add, Mul, Pow}
    assert functions_for(Add(x, x), only_properties=["is_associative"]) == (Add,)


def test_reduced_constructs_the_engine_once_per_system_and_passes_ask():
    e = Add(y, Mul(x, 1), x, 0)
    assert reduced(Recording, e) == reduced(Recording, e) == normalise(e)
    assert len(Recording.systems) == 1
    ask = lambda condition: condition == Ne(x, 0)
    assert reduced(Recording, log(x) * 0, ask) == NumberKind(0)
    assert Recording.reduced[-1] == (log(x) * 0, ask)


def test_the_result_of_an_engine_is_put_in_the_order_of_exprcore():
    class Reversing(RewriteEngine):
        def reduce(self, e, ask=None):
            result = super().reduce(e, ask)
            return result.head(*reversed(result.args))

    assert reduced(Reversing, Add(y, x, x)) == Add(y, Mul(2, x))


def test_the_cases_cover_each_selection_shape_and_ask():
    names = [name for name, *_ in conformance_cases()]
    assert len(names) == 293 + len(CHOSEN) == 429
    assert len(list(conformance_cases(divergent=True))) == 436
    for chosen in ("ac", "identity", "absorbing", "idempotent", "repetition", "applied_twice", "all"):
        assert sum(name.startswith(chosen + ",") for name in names) > 20


def test_rewrite_disagrees_on_ten_cases():
    assert len(engine_failures(RewriteEngine)) == 10


def test_the_chosen_cases_see_each_mutant_but_those_of_evaluators_and_of_has_a_value_which_rewrite_does_not_use():
    assert unseen_mutants(RewriteEngine) == ["no evaluators", "only the head of an erased argument checked", "integers wrap at 2**63"]


join, meet, scale, inverse, x_, z_ = abstract("Join", "Meet", "Scale", "Inverse", "x", "z")


def case(e, chosen="all"):
    return [("case", e, None, selection(chosen))]


def test_rewrite_flattens_one_level_only():
    assert engine_failures(RewriteEngine, case(meet(meet(meet(x_, z_)), x_), "idempotent")) != []
    assert engine_failures(RewriteEngine, case(meet(meet(x_, z_), x_), "idempotent")) == []


def test_two_copies_of_copies_are_copies_of_copies_only_where_the_more_specific_rule_comes_first():
    class Reversed(RewriteEngine):
        def __init__(self, system):
            self.rules = system.rules[::-1]

    assert engine_failures(RewriteEngine, case(join(z_, z_, z_, z_), "repetition")) == []
    [(_, expected, result)] = engine_failures(Reversed, case(join(z_, z_, z_, z_), "repetition"))
    assert (expected, result) == (scale(4, z_), scale(2, scale(2, z_)))


def test_rewrite_absorbs_each_argument_that_has_a_value():
    [(_, expected, result)] = engine_failures(RewriteEngine, case(meet(inverse(z_), x_, 1), "absorbing"))
    assert (expected, result) == (meet(1, x_, inverse(z_)), meet(1, inverse(z_)))


def imported(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module.split(".")[0]


@pytest.mark.parametrize("package", ["exprcore", "exprcore_logic", "exprcore_numbers", "exprcore_matrices"])
def test_no_package_shipped_in_the_wheel_imports_the_engines_or_what_they_wrap(package):
    for path in (ROOT / package).rglob("*.py"):
        assert not {"engines", "maude", "wolframclient"} & set(imported(path)), path


@pytest.mark.parametrize("module", ["engines.system", "engines.conformance"])
def test_the_examples_in_the_docstrings(module):
    result = doctest.testmod(importlib.import_module(module), optionflags=doctest.ELLIPSIS)
    assert result.failed == 0 and result.attempted > 0


def test_a_head_outside_the_system_is_one_the_engine_does_not_know():
    meet, inverse, x_ = abstract("Meet", "Inverse", "x")
    assert reduced(Recording, meet(inverse(x_), 1), outside=(inverse,)) == meet(1, inverse(x_))
    assert inverse not in Recording.systems[-1].functions
