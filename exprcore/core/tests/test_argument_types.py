import operator

import pytest

from exprcore.core import (
    Expr, Many, _register_argument_type, declare_function, declare_kind, declare_literal,
    literal_constant, symbol,
)
from exprcore.essentials.functions import declare_function_macro
from exprcore.essentials.syntax import accept_plain_values, set_operator

conversions = []


def record(value):
    conversions.append(value)
    return int(value)


Item = declare_kind("HookItem")
Other = declare_kind("HookOther")
declare_literal(int, kind=Item)
declare_literal(str, kind=Item, convert=record, input_only=True)
accept_plain_values(Item)
x, y, other = symbol("x", Item), symbol("y", Item), symbol("other", Other)
Pair = declare_function("Pair", Item, Item, returns=Item)
Total = declare_function("Total", Many(Item), returns=Item)
Swap = declare_function_macro("Swap", x, y, body=Pair(y, x))
set_operator(Pair, "+")
set_operator(Pair, "<")
set_operator(Pair, "**")


class Boxed:
    def __init__(self, e):
        self.e = e

    def __radd__(self, left):
        return "radd", left

    def __add__(self, right):
        return "add", right

    def __gt__(self, left):
        return "gt", left

    def __rpow__(self, left, modulus=None):
        return "rpow", left, modulus


class SubclassOfBoxed(Boxed):
    pass


class Unregistered:
    def __radd__(self, left):
        return "radd", left

    def __repr__(self):
        return "Unregistered()"


class Refusing:
    pass


def refuse(called, args):
    raise ValueError(f"{called} refuses {len(args)}")


_register_argument_type(Boxed, lambda called, args: (called, args))
_register_argument_type(Refusing, refuse)


@pytest.mark.parametrize("called", [Pair, Total, Swap, x], ids=repr)
@pytest.mark.parametrize("before", [(), (x,), (x, y, x), (other,), ("5",), (Unregistered(),)], ids=repr)
def test_a_call_with_an_argument_of_a_registered_type_returns_what_the_handler_returns(called, before):
    conversions.clear()
    for args in [(*before, Boxed(x)), (Boxed(x), *before)]:
        found_called, found_args = called(*args)
        assert found_called is called and found_args == args
    assert conversions == []


def test_the_handler_of_the_first_argument_of_a_registered_type_is_called_once():
    assert Pair(Boxed(x), Refusing())[0] is Pair
    for called in (Pair, Swap):
        with pytest.raises(ValueError, match=rf"^{called} refuses 2$"):
            called(Refusing(), Boxed(x))


@pytest.mark.parametrize("called", [Pair, Swap], ids=repr)
def test_an_argument_of_a_type_that_is_not_registered_is_refused_or_converted_as_before(called):
    conversions.clear()
    assert called("5", x) == called(5, x)
    assert conversions == ["5"]
    with pytest.raises(TypeError, match=rf"^{called} expects HookItem, got Unregistered: Unregistered\(\)$"):
        called(x, Unregistered())
    with pytest.raises(TypeError, match=rf"^{called} expects HookItem, got SubclassOfBoxed: "):
        called(x, SubclassOfBoxed(x))


@pytest.mark.parametrize("called", [Pair, Swap], ids=repr)
def test_a_handler_registered_while_a_value_is_converted_does_not_hide_an_error(called):
    class Late:
        pass

    def convert(value):
        _register_argument_type(Late, lambda called, args: "handled")
        raise RuntimeError("no conversion")

    declare_literal(float if called is Pair else bytes, kind=Item, convert=convert, input_only=True)
    with pytest.raises(RuntimeError, match="^no conversion$"):
        called(1.5 if called is Pair else b"", Late())
    assert called(x, Late()) == "handled"


@pytest.mark.parametrize("called", [Pair, Swap], ids=repr)
def test_a_handler_is_found_before_an_argument_of_another_kind_is_printed(called):
    Loud = declare_kind("HookLoud")
    printed = []
    declare_literal(int, kind=Loud, print_literal=lambda value: printed.append(value) or "loud")
    loud, boxed = literal_constant(1, Loud), Boxed(x)
    assert called(loud, boxed) == (called, (loud, boxed))
    assert printed == []


def test_an_operator_leaves_an_operand_of_a_registered_type_to_its_own_methods():
    boxed = Boxed(x)
    assert x + boxed == ("radd", x)
    assert boxed + x == ("add", x)
    assert (x < boxed) == ("gt", x)
    assert x ** boxed == ("rpow", x, None)
    assert Expr.__pow__(x, boxed, 5) is NotImplemented and Expr.__rpow__(x, boxed, 5) is NotImplemented
    with pytest.raises(TypeError, match=r"^pow\(\) with a modulus is not supported$"):
        pow(x, y, 5)
    assert Expr.__radd__(x, boxed) is NotImplemented
    with pytest.raises(TypeError, match="unsupported operand"):
        x + Refusing()
    with pytest.raises(TypeError, match="unsupported operand"):
        Refusing() + x


def test_an_operator_still_refuses_an_operand_of_a_type_that_is_not_registered():
    with pytest.raises(TypeError, match=r"^Pair expects HookItem, got Unregistered: Unregistered\(\)$"):
        operator.add(x, Unregistered())


def test_a_type_is_registered_once_with_a_callable():
    with pytest.raises(ValueError, match="^a handler for arguments of type Boxed is already registered$"):
        _register_argument_type(Boxed, refuse)
    with pytest.raises(TypeError, match="^the handler for arguments of type Unregistered must be callable, got 1$"):
        _register_argument_type(Unregistered, 1)
    with pytest.raises(TypeError):
        _register_argument_type(x, refuse)
    with pytest.raises(ValueError, match="^an expression is an argument already, so its type takes no handler$"):
        _register_argument_type(Expr, refuse)
