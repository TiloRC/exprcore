import pytest

from exprcore.core import Expr, FunctionKind, declare_function, declare_kind, symbol
from exprcore.essentials.functions import Lambda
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


def test_a_second_attribute_of_the_same_name_is_refused(attribute):
    attribute("only_once", lambda e: "first", True)
    for declared_only in (True, False):
        with pytest.raises(ValueError, match="^expressions already have an attribute 'only_once'$"):
            declare_function_attribute("only_once", lambda e: "second", declared_only=declared_only)
    assert Pair.only_once == "first" and not hasattr(symbol("f", Pair.kind), "only_once")


@pytest.mark.parametrize("name", ["args", "kind", "is_atom"])
def test_an_attribute_of_every_expression_is_not_replaced(name):
    before = vars(Expr)[name]
    with pytest.raises(ValueError, match=f"^expressions already have an attribute '{name}'$"):
        declare_function_attribute(name, lambda e: None, declared_only=True)
    assert vars(Expr)[name] is before


@pytest.mark.parametrize("name", ["__len__", "__iter__", "__add__", "__", "_private", "two words", "", "1st", "class", None, 1])
def test_an_attribute_needs_a_public_name(name):
    before = dict(vars(Expr))
    with pytest.raises(ValueError, match=f"^an attribute needs a public name such as 'domain', got {name!r}$"):
        declare_function_attribute(name, lambda e: 2, declared_only=True)
    assert dict(vars(Expr)) == before


def test_a_getter_that_cannot_be_called_is_refused():
    with pytest.raises(TypeError, match="^the getter of 'uncallable' must be callable, got {}$"):
        declare_function_attribute("uncallable", {}, declared_only=True)
    assert not hasattr(Expr, "uncallable")
