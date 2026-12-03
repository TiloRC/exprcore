import multiprocessing
import os
import random
import subprocess
import sys
import time
import timeit

import pytest

pytest.importorskip("wolframclient")

from engines.mathematica_engine import MathematicaEngine, _evaluate, _sessions, kernel_path, stop_kernel

if kernel_path() is None:
    pytest.skip("no WolframKernel", allow_module_level=True)

from engines.conformance import abstract as _abstract
from engines.conformance import conformance_cases as _cases
from engines.conformance import DIVERGENT, engine_failures, random_expression
from engines.conformance import selection as _selection
from engines.system import _closed, system_of
from engines.tests.mutants import unseen_mutants
from exprcore.assumptions import declare_function, true
from exprcore.core import FunctionKind, Lambda, Many, declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore_logic import And, Or
from exprcore_numbers import Add, Mul, NumberKind

join, meet, scale, inverse, nonzero, Term, Count = _abstract("Join", "Meet", "Scale", "Inverse", "Nonzero", "Term", "Count")
x, y, z = Term("x"), Term("y"), Term("z")
_named = {F.name: F for F in _closed((join, meet, scale))}


class Mathematica(MathematicaEngine):
    native = {join: "Plus", meet: "GCD", scale: "Times", _named["CountPlus"]: "Plus", _named["CountTimes"]: "Times"}


def system(selection="all"):
    chosen = _selection(selection)
    functions = _closed((join, meet, scale, inverse))
    return system_of(*functions, **chosen)


def case(e, selection="all", ask=None):
    return [("case", e, ask, _selection(selection))]


def test_small_reductions():
    reduce = Mathematica(system()).reduce
    assert reduce(join(x, Term(0))) == x
    assert reduce(join(x, y, x, y)) in (join(scale(2, x), scale(2, y)), join(scale(2, y), scale(2, x)))
    assert reduce(meet(x, join(Term(1)), y)) == Term(1)
    assert reduce(scale(Count(2), scale(Count(3), x))) == scale(Count(6), x)
    assert reduce(scale(Count(2), Term(3))) == Term(6)


def test_a_variable_under_an_associative_function_binds_one_argument():
    assert set(Mathematica(system()).reduce(join(join(x, z), join(z, x))).args) == {scale(2, x), scale(2, z)}
    assert set(Mathematica(system("identity")).reduce(join(x, y, Term(0), z)).args) == {x, y, z}


def test_reduce_is_to_engine_reduce_term_from_engine():
    e = Mathematica(system())
    expression = join(x, x, meet(y, Term(0)), Term(2), Term(3))
    assert e.reduce(expression) == e.from_engine(e.reduce_term(e.to_engine(expression)))


def test_ask_is_called_from_python_between_rounds():
    e = Mathematica(system("absorbing"))
    asked = []

    def ask(condition):
        asked.append(condition)
        return condition == nonzero(z)

    assert (e.reduce(x), e.callback_seconds) == (x, 0)
    assert e.reduce(meet(inverse(z), Term(1))) == meet(inverse(z), Term(1))
    assert e.reduce(meet(inverse(z), Term(1)), ask) == Term(1)
    assert asked == [nonzero(z)] and e.callback_seconds > 0


def test_an_error_in_ask_is_raised_by_reduce():
    def ask(condition):
        raise ZeroDivisionError("ask")

    with pytest.raises(ZeroDivisionError, match="ask"):
        Mathematica(system("absorbing")).reduce(meet(inverse(z), Term(1)), ask)


def test_a_count_comes_back_as_a_count_and_a_term_as_a_term():
    e = Mathematica(system())
    assert e.from_engine(e.reduce_term(e.to_engine(Count(2)))).kind is Count
    assert e.reduce(join(Term(2), Term(0))).kind is Term


def test_each_system_has_its_own_context():
    expression = join(x, x, Term(0))
    assert Mathematica(system("ac")).reduce(expression) != Mathematica(system("all")).reduce(expression)


def test_close_removes_the_definitions_and_a_later_reduce_loads_them_again():
    e = Mathematica(system())
    e.close()
    assert e.reduce(join(x, Term(0))) == x


def test_an_evaluate_without_a_native_head_is_refused_and_one_with_it_runs():
    with pytest.raises(ValueError, match="cannot evaluate literals of Join: MathematicaEngine.native gives no"):
        MathematicaEngine(system_of(join, only_properties=["is_associative", "is_commutative"]))
    with pytest.raises(ValueError, match="cannot evaluate literals of Add"):
        Mathematica(system_of(Add))

    class Numbers(MathematicaEngine):
        native = {Add: "Plus", Mul: "Times"}

    n = NumberKind("n")
    assert Numbers(system_of(Add, Mul, without_properties=["repetition"])).reduce(Add(2, Mul(3, n, 4), 5)) in (Add(7, Mul(12, n)), Add(Mul(12, n), 7))


def test_an_application_of_no_arguments_or_one_reduces_as_normalise_reduces_it():
    class Numbers(MathematicaEngine):
        native = {Add: "Plus", Mul: "Times"}

    n = NumberKind("n")
    cases = [(Mathematica, system(), [join(), meet(), join(x), meet(x)]), (Numbers, system_of(Add, Mul, without_properties=["repetition"]), [Add(), Mul(), Add(n), Mul(n)])]
    if not system_of(And, Or).evaluators:
        cases.append((Mathematica, system_of(And, Or), [And(), Or(), And(Or())]))
    for engine, chosen, es in cases:
        loaded = engine(chosen)
        assert [loaded.system.in_order(loaded.reduce(e)) for e in es] == [normalise(e) for e in es]


def test_the_shim_does_not_import_the_conformance_functions():
    code = "import sys, engines.mathematica_engine; print('engines.conformance' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout == "False\n"


def test_a_variadic_function_that_is_commutative_only_is_evaluated_where_all_its_arguments_are_literals():
    engine = Mathematica(system_of(join, only_properties=["is_commutative"]))
    for e in (join(Term(2), Term(1), join(Term(3))), join(Term(1), Term(2), x), join()):
        assert engine.system.in_order(engine.reduce(e)) == normalise(e, only_properties=["is_commutative"])


def test_an_argument_under_a_foreign_or_symbol_head_is_erased_only_where_it_has_a_value():
    H = declare_function("MathematicaRevPartial", Term("t"), returns=Term, domain=nonzero(Term("t")))
    g = FunctionKind((Term,), Term)("g")
    engine = Mathematica(system_of(join, meet, scale, *_named.values()))
    for e in (meet(H(x), Term(1)), meet(g(z), Term(1)), meet(H(Term(0)), Term(1)), join(meet(H(x), Term(1)), x), meet(x, Term(1))):
        for ask in (None, lambda condition: condition == nonzero(x)):
            assert engine.system.in_order(engine.reduce(e, ask)) == normalise(e, ask)
    assert engine.reduce(meet(H(x), Term(1)), lambda condition: condition == nonzero(x)) == Term(1)


def test_a_lambda_is_a_constant_whose_body_is_not_rewritten():
    e = Lambda((x,), meet(inverse(x), Term(1)))
    assert Mathematica(system()).reduce(e, lambda condition: condition == nonzero(x)) == e
    assert Mathematica(system()).reduce(Lambda((x,), join(x, Term(0)))) == Lambda((x,), join(x, Term(0)))
    assert Mathematica(system()).reduce(join(Lambda((x,), join(x, Term(0)))(y), Term(0))) == Lambda((x,), join(x, Term(0)))(y)


def test_a_reduction_that_asks_nothing_does_not_pay_for_update():
    e = Mathematica(system())
    e.reduce(x)
    update = min(timeit.repeat(lambda: _evaluate("Update[]"), number=5, repeat=5))
    assert min(timeit.repeat(lambda: e.reduce(x), number=5, repeat=5)) < update / 2


def test_a_wide_meet_without_a_match_does_not_try_every_subsequence():
    e = meet(*[x, y, z, inverse(x), inverse(y), inverse(z), Term(2)] * 4)
    assert engine_failures(Mathematica, case(e, "absorbing")) == []


def test_the_more_specific_rule_is_tried_first_so_copies_add_up():
    assert Mathematica(system("repetition")).reduce(join(z, z, z, z)) == scale(Count(4), z)


def test_the_absorbing_rule_absorbs_each_argument_that_has_a_value():
    [(_, expected, result)] = engine_failures(Mathematica, case(meet(inverse(z), x, Term(1)), "absorbing"))
    assert (expected, result) == (meet(Term(1), x, inverse(z)), meet(Term(1), inverse(z)))


def test_the_engine_disagrees_with_normalise_only_where_an_absorbing_rule_meets_an_argument_without_a_value():
    assert engine_failures(Mathematica) == []
    divergent = list(_cases(divergent=True))
    assert [name for name, *_ in engine_failures(Mathematica, divergent)] == [divergent[i][0] for i in DIVERGENT]
    assert engine_failures(Mathematica, [(n, e, a, {"without_properties": ["absorbing_element"]}) for n, e, a, _ in _cases()]) == []


def test_each_mutant_fails_a_chosen_case():
    assert unseen_mutants(Mathematica) == ["integers wrap at 2**63"]


def _reduce_in_child(connection):
    connection.send((os.getpid(), repr(Mathematica(system()).reduce(join(x, x, Term(0))))))
    connection.close()


@pytest.mark.filterwarnings("ignore:This process")
def test_a_forked_process_starts_a_kernel_of_its_own():
    assert Mathematica(system()).reduce(join(x, Term(0))) == x
    ours, theirs = multiprocessing.Pipe(duplex=False)
    child = multiprocessing.get_context("fork").Process(target=_reduce_in_child, args=(theirs,))
    child.start()
    assert ours.poll(60)
    pid, result = ours.recv()
    child.join(30)
    assert (pid != os.getpid(), result, child.exitcode) == (True, repr(scale(Count(2), x)), 0)
    assert Mathematica(system()).reduce(join(y, Term(0))) == y


def test_a_kernel_started_after_stop_kernel_gets_the_definitions():
    e = Mathematica(system())
    assert e.reduce(join(x, Term(0))) == x
    stop_kernel()
    assert e.reduce(join(x, Term(0))) == x


def test_an_associative_function_that_is_not_commutative_is_refused_where_it_has_rules_or_an_evaluate():
    with pytest.raises(ValueError, match="Join, associative but not commutative: the rules give one orientation only"):
        Mathematica(system_of(join, without_properties=["is_commutative"]))
    glue = declare_function("MathematicaGlue", Many(Term), returns=Term, domain=true)
    declare_properties(glue, is_associative=True)
    assert Mathematica(system_of(glue)).reduce(glue(x, glue(y, z), z)) == glue(x, y, z, z)


def test_functions_outside_the_system_are_told_apart_even_with_one_name():
    one = declare_function("MathematicaDup", Term("t"), returns=Term, domain=true)
    two = declare_function("MathematicaDup", Term("t"), Term("u"), returns=Term, domain=true)
    assert Mathematica(system()).reduce(two(one(x), join(y, Term(0)))) == two(one(x), y)


def test_heads_of_index_and_name_do_not_run_together():
    t = Term("t")
    names = ["MmaHead0", "2MmaHead", *(f"MmaHead{i}" for i in range(2, 12)), "MmaHead"]
    functions = [declare_function(name, t, returns=Term, domain=true) for name in names]
    e = functions[1](functions[12](x))
    assert Mathematica(system_of(*functions)).reduce(e) == e


def test_a_literal_that_is_not_an_int_goes_through_the_table():
    Decimal = declare_kind("MathematicaDecimal", literals=float)
    half = declare_function("MathematicaHalf", Decimal("d"), returns=Term, domain=true)
    assert Mathematica(system()).reduce(join(half(Decimal(0.5)), Term(0))) == half(Decimal(0.5))


def test_a_chain_deeper_than_the_kernel_parser_reads_is_reduced():
    e = random_expression(random.Random("chain 1000 few 0"), 1000, "chain", _abstract(*(f"s{i}" for i in range(3))))
    assert engine_failures(Mathematica, case(e, "all")) == []


@pytest.mark.parametrize("selection", ["absorbing", "idempotent", "repetition", "all"])
@pytest.mark.parametrize("head", [join, meet])
@pytest.mark.parametrize("n", [3, 30])
def test_a_meet_or_join_four_times_as_wide_takes_less_than_eight_times_as_long(selection, head, n):
    symbols, rng = _abstract(*(f"s{i}" for i in range(n))), random.Random(f"{selection} {head} {n}")
    narrow, wide = (head(*(rng.choice(symbols) if rng.random() < 0.8 else Term(rng.randrange(4)) for _ in range(k))) for k in (400, 1600))
    engine = Mathematica(system(selection))
    assert all(engine.system.in_order(engine.reduce(e)) == normalise(e, **_selection(selection)) for e in (narrow, wide))
    seconds = [min(timeit.repeat(lambda: engine.reduce(e), number=1, repeat=3)) for e in (narrow, wide)]
    assert seconds[1] < 8 * seconds[0]


@pytest.mark.filterwarnings("ignore:This process")
def test_a_child_that_leaves_by_os_exit_takes_its_kernel_along():
    Mathematica(system()).reduce(join(x, Term(0)))
    reading, writing = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            Mathematica(system()).reduce(join(y, Term(0)))
            os.write(writing, str(_sessions[os.getpid()].kernel_controller.kernel_proc.pid).encode())
        finally:
            os._exit(0)
    os.close(writing)
    kernel = int(os.read(reading, 100) or 0)
    os.waitpid(pid, 0)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and _running(kernel):
        time.sleep(0.1)
    assert kernel and not _running(kernel)


def _running(pid):
    try:
        with open(f"/proc/{pid}/stat") as stat:
            return stat.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False
