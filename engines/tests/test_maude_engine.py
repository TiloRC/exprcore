import pytest

maude = pytest.importorskip("maude")

from engines.maude_engine import MaudeEngine
from engines.conformance import abstract as _abstract
from engines.conformance import conformance_cases as _cases
from engines.conformance import engine_failures
from engines.conformance import selection as _selection
from engines.system import functions_for, reduced, system_of
from engines.tests.mutants import _with, unseen_mutants
from exprcore.assumptions import declare_function, true
from exprcore.core import FunctionKind, Lambda, Many, declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, Rational, log

join, meet, scale, inverse, nonzero, Term, x, y, z = _abstract("Join", "Meet", "Scale", "Inverse", "Nonzero", "Term", "x", "y", "z")


def case(e, selection="all", ask=None):
    return [("case", e, ask, _selection(selection))]


def engine(selection="all"):
    return MaudeEngine(system_of(join, meet, scale, inverse, plus, times, **_selection(selection)))


def _count_functions():
    rules = {r.name: r for r in system_of(join, scale).rules}
    return rules["join_copy_and_copies"].replacement.args[0].head, rules["scale_applied_twice"].replacement.args[0].head


plus, times = _count_functions()


class Native(MaudeEngine):
    native = {join: "{0} + {1}", meet: "gcd({0}, {1})", scale: "{0} * {1}", plus: "{0} + {1}", times: "{0} * {1}"}


def test_maude_disagrees_on_seven_cases_where_an_absorbing_rule_meets_an_argument_without_a_value():
    failures = engine_failures(MaudeEngine)
    assert len(failures) == 7
    assert all(name.startswith(("absorbing,", "all,")) and "Inverse" in name for name, *_ in failures)
    assert engine_failures(MaudeEngine, [(n, e, a, {"without_properties": ["absorbing_element"]}) for n, e, a, _ in _cases()]) == []


def test_each_mutant_of_maude_fails_a_chosen_case():
    assert unseen_mutants(MaudeEngine) == []


def test_the_absorbing_rule_absorbs_each_argument_that_has_a_value():
    [(_, expected, result)] = engine_failures(MaudeEngine, case(meet(inverse(z), x, 1), "absorbing"))
    assert (expected, result) == (meet(1, x, inverse(z)), meet(1, inverse(z)))


def test_the_native_evaluators_agree_where_the_hooks_agree():
    assert [name for name, *_ in engine_failures(Native)] == [name for name, *_ in engine_failures(MaudeEngine)]


@pytest.mark.parametrize("e, selection, ask", [
    (meet(meet(meet(x, z)), x), "idempotent", None),
    (join(join(x, z), join(z, x)), "all", lambda condition: condition == nonzero(x)),
    (join(z, z, z, z), "repetition", None),
    (join(x, 2, y, 3), "ac", None),
    (meet(inverse(z), 1), "absorbing", lambda condition: condition == nonzero(z)),
])
def test_maude_agrees(e, selection, ask):
    assert engine_failures(MaudeEngine, case(e, selection, ask)) == []


def test_a_variable_under_an_associative_function_binds_one_argument():
    e = join(join(x, z), join(z, x))
    assert engine().reduce(e) == join(scale(2, x), scale(2, z))


def test_ask_is_per_call():
    reducing = engine("absorbing")
    e = meet(inverse(z), 1)
    assert reducing.reduce(e, lambda condition: condition == nonzero(z)) == Term(1)
    assert set(reducing.reduce(e).args) == {inverse(z), Term(1)}
    assert reducing.reduce(e, lambda condition: True) == Term(1)


def test_an_error_in_ask_is_raised_by_reduce():
    def ask(condition):
        raise ZeroDivisionError("ask")

    with pytest.raises(ZeroDivisionError, match="ask"):
        engine("absorbing").reduce(meet(inverse(z), 1), ask)


def test_literals_are_evaluated_and_a_literal_pattern_matches_only_its_literal():
    reducing = engine()
    assert reducing.reduce(scale(2, Term(5))) == Term(10)
    assert reducing.reduce(join()) == Term(0)
    assert set(reducing.reduce(join(x, 2, 3)).args) == {x, Term(5)}
    assert set(reducing.reduce(meet(x, 2)).args) == {x, Term(2)}
    assert reducing.reduce(meet(x, 1)) == Term(1)


def test_reduce_is_the_three_steps_and_leaves_the_term_unchanged():
    reducing = engine()
    e = join(x, x, 0, scale(2, scale(3, y)))
    term = reducing.to_engine(e)
    before = str(term)
    reduced = reducing.reduce_term(term)
    assert str(term) == before != str(reduced)
    assert reducing.from_engine(reduced) == reducing.reduce(e)
    assert set(reducing.reduce(e).args) == {scale(2, x), scale(6, y)}


def test_terms_kept_by_the_engine_survive_many_reductions():
    reducing = engine()
    for _ in range(2000):
        reducing.reduce(join(x, 2, 3), lambda condition: True)
        reducing.reduce(meet(inverse(z), 1), lambda condition: True)
    assert str(reducing.to_engine(Term(5))) == str(reducing.reduce_term(reducing.to_engine(join(2, 3))))


def test_an_expression_of_a_kind_outside_the_system_is_left_alone():
    n = NumberKind("n")
    assert engine().reduce(n) == n
    assert engine().reduce(inverse(z)) == inverse(z)


def test_an_associative_function_without_rules_or_evaluate_may_leave_out_commutative():
    glue = declare_function("MaudeGlue", Many(Term), returns=Term, domain=true)
    declare_properties(glue, is_associative=True)
    assert MaudeEngine(system_of(glue)).reduce(glue(y, glue(x, z), x)) == glue(y, x, z, x)


@pytest.mark.parametrize("selection, said", [
    ({"only_properties": ["is_commutative"]}, "commutative but not associative"),
    ({"only_properties": ["is_associative", "identity_element"]}, "Join, associative but not commutative: the rules give one orientation only"),
    ({"without_properties": ["is_commutative"]}, "associative but not commutative"),
])
def test_what_maude_cannot_run_is_refused(selection, said):
    with pytest.raises(ValueError, match=said):
        MaudeEngine(system_of(join, **selection))


@pytest.mark.parametrize("e, ask", [
    (Add(NumberKind("y"), Mul(NumberKind("x"), 1), 0), None),
    (log(NumberKind("x")) * 0, None),
    (log(NumberKind("x")) * 0, lambda condition: condition == Ne(NumberKind("x"), 0)),
    (Add(NumberKind("x"), Mul(Rational(1, 2), NumberKind("x")), Rational(1, 3), Rational(1, 7)), None),
    (Pow(Pow(NumberKind("x"), 2), 3), None),
    (Mul(NumberKind("x"), NumberKind("x"), Pow(NumberKind("x"), -1)), None),
])
def test_numbers(e, ask):
    assert reduced(MaudeEngine, e, ask) == normalise(e, ask)


def test_a_rule_cannot_say_that_a_count_is_a_literal_and_maude_evaluates_literals_as_it_goes():
    x = NumberKind("x")
    e = Add(x, Mul(2, x), 3)
    assert (normalise(e), reduced(MaudeEngine, e)) == (Add(3, Mul(3, x)), Mul(3, Add(1, x)))


def test_integers_beyond_64_bits():
    x = NumberKind("x")
    for e in (Add(x, 2**70, 2**70), Mul(x, 2**70, 2**70)):
        assert reduced(MaudeEngine, e) == normalise(e)
    assert set(engine().reduce(join(Term(2**63), z)).args) == {Term(2**63), z}


def test_an_evaluator_may_return_a_constant():
    from exprcore_logic import And, Or
    from exprcore.assumptions import BoolKind
    p = BoolKind("p")
    for e in (And(Ne(2, 0), p), Or(Ne(2, 2), p)):
        assert reduced(MaudeEngine, e) == normalise(e) == p


def test_a_symbol_headed_application_is_reduced_inside_and_blocks_an_unconditional_erasing_rule():
    from exprcore.core import FunctionKind
    x = NumberKind("x")
    f, g = FunctionKind((NumberKind,), NumberKind)("f"), FunctionKind((Term,), Term)("g")
    assert reduced(MaudeEngine, f(Add(x, 0))) == f(x)
    total = MaudeEngine(system_of(meet))
    assert total.reduce(meet(z, 1)) == Term(1)
    assert set(total.reduce(meet(g(z), 1)).args) == {g(z), Term(1)}


def test_an_error_in_a_hook_survives_a_nested_reduction():
    def ask(condition):
        reduced(MaudeEngine, meet(inverse(x), 1), lambda c: False)
        raise ZeroDivisionError("ask")

    with pytest.raises(ZeroDivisionError):
        reduced(MaudeEngine, meet(inverse(z), inverse(x), 1), ask)


def test_a_function_without_properties_is_a_free_constructor():
    assert MaudeEngine(system_of(join)).reduce(join(x, x, 0)) == scale(2, x)
    e = join(x, 0, 0)
    bare = {"without_properties": [(name, join) for name in ("is_associative", "is_commutative", "identity_element", "repetition")]}
    assert reduced(MaudeEngine, e, **bare) == normalise(e, **bare)


def test_a_kind_of_a_family_is_refused():
    from exprcore_matrices import Determinant
    with pytest.raises(ValueError, match="a kind of a family is not a sort"):
        MaudeEngine(system_of(Determinant))


def test_a_wide_input_is_one_application_and_a_deep_one_is_refused_before_maude_overflows():
    import subprocess
    import sys
    wide = "from engines.tests.test_maude_engine import *; print(len(engine().reduce(join(*(Term(f'w{i}') for i in range(20000)))).args))"
    assert subprocess.run([sys.executable, "-c", wide], capture_output=True, text=True).stdout == "20000\n"
    deep = x
    for i in range(MaudeEngine.deepest):
        deep = inverse(deep)
    assert engine().reduce(deep) == deep
    with pytest.raises(ValueError, match="deeper than 2000"):
        engine().reduce(inverse(deep))
    wide = declare_function("MaudeWide", Many(Term), returns=Term, domain=true)
    with pytest.raises(ValueError, match="each argument of a foreign or free function adds a level"):
        engine().reduce(wide(*[x] * 2001))


def test_nothing_under_a_lambda_is_rewritten():
    body = meet(inverse(x), 1)
    assert engine().reduce(Lambda((x,), body), lambda condition: condition == nonzero(x)) == Lambda((x,), body)
    assert engine().reduce(join(Lambda((x,), join(x, 0))(join(y, 0)), 0)) == Lambda((x,), join(x, 0))(y)
    assert reduced(MaudeEngine, Lambda((x,), join(x, 0))) == Lambda((x,), join(x, 0))


def test_an_argument_of_a_foreign_or_symbol_head_is_not_erased():
    t = Term("t")
    partial = declare_function("MaudePartial", t, returns=Term, domain=nonzero(t))
    g = FunctionKind((Term,), Term)("g")
    reducing = MaudeEngine(system_of(*functions_for(join(x, x)), meet))
    for e in (meet(partial(x), 1), meet(g(z), 1), join(meet(partial(x), 1), x)):
        assert reducing.system.in_order(reducing.reduce(e)) == normalise(e)


def test_callback_seconds_is_the_time_in_python_hooks():
    reducing = engine("absorbing")
    assert reducing.callback_seconds == 0.0
    reducing.reduce(meet(inverse(z), 1), lambda condition: True)
    assert reducing.callback_seconds > 0.0


def test_a_float_literal_comes_back_with_its_sign():
    K = declare_kind("MaudeFloat", literals=(int, float))
    plus = declare_function("MaudeFloatPlus", Many(K), returns=K, domain=true, evaluate=lambda *a: K(sum(v.value for v in a)))
    declare_properties(plus, is_associative=True, is_commutative=True, identity_element=0)
    k = K("k")
    for e in (plus(k, K(0.0)), plus(k, K(-0.0))):
        assert repr(reduced(MaudeEngine, e)) == repr(normalise(e))


def test_the_tables_of_an_engine_stay_bounded_and_a_dropped_engine_gives_its_module_to_the_next():
    import gc

    class Forgetful(MaudeEngine):
        remembered = 10

    reducing = Forgetful(system_of(join, meet))
    for i in range(50):
        w = Term(f"fresh{i}")
        assert reducing.reduce(join(w, w, 0)) == scale(2, w)
    assert len(reducing._atoms) <= reducing._kept + 13
    name = reducing._plain.name
    del reducing
    gc.collect()
    assert MaudeEngine(system_of(join, meet))._plain.name == name


def test_where_two_rules_match_maude_applies_the_first():
    s16, s23 = Term("s16"), Term("s23")
    e = join(join(s16, s16, 0), join(s23, s16, s16))
    system = system_of(*functions_for(e), **_selection("repetition"))
    two_copies_first = sorted(system.rules, key=lambda r: r.name != "join_two_copies")
    assert set(MaudeEngine(system).reduce(e).args) == {Term(0), s23, scale(4, s16)}
    assert set(MaudeEngine(_with(system, rules=tuple(two_copies_first))).reduce(e).args) == {Term(0), s23, scale(2, scale(2, s16))}


def test_a_term_made_before_reduce_cleared_the_table_is_refused():
    class Forgetful(MaudeEngine):
        remembered = 10

    reducing = Forgetful(system_of(join, meet))
    a, b = Term("keep_a"), Term("keep_b")
    term = reducing.to_engine(join(a, b, a))
    reduced_before = reducing.reduce_term(term)
    for i in range(20):
        reducing.reduce(join(Term(f"fresh{i}"), 0))
    with pytest.raises(ValueError, match="call to_engine again"):
        reducing.reduce_term(term)
    with pytest.raises(ValueError, match="call to_engine again"):
        reducing.from_engine(reduced_before)
    assert set(reducing.from_engine(reducing.reduce_term(reducing.to_engine(join(a, b, a)))).args) == {b, scale(2, a)}


def test_an_application_of_no_arguments_or_one_reduces_as_normalise_reduces_it():
    from exprcore.assumptions import BoolKind
    from exprcore_logic import And, Or
    p = BoolKind("p")
    for e in (And(), Or(), join(), meet(), Add(), Mul(), And(p), join(x), Add(NumberKind("x"))):
        assert reduced(MaudeEngine, e) == normalise(e), e
