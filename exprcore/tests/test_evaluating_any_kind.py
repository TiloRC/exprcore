import pytest

from exprcore.assumptions import (
    BoolKind, declare_function, declare_literal_evaluator, evaluate_literals, literal_evaluator, true,
)
from exprcore.core import Many, declare_kind, declare_literal, literal_constant, symbol

Hours = declare_kind("HoursOnAClock")
declare_literal(int, kind=Hours)
start = symbol("start", Hours)


def turn_the_clock(*hours):
    return Hours(sum(hour.value for hour in hours) % 12)


Then = declare_function("Then", Many(Hours), returns=Hours, domain=true)
declare_literal_evaluator(Then, turn_the_clock)


def test_evaluate_literals_works_for_a_kind_that_is_not_a_number():
    assert evaluate_literals(Then, [Hours(9), Hours(5)]) == Hours(2)


def test_an_existing_function_can_have_an_evaluator_declared_once():
    def tick(hour):
        return Hours(hour.value + 1)

    Tick = declare_function("Tick", start, returns=Hours, domain=true)
    assert literal_evaluator(Tick) is None
    assert evaluate_literals(Tick, [Hours(3)]) is None
    declare_literal_evaluator(Tick, tick)
    assert literal_evaluator(Tick) is tick
    with pytest.raises(ValueError, match=r"^an evaluator for Tick is already declared$"):
        declare_literal_evaluator(Tick, lambda hour: None)
    assert literal_evaluator(Tick) is tick
    assert evaluate_literals(Tick, [Hours(3)]) == Hours(4)


def test_building_an_application_does_not_call_the_evaluator():
    Hold = declare_function("Hold", start, returns=Hours, domain=true)
    declare_literal_evaluator(Hold, lambda hour: pytest.fail("called the evaluator"))
    assert Hold(literal_constant(Hours(3))).head is Hold


def test_evaluate_literals_refuses_a_symbol_among_the_arguments():
    with pytest.raises(TypeError, match=r"^evaluate_literals of Then expects a literal of HoursOnAClock, got start$"):
        evaluate_literals(Then, [Hours(9), start, Hours(5)])


def test_an_evaluation_that_returns_none_gives_none():
    Never = declare_function("Never", start, returns=Hours, domain=true)
    declare_literal_evaluator(Never, lambda hour: None)
    assert evaluate_literals(Never, [Hours(3)]) is None


def test_an_evaluation_that_returns_a_literal_of_another_kind_is_an_error():
    Wrong = declare_function("Wrong", start, returns=Hours, domain=true)
    declare_literal_evaluator(Wrong, lambda hour: BoolKind(True))
    message = r"^evaluate_literals of Wrong returned BoolKind\(True\), which is not a literal of HoursOnAClock$"
    with pytest.raises(TypeError, match=message):
        evaluate_literals(Wrong, [Hours(3)])


def test_an_evaluation_that_returns_a_literal_constant_is_an_error():
    Wrapped = declare_function("Wrapped", start, returns=Hours, domain=true)
    declare_literal_evaluator(Wrapped, lambda hour: literal_constant(hour))
    message = r"^evaluate_literals of Wrapped returned 3, which is not a literal of HoursOnAClock$"
    with pytest.raises(TypeError, match=message):
        evaluate_literals(Wrapped, [Hours(3)])


def test_declare_literal_evaluator_requires_a_declared_function():
    with pytest.raises(TypeError, match=r"^declare_literal_evaluator expects a declared function, got start$"):
        declare_literal_evaluator(start, turn_the_clock)


def test_literal_evaluator_requires_a_declared_function():
    with pytest.raises(TypeError, match=r"^literal_evaluator expects a declared function, got start$"):
        literal_evaluator(start)


def test_the_evaluator_must_be_callable():
    Broken = declare_function("Broken", start, returns=Hours, domain=true)
    with pytest.raises(TypeError, match=r"^the evaluator for Broken must be callable, got 3$"):
        declare_literal_evaluator(Broken, 3)
