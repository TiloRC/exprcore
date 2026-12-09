import pytest

from exprcore.core import Expr, FunctionKind, Many, declare_kind, symbol, symbols
from exprcore_numbers import BoolKind, NumberKind
from exprcore.core import literal_constant

Plain = declare_kind("PlainKindWithNoLiterals")
x, y, z = symbols("x y z", NumberKind)


def test_symbol_makes_a_symbol_of_the_kind():
    assert type(x) is Expr
    assert (x.is_symbol, x.is_atom, x.name, x.kind, x.args, repr(x)) == (True, True, "x", NumberKind, (), "x")


def test_symbols_with_the_same_name_and_kind_are_equal():
    assert x == symbol("x", NumberKind) and hash(x) == hash(symbol("x", NumberKind))
    assert x != symbol("x", BoolKind) and x != y


def test_symbol_makes_a_symbol_of_any_kind():
    NumberFunction = FunctionKind((NumberKind,), NumberKind)
    for kind in (BoolKind, Plain, Many(NumberKind), NumberFunction):
        assert symbol("s", kind).kind is kind and symbol("s", kind).is_symbol
    assert repr(symbol("f", NumberFunction)(x)) == "f(x)"


def test_symbols_splits_the_names_at_spaces():
    assert symbols("x y z", NumberKind) == symbols(" x  y\tz\n", NumberKind) == (x, y, z)
    assert [s.kind for s in symbols("p q", BoolKind)] == [BoolKind, BoolKind]


def test_symbols_always_returns_a_tuple():
    assert symbols("x", NumberKind) == (x,) and symbols("", NumberKind) == ()


def test_symbol_does_not_split_its_name():
    assert symbol("x y", NumberKind).name == "x y" and symbol("x,y", NumberKind).name == "x,y"
    assert [s.name for s in symbols("x,y z", NumberKind)] == ["x,y", "z"]


def test_symbols_has_no_default_kind():
    with pytest.raises(TypeError, match="missing 1 required positional argument: 'kind'"):
        symbols("x y")
    with pytest.raises(TypeError, match="missing 1 required positional argument: 'kind'"):
        symbol("x")


def test_symbol_takes_a_name_and_a_kind():
    with pytest.raises(TypeError, match=r"^symbol expects a name \(a str\) and a kind, got 3$"):
        symbol(3, NumberKind)
    with pytest.raises(TypeError, match=r"^symbol expects a name \(a str\) and a kind, got NumberKind$"):
        symbol(NumberKind, "x")
    with pytest.raises(TypeError, match="^expected a kind, got 'NumberKind'$"):
        symbol("x", "NumberKind")
    with pytest.raises(TypeError, match=r"^symbols expects names separated by spaces \(a str\) and a kind, got \['x', 'y'\]$"):
        symbols(["x", "y"], NumberKind)
    with pytest.raises(TypeError, match="^expected a kind, got x$"):
        symbols("x y", x)


def test_calling_a_kind_with_a_name_is_refused_and_names_symbol():
    message = r"^NumberKind takes a literal of type int or Fraction, got str: 'x'; a symbol is made with symbol\('x', NumberKind\)$"
    with pytest.raises(TypeError, match=message):
        NumberKind("x")
    with pytest.raises(TypeError, match=r"^BoolKind takes a literal of type bool, got str: 'p'; a symbol is made with symbol\('p', BoolKind\)$"):
        BoolKind("p")
    message = r"^PlainKindWithNoLiterals takes no literals, got str: 's'; a symbol is made with symbol\('s', PlainKindWithNoLiterals\)$"
    with pytest.raises(TypeError, match=message):
        Plain("s")
    message = r"^Many\(NumberKind\) takes no literals, got str: 'terms'; a symbol is made with symbol\('terms', Many\(NumberKind\)\)$"
    with pytest.raises(TypeError, match=message):
        Many(NumberKind)("terms")


def test_calling_a_kind_with_a_value_still_makes_a_literal():
    assert NumberKind(3).value == 3 and repr(NumberKind(3)) == "NumberKind(3)"
    assert repr(BoolKind(True)) == "BoolKind(True)" and repr(literal_constant(True, BoolKind)) == "true"


def test_a_kind_has_no_method_that_makes_a_symbol():
    assert not hasattr(NumberKind, "symbol") and not hasattr(NumberKind, "symbols")
