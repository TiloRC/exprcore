import multiprocessing
import os
import random
import time

import pytest

pytest.importorskip("wolframclient")

from engines.mathematica_engine import MathematicaEngine, _sessions, kernel_path, stop_kernel

if kernel_path() is None:
    pytest.skip("no WolframKernel", allow_module_level=True)

from engines.conformance import abstract as _abstract
from engines.conformance import conformance_cases as _cases
from engines.conformance import engine_failures, random_expression
from engines.conformance import selection as _selection
from engines.system import _closed, system_of
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties
from exprcore.rewriting import rewrite
from exprcore_numbers import Add

join, meet, scale, inverse, nonzero, Term, Count = _abstract("Join", "Meet", "Scale", "Inverse", "Nonzero", "Term", "Count")
x, y, z = Term("x"), Term("y"), Term("z")


def system(selection="all"):
    chosen = _selection(selection)
    functions = _closed((join, meet, scale, inverse))
    return system_of(*functions, **chosen)


def case(e, selection="all", ask=None):
    return [("case", e, ask, _selection(selection))]


def test_small_reductions():
    reduce = MathematicaEngine(system()).reduce
    assert reduce(join(x, Term(0))) == x
    assert reduce(join(x, y, x, y)) in (join(scale(2, x), scale(2, y)), join(scale(2, y), scale(2, x)))
    assert reduce(meet(x, join(Term(1)), y)) == Term(1)
    assert reduce(scale(Count(2), scale(Count(3), x))) == scale(Count(6), x)
    assert reduce(scale(Count(2), Term(3))) == Term(6)


def test_a_variable_under_an_associative_function_binds_one_argument():
    assert set(MathematicaEngine(system()).reduce(join(join(x, z), join(z, x))).args) == {scale(2, x), scale(2, z)}
    assert set(MathematicaEngine(system("identity")).reduce(join(x, y, Term(0), z)).args) == {x, y, z}


def test_reduce_is_to_engine_reduce_term_from_engine():
    e = MathematicaEngine(system())
    expression = join(x, x, meet(y, Term(0)), Term(2), Term(3))
    assert e.reduce(expression) == e.from_engine(e.reduce_term(e.to_engine(expression)))


def test_reduce_many_is_reduce_of_each():
    e = MathematicaEngine(system())
    expressions = [join(z, z, z), meet(inverse(z), x, Term(1)), scale(Count(2), join(x, Term(0))), x]
    ask = lambda condition: True
    assert e.reduce_many(expressions, ask) == [e.reduce(one, ask) for one in expressions]
    assert e.reduce_many([]) == []


def test_ask_is_called_from_python_between_rounds():
    e = MathematicaEngine(system("absorbing"))
    asked = []

    def ask(condition):
        asked.append(condition)
        return condition == nonzero(z)

    assert e.reduce(meet(inverse(z), Term(1))) == meet(inverse(z), Term(1))
    assert e.reduce(meet(inverse(z), Term(1)), ask) == Term(1)
    assert asked == [nonzero(z)]


def test_an_error_in_ask_is_raised_by_reduce():
    def ask(condition):
        raise ZeroDivisionError("ask")

    with pytest.raises(ZeroDivisionError, match="ask"):
        MathematicaEngine(system("absorbing")).reduce(meet(inverse(z), Term(1)), ask)


def test_a_count_comes_back_as_a_count_and_a_term_as_a_term():
    e = MathematicaEngine(system())
    assert e.from_engine(e.reduce_term(e.to_engine(Count(2)))).kind is Count
    assert e.reduce(join(Term(2), Term(0))).kind is Term


def test_each_system_has_its_own_context():
    expression = join(x, x, Term(0))
    assert MathematicaEngine(system("ac")).reduce(expression) != MathematicaEngine(system("all")).reduce(expression)


def test_close_removes_the_definitions_and_a_later_reduce_loads_them_again():
    e = MathematicaEngine(system())
    e.close()
    assert e.reduce(join(x, Term(0))) == x
    e.round_trip()


def test_an_evaluate_without_a_translation_is_refused():
    with pytest.raises(ValueError, match="cannot evaluate literals of Add"):
        MathematicaEngine(system_of(Add))


def test_a_wide_meet_without_a_match_does_not_try_every_subsequence():
    e = meet(*[x, y, z, inverse(x), inverse(y), inverse(z), Term(2)] * 4)
    assert engine_failures(MathematicaEngine, case(e, "absorbing")) == []


def test_the_more_specific_rule_is_tried_first_so_copies_add_up():
    e = join(z, z, z, z)
    assert rewrite(e, system("repetition").rules) == scale(2, scale(2, z))
    assert MathematicaEngine(system("repetition")).reduce(e) == scale(Count(4), z)


def test_the_absorbing_rule_absorbs_each_argument_that_has_a_value():
    [(_, expected, result)] = engine_failures(MathematicaEngine, case(meet(inverse(z), x, Term(1)), "absorbing"))
    assert (expected, result) == (meet(Term(1), x, inverse(z)), meet(Term(1), inverse(z)))


def test_the_engine_disagrees_with_normalise_only_where_an_absorbing_rule_meets_an_argument_without_a_value():
    failures = engine_failures(MathematicaEngine)
    assert len(failures) == 7
    assert all(name.startswith(("absorbing,", "all,")) and "Inverse" in name for name, *_ in failures)
    assert engine_failures(MathematicaEngine, [(n, e, a, {"without_properties": ["absorbing_element"]}) for n, e, a, _ in _cases()]) == []


def _reduce_in_child(connection):
    connection.send((os.getpid(), repr(MathematicaEngine(system()).reduce(join(x, x, Term(0))))))
    connection.close()


@pytest.mark.filterwarnings("ignore:This process")
def test_a_forked_process_starts_a_kernel_of_its_own():
    assert MathematicaEngine(system()).reduce(join(x, Term(0))) == x
    ours, theirs = multiprocessing.Pipe(duplex=False)
    child = multiprocessing.get_context("fork").Process(target=_reduce_in_child, args=(theirs,))
    child.start()
    assert ours.poll(60)
    pid, result = ours.recv()
    child.join(30)
    assert (pid != os.getpid(), result, child.exitcode) == (True, repr(scale(Count(2), x)), 0)
    assert MathematicaEngine(system()).reduce(join(y, Term(0))) == y


def test_a_kernel_started_after_stop_kernel_gets_the_definitions():
    e = MathematicaEngine(system())
    assert e.reduce(join(x, Term(0))) == x
    stop_kernel()
    assert e.reduce(join(x, Term(0))) == x


def test_an_associative_function_that_is_not_commutative_is_refused_where_it_has_rules_or_an_evaluate():
    with pytest.raises(ValueError, match="Join, associative but not commutative: the rules give one orientation only"):
        MathematicaEngine(system_of(join, without_properties=["is_commutative"]))
    glue = declare_function("MathematicaGlue", Many(Term), returns=Term, domain=true)
    declare_properties(glue, is_associative=True)
    assert MathematicaEngine(system_of(glue)).reduce(glue(x, glue(y, z), z)) == glue(x, y, z, z)


def test_functions_outside_the_system_are_told_apart_even_with_one_name():
    one = declare_function("MathematicaDup", Term("t"), returns=Term, domain=true)
    two = declare_function("MathematicaDup", Term("t"), Term("u"), returns=Term, domain=true)
    assert MathematicaEngine(system()).reduce(two(one(x), join(y, Term(0)))) == two(one(x), y)


def test_heads_of_index_and_name_do_not_run_together():
    t = Term("t")
    names = ["MmaHead0", "2MmaHead", *(f"MmaHead{i}" for i in range(2, 12)), "MmaHead"]
    functions = [declare_function(name, t, returns=Term, domain=true) for name in names]
    e = functions[1](functions[12](x))
    assert MathematicaEngine(system_of(*functions)).reduce(e) == e


def test_a_literal_that_is_not_an_int_goes_through_the_table():
    Decimal = declare_kind("MathematicaDecimal", literals=float)
    half = declare_function("MathematicaHalf", Decimal("d"), returns=Term, domain=true)
    assert MathematicaEngine(system()).reduce(join(half(Decimal(0.5)), Term(0))) == half(Decimal(0.5))


def test_a_chain_deeper_than_the_kernel_parser_reads_is_reduced():
    e = random_expression(random.Random("chain 1000 few 0"), 1000, "chain", _abstract(*(f"s{i}" for i in range(3))))
    assert engine_failures(MathematicaEngine, case(e, "all")) == []


@pytest.mark.parametrize("selection", ["absorbing", "idempotent", "repetition", "all"])
def test_a_meet_or_join_of_a_thousand_arguments_takes_linear_matching(selection):
    symbols = _abstract(*(f"s{i}" for i in range(30)))
    es = [random_expression(random.Random(f"wide 1000 {density} 0"), 1000, "wide", symbols[:n]) for density, n in (("few", 3), ("many", 30))]
    start = time.perf_counter()
    assert engine_failures(MathematicaEngine, [c for e in es for c in case(e, selection)]) == []
    assert time.perf_counter() - start < 20


@pytest.mark.filterwarnings("ignore:This process")
def test_a_child_that_leaves_by_os_exit_takes_its_kernel_along():
    MathematicaEngine(system()).reduce(join(x, Term(0)))
    reading, writing = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            MathematicaEngine(system()).reduce(join(y, Term(0)))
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
    except FileNotFoundError:
        return False
