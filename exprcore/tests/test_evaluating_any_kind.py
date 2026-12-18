import pytest

from exprcore.assumptions import BoolKind, declare_function, evaluate, true
from exprcore.core import Many, declare_kind, declare_literal, literal_constant, symbol

Hours = declare_kind("HoursOnAClock")
declare_literal(int, kind=Hours)
start = symbol("start", Hours)


def turn_the_clock(*hours):
    return Hours(sum(hour.value for hour in hours) % 12)


Then = declare_function("Then", Many(Hours), returns=Hours, domain=true, evaluate=turn_the_clock)


def test_evaluate_evaluates_a_function_of_a_kind_that_is_not_a_number():
    assert evaluate(Then, [Hours(9), Hours(5)]) == Hours(2)


def test_evaluate_refuses_a_symbol_among_the_arguments():
    with pytest.raises(TypeError, match=r"^evaluate of Then expects a literal of HoursOnAClock, got start$"):
        evaluate(Then, [Hours(9), start, Hours(5)])


def test_an_evaluation_that_returns_none_gives_none():
    Never = declare_function("Never", start, returns=Hours, domain=true, evaluate=lambda hour: None)
    assert evaluate(Never, [Hours(3)]) is None


def test_an_evaluation_that_returns_a_literal_of_another_kind_is_an_error():
    Wrong = declare_function("Wrong", start, returns=Hours, domain=true, evaluate=lambda hour: BoolKind(True))
    message = r"^evaluate of Wrong returned BoolKind\(True\), which is not a literal of HoursOnAClock$"
    with pytest.raises(TypeError, match=message):
        evaluate(Wrong, [Hours(3)])


def test_an_evaluation_that_returns_a_literal_constant_is_an_error():
    Wrapped = declare_function(
        "Wrapped", start, returns=Hours, domain=true, evaluate=lambda hour: literal_constant(hour),
    )
    with pytest.raises(TypeError, match=r"^evaluate of Wrapped returned 3, which is not a literal of HoursOnAClock$"):
        evaluate(Wrapped, [Hours(3)])


def test_evaluate_must_be_a_function():
    with pytest.raises(TypeError, match=r"^evaluate of Broken must be a function of its literal arguments, got 3$"):
        declare_function("Broken", start, returns=Hours, domain=true, evaluate=3)
