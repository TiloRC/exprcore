import pytest

from exprcore.assumptions import BoolKind, declare_function, false, true
from exprcore.core import Many, declare_kind
from exprcore.normalising.normal_form import normalise

Hours = declare_kind("HoursOnAClock", literals=int)
start, later = Hours("start"), Hours("later")


def turn_the_clock(*hours):
    return Hours(sum(hour.value for hour in hours) % 12)


def check_earlier(start, later):
    return true if start.value < later.value else false


Then = declare_function("Then", Many(Hours), returns=Hours, domain=true, evaluate=turn_the_clock)
Earlier = declare_function("Earlier", start, later, returns=BoolKind, domain=true, evaluate=check_earlier)


def test_normalise_evaluates_a_function_of_a_kind_that_is_not_a_number():
    assert normalise(Then(Hours(9), Hours(5))) == Hours(2)


def test_normalise_evaluates_the_inner_application_first():
    assert normalise(Earlier(Then(Hours(9), Hours(5)), Hours(3))) == true


def test_normalise_leaves_an_application_with_a_symbol_among_its_arguments_as_written():
    assert normalise(Then(Hours(9), start, Hours(5))) == Then(Hours(9), start, Hours(5))


def test_an_evaluation_that_returns_none_leaves_the_application_as_written():
    Never = declare_function("Never", start, returns=Hours, domain=true, evaluate=lambda hour: None)
    assert normalise(Never(Hours(3))) == Never(Hours(3))


def test_an_evaluation_that_returns_an_expression_of_another_kind_is_an_error():
    Wrong = declare_function("Wrong", start, returns=Hours, domain=true, evaluate=lambda hour: true)
    with pytest.raises(TypeError, match=r"^evaluate of Wrong returned true, which is not a HoursOnAClock expression$"):
        normalise(Wrong(Hours(3)))


def test_evaluate_must_be_a_function():
    with pytest.raises(TypeError, match=r"^evaluate of Broken must be a function of its literal arguments, got 3$"):
        declare_function("Broken", start, returns=Hours, domain=true, evaluate=3)
