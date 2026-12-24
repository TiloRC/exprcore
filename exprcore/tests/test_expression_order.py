import subprocess
import sys
from functools import cmp_to_key
from itertools import product
from typing import NamedTuple

import pytest

from exprcore_numbers import (
    Add, E, FunctionKind, Lt, Many, Mul, NumberKind, Rational, cos, declare_constant,
    declare_function, declare_kind, declare_literal, pi, sin,
)
from exprcore.core import _compare_expressions as compare_expressions, literal_constant, symbol, symbols
from exprcore.normalising import register_properties

x, y = symbols("x y", NumberKind)
two, ten = literal_constant(2, NumberKind), literal_constant(10, NumberKind)


def in_order(expressions):
    return sorted(expressions, key=cmp_to_key(compare_expressions))


def test_ten_comes_after_two():
    assert compare_expressions(two, ten) == -1


def test_two_comes_before_ten_the_other_way_round():
    assert compare_expressions(ten, two) == 1


def test_an_expression_compares_equal_to_itself_built_again():
    assert compare_expressions(sin(x + 2), sin(x + 2)) == 0


def test_a_rational_literal_is_ordered_by_value_among_integers():
    assert in_order([two, Rational(5, 2), literal_constant(-3, NumberKind), ten]) == [literal_constant(-3, NumberKind), two, Rational(5, 2), ten]


def test_a_literal_comes_before_a_symbol():
    assert in_order([symbol("A", NumberKind), ten]) == [ten, symbol("A", NumberKind)]


def test_a_literal_comes_before_a_constant():
    assert in_order([E, ten]) == [ten, E]


def test_a_constant_comes_before_a_symbol():
    assert in_order([symbol("a", NumberKind), pi]) == [pi, symbol("a", NumberKind)]


def test_a_symbol_comes_before_an_application_that_is_not_ground():
    assert in_order([sin(x), y]) == [y, sin(x)]


def test_a_ground_application_comes_before_a_symbol():
    assert in_order([x, sin(two)]) == [sin(two), x]


def test_a_ground_application_comes_after_a_constant():
    assert in_order([sin(two), pi]) == [pi, sin(two)]


def test_a_ground_application_comes_before_one_of_an_earlier_head_that_is_not_ground():
    assert in_order([cos(x), sin(two)]) == [sin(two), cos(x)]


def test_symbols_are_ordered_by_name():
    assert in_order([y, symbol("X", NumberKind), x]) == [symbol("X", NumberKind), x, y]


Apples, Pears = declare_kind("Apples"), declare_kind("Pears")
declare_literal(int, kind=Apples)
declare_literal(int, kind=Pears)
DIFFERENT_KINDS = "of kind Apples and .* of kind Pears have different kinds and are not ordered"


def test_two_literals_of_different_kinds_are_not_ordered():
    with pytest.raises(TypeError, match="^7 " + DIFFERENT_KINDS):
        compare_expressions(literal_constant(7, Apples), literal_constant(0, Pears))


def test_two_symbols_with_one_name_and_different_kinds_are_not_ordered():
    with pytest.raises(TypeError, match="^s " + DIFFERENT_KINDS):
        compare_expressions(symbol("s", Apples), symbol("s", Pears))


def test_two_symbols_with_different_names_and_different_kinds_are_not_ordered():
    with pytest.raises(TypeError, match="^s " + DIFFERENT_KINDS):
        compare_expressions(symbol("s", Apples), symbol("t", Pears))


def test_a_literal_and_a_symbol_of_different_kinds_are_not_ordered():
    with pytest.raises(TypeError, match="^7 " + DIFFERENT_KINDS):
        compare_expressions(literal_constant(7, Apples), symbol("s", Pears))


def test_two_applications_of_different_kinds_are_not_ordered():
    with pytest.raises(TypeError, match="NumberKind and Lt\\(x, y\\) of kind BoolKind have different kinds"):
        compare_expressions(sin(x), Lt(x, y))


def test_two_functions_of_different_kinds_are_not_ordered():
    with pytest.raises(TypeError, match="have different kinds and are not ordered"):
        compare_expressions(sin, Add)


def test_two_functions_of_one_kind_are_ordered_by_name():
    assert compare_expressions(sin, cos) == 1


def test_symbols_of_a_function_kind_with_one_name_and_different_kinds_are_not_ordered_as_heads():
    f, g = symbol("f", FunctionKind((NumberKind,), NumberKind)), symbol("f", FunctionKind((NumberKind, NumberKind), NumberKind))
    with pytest.raises(TypeError, match="have different kinds and are not ordered"):
        compare_expressions(f(x), g(x, y))


def test_constants_with_one_name_are_ordered_by_which_was_declared_first():
    first, second = declare_constant("twin", NumberKind), declare_constant("twin", NumberKind)
    assert in_order([second, first]) == [first, second]


def test_applications_are_ordered_by_head_first():
    assert in_order([sin(x), Mul(x, y), Add(y, y)]) == [Add(y, y), Mul(x, y), sin(x)]


def test_applications_of_one_head_are_ordered_by_their_first_different_argument():
    assert in_order([Add(x, y, x), Add(x, x, y)]) == [Add(x, x, y), Add(x, y, x)]


def test_an_application_comes_after_one_whose_arguments_it_starts_with():
    assert in_order([Add(x, y, 2), Add(x, y)]) == [Add(x, y), Add(x, y, 2)]


def test_the_first_difference_decides_before_literals_that_are_not_ordered():
    Complex = declare_kind("ComplexAfterADifference")
    declare_literal(complex, kind=Complex)
    pair = declare_function("pair", Many(Complex), returns=NumberKind)
    p, q = symbols("p q", Complex)
    one, two = literal_constant(1j, Complex), literal_constant(2j, Complex)
    assert compare_expressions(pair(p, one), pair(q, two, one)) == -1
    with pytest.raises(ValueError, match="are not ordered by <"):
        compare_expressions(pair(p, one, q), pair(p, two))


class Card(NamedTuple):
    rank: int
    suit: str


def test_literals_of_a_kind_are_ordered_by_its_literal_sort_key():
    CardKind = declare_kind("CardKind")
    declare_literal(Card, kind=CardKind, literal_sort_key=lambda card: (card.suit, card.rank))
    cards = [literal_constant(Card(2, "spades"), CardKind), literal_constant(Card(10, "hearts"), CardKind), literal_constant(Card(3, "hearts"), CardKind)]
    assert in_order(cards) == [cards[2], cards[1], cards[0]]


def test_two_different_literals_with_equal_keys_raise():
    CardKind = declare_kind("CardBySuit")
    declare_literal(Card, kind=CardKind, literal_sort_key=lambda card: card.suit)
    message = r"^CardBySuit: literal_sort_key does not order its literals Card\(rank=3, .* and Card\(rank=10, "
    with pytest.raises(ValueError, match=message):
        compare_expressions(literal_constant(Card(3, "hearts"), CardKind), literal_constant(Card(10, "hearts"), CardKind))


def test_literals_of_a_kind_with_no_literal_sort_key_are_ordered_as_python_orders_their_values():
    Plain = declare_kind("PlainForOrder")
    declare_literal(int, kind=Plain)
    assert in_order([literal_constant(10, Plain), literal_constant(2, Plain)]) == [literal_constant(2, Plain), literal_constant(10, Plain)]


def test_numbers_are_ordered_by_value_and_number_kind_declares_no_literal_sort_key():
    assert in_order([ten, Rational(1, 2), two]) == [Rational(1, 2), two, ten]


def test_a_named_tuple_literal_is_ordered_as_a_tuple_with_no_literal_sort_key():
    CardKind = declare_kind("CardAsTuple")
    declare_literal(Card, kind=CardKind)
    cards = [literal_constant(Card(10, "hearts"), CardKind), literal_constant(Card(2, "spades"), CardKind), literal_constant(Card(2, "hearts"), CardKind)]
    assert in_order(cards) == [cards[2], cards[1], cards[0]]


def test_a_literal_sort_key_overrides_the_order_python_gives_the_values():
    Descending = declare_kind("Descending")
    declare_literal(int, kind=Descending, literal_sort_key=lambda value: -value)
    assert in_order([literal_constant(2, Descending), literal_constant(10, Descending)]) == [literal_constant(10, Descending), literal_constant(2, Descending)]


def test_two_sets_where_neither_contains_the_other_ask_for_a_literal_sort_key():
    Sets = declare_kind("Sets")
    declare_literal(frozenset, kind=Sets)
    message = r"^Sets: its literals frozenset\(\{1\}\) and frozenset\(\{2\}\) are not ordered by <, so declare literal_sort_key$"
    with pytest.raises(ValueError, match=message):
        compare_expressions(literal_constant(frozenset({1}), Sets), literal_constant(frozenset({2}), Sets))


def test_two_sets_where_neither_contains_the_other_are_ordered_once_a_literal_sort_key_is_declared():
    Sets = declare_kind("SetsWithKey")
    declare_literal(frozenset, kind=Sets, literal_sort_key=sorted)
    assert compare_expressions(literal_constant(frozenset({1}), Sets), literal_constant(frozenset({2}), Sets)) == -1


def test_a_nan_asks_for_a_literal_sort_key():
    Floats = declare_kind("Floats")
    declare_literal(float, kind=Floats)
    with pytest.raises(ValueError, match="are not ordered by <, so declare literal_sort_key"):
        compare_expressions(literal_constant(float("nan"), Floats), literal_constant(1.0, Floats))


def test_two_literals_that_hold_one_nan_compare_equal():
    Floats = declare_kind("FloatsWithOneNan")
    declare_literal(float, kind=Floats)
    nan = float("nan")
    assert compare_expressions(literal_constant(nan, Floats), literal_constant(nan, Floats)) == 0


def test_literals_whose_values_have_no_less_than_ask_for_a_literal_sort_key():
    Complex = declare_kind("ComplexWithNoKey")
    declare_literal(complex, kind=Complex)
    message = "^ComplexWithNoKey: its literals 2j and 10j are not ordered by <, so declare literal_sort_key$"
    with pytest.raises(ValueError, match=message):
        compare_expressions(literal_constant(2j, Complex), literal_constant(10j, Complex))


def test_the_error_of_less_than_is_the_cause_of_the_error_that_asks_for_a_literal_sort_key():
    Complex = declare_kind("ComplexWithACause")
    declare_literal(complex, kind=Complex)
    with pytest.raises(ValueError) as raised:
        compare_expressions(literal_constant(2j, Complex), literal_constant(10j, Complex))
    assert "'<' not supported" in str(raised.value.__cause__)


class Interrupted:
    errors = iter([KeyboardInterrupt, TypeError])

    def __lt__(self, other):
        raise next(self.errors)


def test_an_interrupt_during_less_than_is_not_replaced():
    InterruptedKind = declare_kind("InterruptedKind")
    declare_literal(Interrupted, kind=InterruptedKind)
    with pytest.raises(KeyboardInterrupt):
        compare_expressions(literal_constant(Interrupted(), InterruptedKind), literal_constant(Interrupted(), InterruptedKind))


def test_an_int_and_bytes_in_one_kind_ask_for_a_literal_sort_key():
    Mixed = declare_kind("IntAndBytes")
    declare_literal(int, kind=Mixed)
    declare_literal(bytes, kind=Mixed)
    with pytest.raises(ValueError, match="are not ordered by <, so declare literal_sort_key"):
        compare_expressions(literal_constant(1, Mixed), literal_constant(b"a", Mixed))


def test_an_int_and_a_complex_in_one_kind_ask_for_a_literal_sort_key():
    Mixed = declare_kind("IntAndComplex")
    declare_literal(int, kind=Mixed)
    declare_literal(complex, kind=Mixed)
    with pytest.raises(ValueError, match="are not ordered by <, so declare literal_sort_key"):
        compare_expressions(literal_constant(1j, Mixed), literal_constant(2, Mixed))


def test_keys_that_have_no_less_than_raise():
    Complex = declare_kind("ComplexWithKey")
    declare_literal(complex, kind=Complex, literal_sort_key=lambda value: value)
    with pytest.raises(ValueError, match="^ComplexWithKey: literal_sort_key does not order its literals 1j and 2j$"):
        compare_expressions(literal_constant(1j, Complex), literal_constant(2j, Complex))


class Opaque:
    def __repr__(self):
        return "opaque"


def test_literals_of_a_plain_class_ask_for_a_literal_sort_key():
    OpaqueKind = declare_kind("OpaqueKind")
    declare_literal(Opaque, kind=OpaqueKind)
    with pytest.raises(ValueError, match="^OpaqueKind: its literals opaque and opaque are not ordered by <, so"):
        compare_expressions(literal_constant(Opaque(), OpaqueKind), literal_constant(Opaque(), OpaqueKind))


def test_literal_sort_key_has_to_be_a_function():
    with pytest.raises(TypeError, match="literal_sort_key must be a function"):
        declare_literal(int, kind=declare_kind("KeyIsNotAFunction"), literal_sort_key=3)


def test_what_is_not_an_expression_is_refused():
    with pytest.raises(TypeError):
        compare_expressions(x, 2)


def test_less_than_on_numbers_still_builds_an_expression():
    assert (x < y) == Lt(x, y)


Bag = declare_function("BagForOrder", Many(NumberKind), returns=NumberKind)
register_properties(Bag, is_associative=True, is_commutative=True)
twin, other_twin = declare_constant("twin", NumberKind), declare_constant("twin", NumberKind)
VARIED = [
    two, ten, literal_constant(2, NumberKind), Rational(1, 2), E, pi, twin, other_twin, x, y, symbol("x", NumberKind),
    sin(x), sin(y), Add(x, y), Add(y, x), Add(x, y, 2), Mul(x, y), Bag(), Bag(x), sin(sin(x)),
]


def test_two_expressions_compare_equal_exactly_when_they_are_equal():
    assert all((compare_expressions(a, b) == 0) == (a == b) for a, b in product(VARIED, repeat=2))


def test_swapping_the_two_expressions_negates_the_result():
    assert all(compare_expressions(a, b) == -compare_expressions(b, a) for a, b in product(VARIED, repeat=2))


def test_the_order_is_transitive():
    ordered = in_order(VARIED)
    assert all(compare_expressions(a, b) <= 0 for i, a in enumerate(ordered) for b in ordered[i:])


PRINT_IN_ORDER = """
from functools import cmp_to_key
from exprcore.core import _compare_expressions as compare_expressions, declare_kind, declare_literal, literal_constant
from exprcore_numbers import Add, E, NumberKind, Rational, pi, sin, symbol, symbols
x, y = symbols("x y", NumberKind)
Other = declare_kind("Other")
declare_literal({literals}, kind=Other, literal_sort_key={literal_sort_key})
numbers = [sin(x), Add(y, x), y, pi, literal_constant(10, NumberKind), x, E, Rational(1, 2), sin(y), Add(x, y), literal_constant(2, NumberKind)]
others = [symbol("b", Other), *(literal_constant(value, Other) for value in {values}), symbol("a", Other)]
print(*(sorted(expressions, key=cmp_to_key(compare_expressions)) for expressions in (numbers, others)))
"""


def printed_in_a_fresh_process(hash_seed, **others):
    return subprocess.run(
        [sys.executable, "-c", PRINT_IN_ORDER.format(**others)],
        check=True, capture_output=True, text=True, env={"PYTHONHASHSEED": hash_seed},
    ).stdout


def printed_with_two_different_string_hashes(literals, values, literal_sort_key=None):
    others = dict(literals=literals, values=values, literal_sort_key=literal_sort_key)
    return [printed_in_a_fresh_process(hash_seed, **others) for hash_seed in "12"]


def test_two_fresh_processes_with_different_string_hashes_give_the_same_order():
    first, second = printed_with_two_different_string_hashes("bytes", [b"b", b"a"])
    in_order = "[Rational(1, 2), 2, 10, E, pi, x, y, Add(x, y), Add(y, x), sin(x), sin(y)] [b'a', b'b', a, b]\n"
    assert first == second == in_order


def test_two_fresh_processes_give_the_same_order_of_sets_of_strings_with_a_literal_sort_key():
    values = [frozenset("abcdefghik"), frozenset("abcdefghij")]
    printed = printed_with_two_different_string_hashes("frozenset", values, "sorted")
    assert [text.index("j") < text.index("k") for text in printed] == [True, True]


class Counted:
    printed = 0

    def __init__(self, n):
        self.n = n

    def __lt__(self, other):
        return self.n < other.n

    def __repr__(self):
        Counted.printed += 1
        return f"Counted({self.n})"


def test_ordering_two_literals_does_not_print_them():
    CountedKind = declare_kind("CountedKind")
    declare_literal(Counted, kind=CountedKind)
    assert (compare_expressions(literal_constant(Counted(1), CountedKind), literal_constant(Counted(2), CountedKind)), Counted.printed) == (-1, 0)
