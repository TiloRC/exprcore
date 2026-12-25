import pytest

from exprcore.core import Many, declare_function, declare_kind, declare_literal, literal_constant, symbol
from exprcore.essentials.booleans import BoolKind
from exprcore.evaluating import evaluate_literals, register_literal_evaluator

Hours = declare_kind("HoursOnAClock")
declare_literal(int, kind=Hours)
start = symbol("start", Hours)


def turn_the_clock(*hours):
    return Hours(sum(hour.value for hour in hours) % 12)


Then = declare_function("Then", Many(Hours), returns=Hours)
register_literal_evaluator(Then, turn_the_clock)


def test_evaluate_literals_works_for_a_kind_that_is_not_a_number():
    assert evaluate_literals(Then, [Hours(9), Hours(5)]) == Hours(2)


def test_an_existing_function_can_have_an_evaluator_registered_once():
    def tick(hour):
        return Hours(hour.value + 1)

    Tick = declare_function("Tick", start, returns=Hours)
    assert Tick.literal_evaluator is None
    assert evaluate_literals(Tick, [Hours(3)]) is None
    register_literal_evaluator(Tick, tick)
    assert Tick.literal_evaluator is tick
    with pytest.raises(ValueError, match=r"^an evaluator for Tick is already registered$"):
        register_literal_evaluator(Tick, lambda hour: None)
    assert Tick.literal_evaluator is tick
    assert evaluate_literals(Tick, [Hours(3)]) == Hours(4)


def test_building_an_application_does_not_call_the_evaluator():
    Hold = declare_function("Hold", start, returns=Hours)
    register_literal_evaluator(Hold, lambda hour: pytest.fail("called the evaluator"))
    assert Hold(literal_constant(Hours(3))).head is Hold


def test_evaluate_literals_refuses_a_symbol_among_the_arguments():
    with pytest.raises(TypeError, match=r"^evaluate_literals of Then expects a literal of HoursOnAClock, got start$"):
        evaluate_literals(Then, [Hours(9), start, Hours(5)])


def test_an_evaluation_that_returns_none_gives_none():
    Never = declare_function("Never", start, returns=Hours)
    register_literal_evaluator(Never, lambda hour: None)
    assert evaluate_literals(Never, [Hours(3)]) is None


def test_an_evaluation_that_returns_a_literal_of_another_kind_is_an_error():
    Wrong = declare_function("Wrong", start, returns=Hours)
    register_literal_evaluator(Wrong, lambda hour: BoolKind(True))
    message = r"^evaluate_literals of Wrong returned BoolKind\(True\), which is not a literal of HoursOnAClock$"
    with pytest.raises(TypeError, match=message):
        evaluate_literals(Wrong, [Hours(3)])


def test_an_evaluation_that_returns_a_literal_constant_is_an_error():
    Wrapped = declare_function("Wrapped", start, returns=Hours)
    register_literal_evaluator(Wrapped, lambda hour: literal_constant(hour))
    message = r"^evaluate_literals of Wrapped returned 3, which is not a literal of HoursOnAClock$"
    with pytest.raises(TypeError, match=message):
        evaluate_literals(Wrapped, [Hours(3)])


def test_register_literal_evaluator_requires_a_declared_function():
    with pytest.raises(TypeError, match=r"^register_literal_evaluator expects a declared function, got start$"):
        register_literal_evaluator(start, turn_the_clock)


def test_evaluate_literals_requires_a_declared_function():
    with pytest.raises(TypeError, match=r"^evaluate_literals expects a declared function, got start$"):
        evaluate_literals(start, [])


def test_the_evaluator_must_be_callable():
    Broken = declare_function("Broken", start, returns=Hours)
    with pytest.raises(TypeError, match=r"^the evaluator for Broken must be callable, got 3$"):
        register_literal_evaluator(Broken, 3)


@pytest.mark.parametrize("parameters, count, takes", [
    ((), 1, "0"),
    ((Hours,), 0, "1"),
    ((Hours, Hours), 1, "2"),
    ((Hours, Hours), 3, "2"),
    ((Hours, Many(Hours)), 0, "at least 1"),
    ((BoolKind, Hours, Many(Hours)), 1, "at least 2"),
])
@pytest.mark.parametrize("has_an_evaluator", [True, False])
def test_evaluate_literals_refuses_a_wrong_number_of_arguments(parameters, count, takes, has_an_evaluator):
    Counted = declare_function("Counted", *parameters, returns=Hours)
    if has_an_evaluator:
        register_literal_evaluator(Counted, lambda *args: pytest.fail("called the evaluator"))
    with pytest.raises(TypeError, match=rf"^evaluate_literals of Counted takes {takes} arguments, got {count}$"):
        evaluate_literals(Counted, [Hours(1)] * count)


def test_evaluate_literals_takes_any_number_of_arguments_for_the_run_after_the_fixed_ones():
    Shift = declare_function("Shift", BoolKind, Many(Hours), returns=Hours)
    register_literal_evaluator(Shift, lambda forward, *hours: Hours(len(hours)))
    for hours in ([], [Hours(1)], [Hours(1), Hours(2)]):
        assert evaluate_literals(Shift, [BoolKind(True), *hours]) == Hours(len(hours))
    for args, kind, got in [
        ([Hours(1)], "BoolKind", r"HoursOnAClock\(1\)"),
        ([BoolKind(True), Hours(1), BoolKind(True)], "HoursOnAClock", r"BoolKind\(True\)"),
    ]:
        with pytest.raises(TypeError, match=rf"^evaluate_literals of Shift expects a literal of {kind}, got {got}$"):
            evaluate_literals(Shift, args)
