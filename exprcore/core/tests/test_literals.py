import gc
import pickle
import subprocess
import sys
import weakref
from fractions import Fraction

import pytest
from exprcore.core import (
    Expr, Kind, Literal, Many, declare_constant, declare_function, declare_kind, declare_literal,
    literal_constant, symbol,
)
from exprcore.essentials import syntax
from exprcore.essentials.booleans import false
from exprcore.essentials.functions import declare_function_macro
from exprcore.essentials.syntax import accept_plain_values, accepts_plain_values, set_operator
from exprcore.evaluating import evaluate_literals
from exprcore.rewriting import rewrite, rule
from exprcore_logic import Or
from exprcore_numbers import Add, BoolKind, Lt, NumberKind, Pow, Rational
from exprcore_numbers.arithmetic_rules import rules

x, y = symbol("x", NumberKind), symbol("y", NumberKind)
three, node = NumberKind(3), literal_constant(3, NumberKind)


def test_calling_a_kind_makes_a_literal_that_is_not_an_expression():
    assert isinstance(three, Literal) and not isinstance(three, Expr)
    assert (three.value, three.kind, repr(three)) == (3, NumberKind, "NumberKind(3)")
    assert (BoolKind(True).value, BoolKind(True).kind, repr(BoolKind(True))) == (True, BoolKind, "BoolKind(True)")


def test_a_literal_has_none_of_the_attributes_of_an_expression():
    for name in ("head", "args", "name", "is_atom", "is_constant", "is_symbol", "literal"):
        assert not hasattr(three, name)


def test_literals_are_equal_by_kind_and_value():
    Other = declare_kind("OtherKindOfLiteralTests")
    declare_literal(int, kind=Other)
    declare_literal(float, kind=Other)
    assert three == NumberKind(3) and hash(three) == hash(NumberKind(3)) and three is not NumberKind(3)
    assert three != NumberKind(4) and three != Other(3) and Other(1) != Other(1.0) and three != 3
    assert NumberKind(Fraction(6, 2)) == three and len({three, NumberKind(3), Other(3)}) == 2


def test_a_literal_has_no_operators():
    with pytest.raises(TypeError, match=r"^unsupported operand type\(s\) for \+: 'exprcore.Literal' and 'exprcore.Literal'$"):
        three + NumberKind(4)
    for operate in (lambda: three * 2, lambda: 2 - three, lambda: -three, lambda: three < three, lambda: three ** 2):
        with pytest.raises(TypeError):
            operate()


def test_a_literal_is_refused_as_an_operand_and_as_an_argument_even_where_plain_values_are_accepted():
    assert accepts_plain_values(NumberKind) and x + 3 == Add(x, node)
    holds = r"; literal_constant\(NumberKind\(3\)\) is the expression that holds it$"
    with pytest.raises(TypeError, match=r"^Add expects NumberKind, got Literal: NumberKind\(3\)" + holds):
        x + three
    with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for \+"):
        three + x
    with pytest.raises(TypeError, match=r"^Pow expects NumberKind, got Literal: NumberKind\(3\)" + holds):
        Pow(x, three)
    Half = declare_function_macro("HalfOfLiteralTests", x, body=x / 2)
    with pytest.raises(TypeError, match=r"^HalfOfLiteralTests expects NumberKind, got Literal: NumberKind\(3\)" + holds):
        Half(three)
    with pytest.raises(TypeError, match=r"^the replacement must be an expression or a value that NumberKind accepts"):
        rule(x + 0, three)


def test_literal_constant_makes_the_leaf_from_a_value_and_a_kind_or_from_a_literal():
    assert isinstance(node, Expr) and node == literal_constant(three) == literal_constant(three, NumberKind)
    assert hash(node) == hash(literal_constant(three)) and repr(node) == "3"
    assert (node.head, node.args, node.literal, node.literal.value, node.kind) == (three, (), three, 3, NumberKind)
    assert literal_constant(Fraction(4, 2), NumberKind) == literal_constant(2, NumberKind)
    assert Rational(1, 2) == literal_constant(NumberKind(Fraction(1, 2)))


def test_literal_constant_refuses_what_it_cannot_read():
    with pytest.raises(TypeError, match=r"^literal_constant expects a literal, or a value and a kind, got None$"):
        literal_constant(None)
    with pytest.raises(TypeError, match=r"^literal_constant expects a literal of BoolKind, got NumberKind\(3\)$"):
        literal_constant(three, BoolKind)
    with pytest.raises(TypeError, match=r"^NumberKind takes a literal of type int or Fraction, got float: 0.5$"):
        literal_constant(0.5, NumberKind)
    with pytest.raises(TypeError, match=r"^NumberKind takes .*, got Expr: 3$"):
        literal_constant(node, NumberKind)
    with pytest.raises(TypeError, match=r"^expected a kind, got 3$"):
        literal_constant(3, 3)


def test_only_a_literal_constant_has_a_literal():
    for e in (x, Add, x + 3, Add(), declare_function("NoLiteral", returns=NumberKind)()):
        with pytest.raises(AttributeError, match="^'Expr' object has no attribute 'literal'$"):
            e.literal
    for e in (node, x, x + 3):
        for name in ("value", "is_literal"):
            with pytest.raises(AttributeError):
                getattr(e, name)


def test_a_literal_constant_and_a_literal_are_not_equal():
    assert (node == three, three == node, node != three, three != node) == (False, False, True, True)
    assert node not in {three} and three not in {node}


def test_a_literal_constant_is_an_operand_and_an_argument():
    assert repr(x + node) == "Add(x, 3)" and repr(node + node) == "Add(3, 3)" and repr(Pow(x, node)) == "Pow(x, 3)"
    assert repr(Or(x < y, literal_constant(True, BoolKind))) == "Or(Lt(x, y), true)"


def test_rewrite_works_on_expressions_and_evaluate_literals_on_literals():
    one = literal_constant(1, NumberKind)
    rewritten = rewrite(x * 0 + one * one, rules)
    assert rewritten == one and isinstance(rewritten, Expr) and rewritten.is_literal_constant
    assert evaluate_literals(Add, [three, NumberKind(4)]) == NumberKind(7)
    assert evaluate_literals(Lt, [three, NumberKind(4)]) == BoolKind(True)
    assert evaluate_literals(Lt, [three, three]) != false
    with pytest.raises(TypeError, match=r"^evaluate_literals of Add expects a literal of NumberKind, got 3$"):
        evaluate_literals(Add, [three, node])


Length = declare_kind("LengthOfLiteralTests")
declare_literal(int, kind=Length)
declare_literal(float, kind=Length, convert=round)
Weight = declare_kind("WeightOfLiteralTests")
declare_literal(int, kind=Weight)
Join = declare_function("JoinOfLiteralTests", Many(Length), returns=Length)
Load = declare_function("LoadOfLiteralTests", Length, Weight, returns=Weight)
Twice = declare_function_macro("TwiceOfLiteralTests", symbol("a", Length), body=Join(symbol("a", Length), symbol("a", Length)))
set_operator(Join, "+")
set_operator(Load, "*")
a, w = symbol("a", Length), symbol("w", Weight)


def test_plain_values_are_refused_until_the_kind_accepts_them_and_then_its_constructor_reads_them():
    holds = r"; literal_constant\({}, LengthOfLiteralTests\) is the expression that holds it$"
    assert not accepts_plain_values(Length) and not accepts_plain_values(Weight)
    with pytest.raises(TypeError, match=r"^JoinOfLiteralTests expects LengthOfLiteralTests, got int: 1" + holds.format(1)):
        a + 1
    with pytest.raises(TypeError, match=r"^unsupported operand type\(s\) for \+: 'int' and 'exprcore.Expr'$"):
        1 + a
    with pytest.raises(TypeError, match=r"^JoinOfLiteralTests expects LengthOfLiteralTests, got float: 1.6" + holds.format(1.6)):
        Join(a, 1.6)
    with pytest.raises(TypeError, match=r"^TwiceOfLiteralTests expects LengthOfLiteralTests, got int: 1" + holds.format(1)):
        Twice(1)
    with pytest.raises(TypeError, match="^the replacement must be an expression or a value that LengthOfLiteralTests accepts, got int: 1$"):
        rule(Join(a, a), 1)
    with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for \*"):
        2 * w

    assert accept_plain_values(Length) is None and accepts_plain_values(Length) and not accepts_plain_values(Weight)
    one, two = literal_constant(1, Length), literal_constant(2, Length)
    assert (a + 1, 1 + a, Join(a, 1, 2), Twice(1)) == (Join(a, one), Join(one, a), Join(a, one, two), Join(one, one))
    assert Join(a, 1.6) == Join(a, two) and type(Join(a, 1.6).args[1].literal.value) is int
    assert rule(Join(a, a), 1).replacement == one and 2 * w == Load(two, w)
    with pytest.raises(TypeError, match=r"^JoinOfLiteralTests expects LengthOfLiteralTests, got str: 'b'$"):
        Join(a, "b")
    with pytest.raises(TypeError, match=r"^LoadOfLiteralTests expects WeightOfLiteralTests, got int: 2; literal_constant"):
        Load(a, 2)
    with pytest.raises(TypeError, match=r"^JoinOfLiteralTests expects LengthOfLiteralTests, got Literal: LengthOfLiteralTests\(1\); "):
        a + Length(1)


def test_the_functions_of_the_syntax_are_pickled_by_the_names_they_are_exported_with():
    for name in syntax.__all__:
        function = getattr(syntax, name)
        assert (function.__module__, function.__name__) == ("exprcore.essentials.syntax", name)
        assert pickle.loads(pickle.dumps(function)) is function


def test_accept_plain_values_and_accepts_plain_values_take_a_kind():
    for function in (accept_plain_values, accepts_plain_values):
        with pytest.raises(TypeError, match="^expected a kind, got 3$"):
            function(3)


def test_whether_plain_values_are_accepted_is_not_kept_on_the_kind():
    assert not hasattr(Kind, "accepts_plain_values") and not hasattr(NumberKind, "accepts_plain_values")


def test_accepting_plain_values_for_some_kinds_leaves_every_other_kind_as_it_was():
    kinds = [declare_kind(f"Kind{position}OfManyOfLiteralTests") for position in range(300)]
    for kind in kinds:
        declare_literal(int, kind=kind)
    assert not any(accepts_plain_values(kind) for kind in kinds)
    for kind in kinds[::7]:
        accept_plain_values(kind)
        accept_plain_values(kind)
    assert [position for position, kind in enumerate(kinds) if accepts_plain_values(kind)] == list(range(0, 300, 7))
    Take = declare_function("TakeOfManyOfLiteralTests", kinds[7], kinds[8], returns=kinds[7])
    assert Take(1, literal_constant(2, kinds[8])) == Take(literal_constant(1, kinds[7]), literal_constant(2, kinds[8]))
    with pytest.raises(TypeError, match=r"^TakeOfManyOfLiteralTests expects Kind8OfManyOfLiteralTests, got int: 2; "):
        Take(1, 2)


Word = declare_kind("WordOfLiteralTests")
declare_literal(str, kind=Word)
Concat = declare_function("ConcatOfLiteralTests", Many(Word), returns=Word)
set_operator(Concat, "+")


def test_a_kind_may_have_str_literals_and_a_str_is_then_a_literal_and_never_a_symbol():
    abc, leaf, named = Word("abc"), literal_constant("abc", Word), symbol("abc", Word)
    assert isinstance(abc, Literal) and (abc.value, abc.kind, repr(abc)) == ("abc", Word, "WordOfLiteralTests('abc')")
    assert isinstance(leaf, Expr) and leaf.is_literal_constant and not leaf.is_symbol and leaf.is_ground
    assert (leaf.literal, leaf.head, leaf.name, leaf.args, repr(leaf)) == (abc, abc, None, (), "'abc'")
    assert named.is_symbol and not named.is_literal_constant and (named.name, named.head, repr(named)) == ("abc", None, "abc")
    assert named != leaf and len({named, leaf}) == 2 and leaf == literal_constant(abc) and named == symbol("abc", Word)
    assert repr(Concat(named, leaf)) == "ConcatOfLiteralTests(abc, 'abc')" and Concat(named, leaf) != Concat(named, named)
    with pytest.raises(TypeError, match=r"^WordOfLiteralTests takes a literal of type str, got int: 3$"):
        Word(3)


def test_a_plain_str_is_refused_until_its_kind_accepts_plain_values_and_then_it_is_wrapped_as_a_literal_constant():
    leaf, named = literal_constant("abc", Word), symbol("abc", Word)
    holds = r"; literal_constant\('abc', WordOfLiteralTests\) is the expression that holds it$"
    with pytest.raises(TypeError, match=r"^ConcatOfLiteralTests expects WordOfLiteralTests, got str: 'abc'" + holds):
        Concat(named, "abc")
    with pytest.raises(TypeError, match=r"^ConcatOfLiteralTests expects WordOfLiteralTests, got str: 'abc'" + holds):
        named + "abc"
    with pytest.raises(TypeError):
        "abc" + named
    accept_plain_values(Word)
    assert Concat(named, "abc") == Concat(named, leaf) and Concat("abc") == Concat(leaf) and Concat("abc") != Concat(named)
    assert (named + "abc", "abc" + named) == (Concat(named, leaf), Concat(leaf, named))
    assert rule(Concat(named, named), "abc").replacement == leaf
    with pytest.raises(TypeError, match=r"^ConcatOfLiteralTests expects WordOfLiteralTests, got int: 3$"):
        Concat(named, 3)


DEFAULT = """
from exprcore.essentials.booleans import true
from exprcore.rewriting import rule
from exprcore_logic import Or
from exprcore_numbers import Add, BoolKind, NumberKind, Pow, accept_plain_values, accepts_plain_values, literal_constant, symbols
from exprcore_numbers.arithmetic_rules import rules
x, y = symbols("x y", NumberKind)
refused = [
    lambda: x + 1, lambda: 1 + x, lambda: x - 1, lambda: x / 2, lambda: x ** 2, lambda: x < 1, lambda: Pow(x, 2),
    lambda: Add(x, 1), lambda: rule(x + x, 2), lambda: Or(x < y, True), lambda: Or(x < y, BoolKind(True)),
    lambda: x + NumberKind(3), lambda: NumberKind(3) + NumberKind(4),
]
for build in refused:
    try:
        print("built", build())
    except TypeError:
        pass
print(accepts_plain_values(NumberKind), accepts_plain_values(BoolKind), len(rules))
print(x + literal_constant(1, NumberKind), -x, x - y, Or(x < y, true))
accept_plain_values(NumberKind)
print(x + 1, 1 + x, x ** 2, Pow(x, 2), x < 1, rule(x + x, 2), accepts_plain_values(NumberKind))
"""


def test_by_default_plain_values_and_literals_are_refused_where_a_number_or_a_bool_is_expected():
    printed = subprocess.run([sys.executable, "-c", DEFAULT], check=True, capture_output=True, text=True).stdout
    assert printed == (
        "False False 9\n"
        "Add(x, 1) Mul(-1, x) Add(x, Mul(-1, y)) Or(Lt(x, y), true)\n"
        "Add(x, 1) Add(1, x) Pow(x, 2) Pow(x, 2) Lt(x, 1) Rule(Add(x, x), 2) True\n"
    )


class Holder:
    held = None


HolderKind = declare_kind("HolderOfLiteralTests")
declare_literal(Holder, kind=HolderKind)
hold = declare_function("hold", HolderKind, returns=NumberKind)


@pytest.mark.parametrize("expression_with", [
    lambda leaf: leaf,
    lambda leaf: hold(leaf) + x,
    lambda leaf: declare_function("grab", HolderKind, returns=hold.kind)(leaf)(leaf),
])
def test_a_value_that_holds_an_expression_with_its_own_leaf_is_collected(expression_with):
    holder = Holder()
    holder.held = expression_with(literal_constant(holder, HolderKind))
    collected = weakref.ref(holder)
    del holder
    gc.collect()
    assert collected() is None


LiteralsKind = declare_kind("LiteralsOfLiteralTests")
declare_literal(Literal, kind=LiteralsKind)


@pytest.mark.parametrize("held_with", [
    lambda literal: literal,
    lambda literal: literal_constant(LiteralsKind(literal)),
])
def test_a_value_that_holds_its_own_literal_is_collected(held_with):
    holder = Holder()
    holder.held = held_with(HolderKind(holder))
    collected = weakref.ref(holder)
    del holder
    gc.collect()
    assert collected() is None


class Name(str):
    held = None


@pytest.mark.parametrize("expression_with", [
    lambda name: symbol(name, NumberKind),
    lambda name: declare_constant(name, NumberKind),
    lambda name: declare_function("named", NumberKind, returns=NumberKind, names=(name,)),
])
def test_a_name_that_holds_an_expression_it_names_is_collected(expression_with):
    name = Name("n")
    name.held = expression_with(name)
    collected = weakref.ref(name)
    del name
    gc.collect()
    assert collected() is None


class FailsToHash:
    def __init__(self, error):
        self.error = error

    def __hash__(self):
        if self.error is not None:
            raise self.error
        return 7


FailsToHashKind = declare_kind("FailsToHashOfLiteralTests")
declare_literal(FailsToHash, kind=FailsToHashKind)
declare_literal(list, kind=FailsToHashKind)
accept_plain_values(FailsToHashKind)
take = declare_function("take", FailsToHashKind, returns=NumberKind)


@pytest.mark.parametrize("error", [KeyboardInterrupt, RecursionError, MemoryError, ValueError])
def test_an_error_of_hash_is_raised_where_the_leaf_is_made(error):
    value = FailsToHash(error("from hash"))
    for make in (lambda: literal_constant(value, FailsToHashKind), lambda: take(value)):
        with pytest.raises(error, match="^from hash$"):
            make()
    value.error = None
    assert hash(take(value)) == hash(take(value))


def test_an_error_of_the_hash_of_a_name_is_raised_where_the_symbol_is_made():
    class Name(str):
        def __hash__(self):
            raise ValueError("from hash")

    with pytest.raises(ValueError, match="^from hash$"):
        symbol(Name("n"), NumberKind)


@pytest.mark.parametrize("value", [[1], FailsToHash(TypeError("from hash"))])
def test_an_expression_with_an_unhashable_value_can_be_built_and_compared_but_not_hashed(value):
    e = take(literal_constant(value, FailsToHashKind))
    assert e == e and repr(e) == f"take({value!r})"
    with pytest.raises(TypeError, match="^unhashable literal in expression$"):
        hash(e)


def test_literals_that_hold_one_object_are_equal_even_if_it_is_not_equal_to_itself():
    Floats = declare_kind("FloatsOfLiteralTests")
    declare_literal(float, kind=Floats)
    half = declare_function("half", Floats, returns=Floats)
    nan, other_nan = float("nan"), float("nan")
    e = half(literal_constant(nan, Floats))
    assert Floats(nan) == Floats(nan) and Floats(nan) != Floats(other_nan)
    assert e == e.head(*(literal_constant(arg.literal) for arg in e.args)) != half(literal_constant(other_nan, Floats))
    assert {e: "found"}[half(literal_constant(nan, Floats))] == "found"
