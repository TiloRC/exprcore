import contextvars
import subprocess
import sys
import unittest.mock

import pytest

from exprcore_numbers import (
    BoolKind, Many, Mul, Ne, NumberKind, Symbol, declare_function, declare_kind, log, set_operator, sin,
)
from exprcore.logic import true
from exprcore.normalising import normalise
from exprcore.properties import declare_properties, declare_property
from exprcore.property_steps import step
from exprcore.rewriting import rewrite
from exprcore.rules import rule, unordered

x, y, z, a, b = (NumberKind(name) for name in "xyzab")


def numbers(name):
    return declare_function(name, Many(NumberKind), returns=NumberKind, domain=true)


def with_steps(name, **steps):
    for property_name, function in steps.items():
        declare_property(property_name)
        step(property_name)(function)
    F = numbers(name)
    declare_properties(F, is_associative=True, **dict.fromkeys(steps, True))
    return F


def test_a_rule_whose_condition_is_true_applies():
    assert rewrite(sin(x), [rule(sin(a), a, when=true)]) == x


def test_steps_that_undo_each_other_in_one_round_end():
    F = with_steps(
        "CleanRoomSwapping",
        is_clean_room_swapping=lambda head, args: [y, x] if list(args) == [x, y] else args,
        is_clean_room_swapping_back=lambda head, args: [x, y] if list(args) == [y, x] else args,
    )
    assert normalise(F(x, y)) in (F(x, y), F(y, x))


def test_a_step_that_returns_a_tuple_changes_nothing_when_the_arguments_are_the_same():
    F = with_steps(
        "CleanRoomTupled",
        is_clean_room_tupled=lambda head, args: tuple(args),
        is_clean_room_listed=lambda head, args: list(args),
    )
    assert normalise(F(x, y)) == F(x, y)


def test_is_property_and_apply_property_steps_can_be_imported():
    from exprcore.properties import is_property
    from exprcore.property_steps import apply_property_steps

    assert is_property("identity_element") and not is_property("clean_room_undeclared")
    assert apply_property_steps(Mul, [y, x, NumberKind(1)], lambda arg: True) == Mul(x, y)


def test_a_reflected_operator_may_return_its_first_argument():
    Point = declare_kind("CleanRoomPoint", literals=int)
    set_operator(Point, "+", lambda left, right: left)
    assert 3 + Point("P") == Point(3)


def test_a_subclass_of_str_cannot_be_a_literal_type():
    class Name(str):
        pass

    with pytest.raises(ValueError):
        declare_kind("CleanRoomNamed", literals=Name)


def test_properties_equal_themselves():
    assert Mul.properties == Mul.properties


def test_a_function_of_no_arguments_cannot_be_unordered():
    with pytest.raises(ValueError):
        unordered(declare_function("CleanRoomNullary", returns=NumberKind, domain=true))


def test_an_object_that_equals_everything_equals_an_expression():
    assert x == unittest.mock.ANY and not x != unittest.mock.ANY


allowed = contextvars.ContextVar("clean_room_allowed", default=False)


def test_known_sees_the_context_variables_of_its_caller_in_a_deep_expression():
    e, expected = Mul(0, log(y)), NumberKind(0)
    for _ in range(400):
        e, expected = sin(e), sin(expected)
    token = allowed.set(True)
    try:
        assert normalise(e, lambda condition: allowed.get()) == normalise(expected)
    finally:
        allowed.reset(token)


def test_a_parameter_name_that_starts_with_the_replacement_character():
    name = "\ufffdx"
    f = declare_function("CleanRoomReplaced", NumberKind(name), returns=NumberKind, domain=true)
    assert f.names == (name,) and getattr(f(y), name) == y


def test_a_rule_cannot_put_an_application_where_a_symbol_is_expected():
    of_symbol = declare_function("CleanRoomOfSymbol", Symbol(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(TypeError):
        rewrite(sin(log(x)), [rule(sin(a), of_symbol(a))])


def test_an_application_whose_domain_holds_once_its_argument_is_put_in_can_be_erased():
    p = BoolKind("p")
    f = declare_function("CleanRoomWhenP", p, returns=NumberKind, domain=p)
    g = declare_function("CleanRoomSecond", NumberKind, NumberKind, returns=NumberKind, domain=true)
    assert rewrite(g(f(true), y), [rule(g(a, b), b)], known=lambda condition: False) == y


def test_the_properties_of_a_function_can_be_put_in_a_set():
    assert len({Mul.properties, Mul.properties}) == 1


def test_a_step_that_gives_an_argument_of_another_kind_is_refused():
    declare_property("is_clean_room_other_kind")
    step("is_clean_room_other_kind")(lambda head, args: [BoolKind("q")])
    B = declare_function("CleanRoomOtherKind", NumberKind, NumberKind, returns=NumberKind, domain=true)
    declare_properties(B, is_clean_room_other_kind=True)
    with pytest.raises(TypeError):
        normalise(sin(B(x, y)))


def test_a_partial_match_that_changes_nothing_leaves_nested_arguments_alone():
    e = Mul(Mul(x), y)
    assert rewrite(e, [rule(Mul(a), a, when=Ne(a, 0))], known=lambda condition: condition == Ne(y, 0) or None) == e


def test_a_partial_match_whose_result_flattens_to_the_same_node_changes_nothing():
    e = Mul(log(2), Mul(x))
    assert rewrite(e, [rule(Mul(a), Mul(3))], known=lambda condition: False) == Mul(log(2), Mul(3))


@pytest.mark.skipif(sys.platform == "win32", reason="no SIGALRM")
def test_a_signal_handler_can_stop_a_rewrite_that_never_ends():
    program = (
        "import signal\n"
        "from exprcore_numbers import Add, Many, Mul, NumberKind, declare_function, sin\n"
        "from exprcore.logic import true\n"
        "from exprcore.properties import declare_properties\n"
        "from exprcore.rewriting import rewrite\n"
        "from exprcore.rules import rule\n"
        "a = NumberKind('a')\n"
        "F = declare_function('F', Many(NumberKind), returns=NumberKind, domain=true)\n"
        "declare_properties(F, is_associative=True, is_commutative=True)\n"
        "rules = [rule(Add(a), 0), rule(Mul(a), Add(sin(a), F(a, a)))]\n"
        "def stop(*args):\n"
        "    raise KeyboardInterrupt\n"
        "signal.signal(signal.SIGALRM, stop)\n"
        "signal.setitimer(signal.ITIMER_REAL, 0.5)\n"
        "try:\n"
        "    rewrite(Mul(NumberKind('z'), 1), rules, known=lambda condition: True)\n"
        "except KeyboardInterrupt:\n"
        "    print('stopped')\n"
    )
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout) == (0, "stopped\n"), result.stderr
