import pytest

from exprcore.core import Expr, FunctionKind, Lambda, declare_function, declare_kind, symbol
from exprcore.essentials.registration import declare_function_attribute

Item = declare_kind("AttributeItem")
x, y = symbol("x", Item), symbol("y", Item)
Pair = declare_function("Pair", Item, Item, returns=Item)


@pytest.fixture
def attribute():
    names = []

    def add(name, getter, declared_only):
        declare_function_attribute(name, getter, declared_only=declared_only)
        names.append(name)

    yield add
    for name in names:
        delattr(Expr, name)


def test_an_attribute_is_read_and_listed_only_on_the_functions_it_is_for(attribute):
    attribute("of_declared", lambda e: ("declared", e), True)
    attribute("of_functions", lambda e: ("function", e), False)
    f = symbol("f", FunctionKind((Item,), Item))
    for e, shown in [
        (Pair, {"of_declared", "of_functions"}),
        (f, {"of_functions"}),
        (Lambda(x, x), {"of_functions"}),
        (x, set()),
        (Pair(x, y), set()),
    ]:
        assert {"of_declared", "of_functions"} & set(dir(e)) == shown
        assert {name for name in ("of_declared", "of_functions") if hasattr(e, name)} == shown
    assert Pair.of_declared == ("declared", Pair) and f.of_functions == ("function", f)
    with pytest.raises(AttributeError, match="^'Expr' object has no attribute 'of_declared'$"):
        x.of_declared


def test_a_parameter_name_hides_an_attribute(attribute):
    attribute("first", lambda e: "attribute", False)
    Make = declare_function("Make", symbol("first", Item), returns=FunctionKind((Item,), Item))
    assert Make.first == "attribute" and Make(x).first is x and "first" in dir(Make(x))


def test_an_attribute_whose_getter_raises_attribute_error_is_missing(attribute):
    attribute("broken", lambda e: e.nothing, True)
    with pytest.raises(AttributeError, match="^'Expr' object has no attribute 'broken'$"):
        Pair.broken
