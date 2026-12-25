from enum import Enum

import pytest

from exprcore.core import FunctionKind, declare_function, declare_kind, symbol
from exprcore.essentials.functions import Lambda, declare_function_macro

Item, Other = declare_kind("LargeItem"), declare_kind("LargeOther")
x, other = symbol("x", Item), symbol("other", Other)
Pair = declare_function("Pair", Item, Item, returns=Item)
Choose = declare_function("Choose", Item, returns=FunctionKind((Item,), Item))
Wrong = declare_function("Wrong", Other, returns=Other)
WrongMacro = declare_function_macro("WrongMacro", other, body=other)


def doubled(e, times):
    for _ in range(times):
        e = Pair(e, e)
    return e


def refused(function, *args):
    with pytest.raises(TypeError) as error:
        function(*args)
    return str(error.value)


@pytest.mark.parametrize("function", [Wrong, WrongMacro], ids=repr)
def test_an_error_prints_a_small_argument_whole_and_only_the_function_of_a_large_one(function):
    small, large = doubled(x, 7), doubled(x, 14)
    assert refused(function, small) == f"{function} expects LargeOther, got LargeItem: {small}"
    assert refused(function, large) == f"{function} expects LargeOther, got LargeItem: Pair(...)"


def test_an_error_prints_an_argument_with_its_repr():
    class Name(str, Enum):
        FIRST = "first"

    e = symbol(Name.FIRST, Item)
    assert repr(e) == "first" and refused(Wrong, e) == "Wrong expects LargeOther, got LargeItem: first"


def test_an_error_prints_only_the_function_of_a_large_head():
    large = Choose(doubled(x, 14))
    assert refused(large, other) == "Choose(...) expects LargeItem, got LargeOther: other"
    assert refused(large) == "Choose(...) takes 1 arguments, got 0"
    assert refused(large(x)) == "Choose(...) is of kind LargeItem, which is not a function kind, so it cannot be called"


def test_an_error_about_a_parameter_that_must_be_a_symbol_prints_only_the_function_of_a_large_argument():
    large = doubled(x, 14)
    assert refused(Lambda, large, x) == "Lambda expects a LargeItem symbol, got LargeItem: Pair(...)"
