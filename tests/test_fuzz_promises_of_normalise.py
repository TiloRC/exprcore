import operator
import random
from fractions import Fraction
from functools import reduce
from itertools import permutations, product
from math import prod

import pytest

from conftest import subexpressions
from exprcore_numbers import (
    Add, Eq, Gt, Many, Mul, Ne, NumberKind, Pow, declare_function, log, re, sin,
)
from exprcore_numbers._numbers import MAX_BITS
from exprcore.logic import And, Or, false, true
from exprcore.normalising import normalise
from exprcore.properties import declare_properties
from test_fuzz_normalising import Bag, Seq, anything, flat_args, shuffled, tree

x, y, z = (NumberKind(name) for name in "xyz")
n = NumberKind
comparisons = {Eq: operator.eq, Ne: operator.ne, Gt: operator.gt}


def value(e, at):
    if e in (true, false):
        return e == true
    if e.is_literal:
        return Fraction(e.value)
    if e.is_symbol:
        return at[e]
    args = [value(arg, at) for arg in e.args]
    if None in args:
        return None
    if e.head == Add:
        return sum(args, Fraction(0))
    if e.head == Mul:
        return prod(args, start=Fraction(1))
    if e.head == Pow and args[1].denominator == 1:
        return None if args[0] == 0 and args[1] <= 0 else args[0] ** args[1]
    if e.head == log:
        return None if args[0] == 0 else drawn_value(log, args[0])
    if e.head == sin:
        return drawn_value(sin, args[0])
    if e.head == Bag:
        return Fraction(9) if 9 in args else max(without_zeros(args), default=Fraction(0))
    if e.head == Seq:
        return Fraction(9) if 9 in args else [Fraction(0), *without_zeros(args)][-1]
    if e.head == re:
        return args[0]
    if e.head in comparisons:
        return comparisons[e.head](*args)
    if e.head == And:
        return all(args)
    if e.head == Or:
        return any(args)
    raise ValueError(f"no exact value for {e!r}")


def drawn_value(function, argument):
    return Fraction(random.Random(f"{function!r} {argument}").randint(-6, 6), 2)


def without_zeros(values):
    return [v for v in values if v != 0]


def test_value_is_exact_and_is_None_where_there_is_no_value():
    at = {x: Fraction(0), y: Fraction(3)}
    assert value(Add(y, Pow(y, -1)), at) == Fraction(10, 3)
    assert value(log(x), at) is None and value(Pow(x, -1), at) is None and value(Pow(x, 0), at) is None
    assert value(Mul(0, log(x)), at) is None and value(Bag(9, log(x)), at) is None
    assert value(log(y), at) == value(log(Add(y, x)), at) == drawn_value(log, Fraction(3))
    assert value(Bag(0, 2, y, 2), at) == 3 and value(Seq(0, y, 2, 0), at) == 2
    assert value(Bag(2, 9, y), at) == value(Seq(9, y), at) == 9 and value(Bag(), at) == value(Seq(0), at) == 0
    assert value(Or(Ne(x, 0), Gt(re(y), 0)), at) is True and value(Ne(log(x), 0), at) is None


def test_the_values_of_Bag_and_Seq_have_the_properties_declared_for_them():
    numbers = [n(0), n(1), n(-1), n(2), n(9)]
    for f in (Bag, Seq):
        for a, b, c in product(numbers, repeat=3):
            assert value(f(f(a, b), c), {}) == value(f(a, f(b, c)), {}) == value(f(a, b, c), {})
            assert value(f(a, 0), {}) == value(f(0, a), {}) == value(f(a, a), {}) == value(a, {})
            assert value(f(a, 9), {}) == value(f(9, a), {}) == 9
            assert f == Seq or value(f(a, b), {}) == value(f(b, a), {})


def atom(rng):
    return rng.choice([x, y, z, x, y, n(0), n(0), n(1), n(-1), n(2), n(9)])


def power(rng):
    return Pow(tree(rng, 2, atom, valued_heads), rng.choice([x, y, n(-2), n(-1), n(0), n(1), n(2)]))


def atom_or_power(rng):
    return power(rng) if rng.random() < 0.3 else atom(rng)


valued_heads = [Add, Mul, Mul, Bag, Seq, log, sin]


def valued(rng):
    return tree(rng, 3, atom_or_power, valued_heads)


def points(rng):
    return [{s: Fraction(rng.choice([0, 0, 1, -1, 2, 9])) for s in (x, y, z)} for _ in range(4)]


@pytest.mark.fuzz
def test_an_expression_that_has_no_value_at_a_point_does_not_get_one(fuzz):
    def holds(e, rng):
        normal = normalise(e)
        for at in points(rng):
            if value(e, at) is None and value(normal, at) is not None:
                return f"normalises to {normal!r}, which has the value {value(normal, at)} at {at}"
        return True

    fuzz.check(valued, holds)


def test_zero_times_log_of_x_has_no_value_where_x_is_zero_and_its_normal_form_has_none_either():
    e, at = Mul(0, log(x)), {x: Fraction(0)}
    assert value(e, at) is None and value(normalise(e), at) is None


@pytest.mark.fuzz
def test_an_expression_that_has_a_value_at_a_point_keeps_it(fuzz):
    def holds(e, rng):
        normal = normalise(e)
        for at in points(rng):
            if value(e, at) is not None and value(normal, at) != value(e, at):
                return f"normalises to {normal!r}: {value(normal, at)}, not {value(e, at)}, at {at}"
        return True

    fuzz.check(valued, holds)


def test_a_sum_with_a_zero_a_one_and_a_reciprocal_keeps_its_value():
    e, at = Add(Mul(x, 1), 0, Pow(y, -1)), {x: Fraction(2), y: Fraction(4)}
    assert normalise(e) != e and value(e, at) == value(normalise(e), at) == Fraction(9, 4)


def near_the_size_limit(rng):
    numbers = [n(0), n(0), n(1), n(2 ** (MAX_BITS - 1)), n(2 ** (MAX_BITS - 1))]
    return rng.choice([Add, Add, Mul])(*(rng.choice(numbers) for _ in range(rng.randint(2, 4))))


def anything_or_near_the_size_limit(rng):
    return rng.choice([anything, near_the_size_limit])(rng)


@pytest.mark.fuzz
@pytest.mark.xfail(strict=True, reason=(
    "test_normalising_a_sum_near_the_size_limit_twice_is_normalising_it_once fails"
))
def test_normalising_twice_is_normalising_once(fuzz):
    def holds(e, rng):
        once = normalise(e)
        twice = normalise(once)
        return twice == once or f"{once!r} normalises again to {twice!r}"

    fuzz.check(anything_or_near_the_size_limit, holds)


@pytest.mark.xfail(strict=True, reason=(
    "three literals are added up only if four times the largest is within the limit, two if "
    "twice the largest is: the 0 is removed, and only then are the two that are left added up"
))
def test_normalising_a_sum_near_the_size_limit_twice_is_normalising_it_once():
    once = normalise(Add(0, 1, 2 ** (MAX_BITS - 1)))
    assert normalise(once) == once


def same_normal_form(e, other):
    a, b = normalise(e), normalise(other)
    return a == b or f"{other!r} normalises to {b!r}, but {e!r} to {a!r}"


@pytest.mark.fuzz
def test_writing_the_arguments_of_a_commutative_function_in_another_order_gives_the_same_result(fuzz):
    fuzz.check(anything, lambda e, rng: same_normal_form(e, shuffled(e, rng)))


def test_a_product_written_in_two_orders_gives_the_same_result():
    assert normalise(Mul(y, 2, x)) == normalise(Mul(x, y, 2))


def bracketed_by(join, e):
    if e.is_atom:
        return e
    if not e.head.properties.is_associative:
        return e.head(*(bracketed_by(join, arg) for arg in e.args))
    return join(e.head, [bracketed_by(join, arg) for arg in flat_args(e.head, e)])


def flat(f, args):
    return f(*args)


def nested_from_the_left(f, args):
    return f(*args) if len(args) < 3 else reduce(f, args)


def nested_from_the_right(f, args):
    return f(*args) if len(args) < 3 else reduce(lambda nest, arg: f(arg, nest), reversed(args))


def test_the_three_ways_to_bracket_a_sum_of_three():
    e = Add(x, Add(y, z))
    assert bracketed_by(flat, e) == Add(x, y, z)
    assert bracketed_by(nested_from_the_left, e) == Add(Add(x, y), z)
    assert bracketed_by(nested_from_the_right, e) == Add(x, Add(y, z))


@pytest.mark.fuzz
@pytest.mark.xfail(strict=True, reason="test_a_sum_bracketed_in_three_ways_gives_the_same_result fails")
def test_bracketing_the_arguments_of_an_associative_function_differently_gives_the_same_result(fuzz):
    def holds(e, rng):
        for join in (nested_from_the_left, nested_from_the_right):
            outcome = same_normal_form(bracketed_by(flat, e), bracketed_by(join, e))
            if outcome is not True:
                return outcome
        return True

    fuzz.check(anything, holds)


@pytest.mark.xfail(strict=True, reason=(
    "number literals are added up only where every argument of a node is one: Add(1, 1) is "
    "such a node, Add(1, 1, x) and Add(1, x) are not"
))
def test_a_sum_bracketed_in_three_ways_gives_the_same_result():
    assert normalise(Add(Add(1, 1), x)) == normalise(Add(1, 1, x)) == normalise(Add(1, Add(1, x)))


declared_values = [("identity_element", 0), ("absorbing_element", 9), ("is_idempotent", True)]
orders = list(permutations(declared_values))


def declared_in_each_order(name, parameters, **properties):
    functions = []
    for i, order in enumerate(orders):
        functions.append(declare_function(f"{name}{i}", *parameters, returns=NumberKind, domain=true))
        declare_properties(functions[i], **properties, **dict(order))
    return functions


sets = declared_in_each_order("PromisedSet", [Many(NumberKind)], is_associative=True, is_commutative=True)
rows = declared_in_each_order("PromisedRow", [Many(NumberKind)], is_associative=True)
pairs = declared_in_each_order("PromisedPair", [NumberKind, NumberKind], is_commutative=True)
twos = declared_in_each_order("PromisedTwo", [NumberKind, NumberKind])


def declared_in_order(i, e):
    if e.is_atom:
        return e
    other = {functions[0]: functions[i] for functions in (sets, rows, pairs, twos)}
    return other.get(e.head, e.head)(*(declared_in_order(i, arg) for arg in e.args))


def with_each_property(rng):
    def leaf(rng):
        return rng.choice([x, y, z, x, n(0), n(0), n(9), n(9), n(1), log(x), log(y), sin(x)])

    return tree(rng, 4, leaf, [sets[0], rows[0], pairs[0], twos[0], sets[0], rows[0], Add, Mul, Pow, sin])


@pytest.mark.fuzz
def test_the_order_in_which_the_properties_of_a_function_were_declared_does_not_change_the_result(fuzz):
    def holds(e, rng):
        for known in (None, lambda condition: True):
            normal = normalise(e, known)
            for i in range(len(orders)):
                other = normalise(declared_in_order(i, e), known)
                if other != declared_in_order(i, normal):
                    return f"{declared_in_order(i, e)!r} normalises to {other!r}, but {e!r} to {normal!r}"
        return True

    fuzz.check(with_each_property, holds)


def test_a_function_declared_with_its_properties_in_any_of_the_six_orders_uses_all_three():
    assert [list(dict(f.properties))[-3:] for f in sets] == [[name for name, _ in order] for order in orders]
    assert [normalise(f(0, x, x)) for f in sets] == [x] * 6
    assert [normalise(f(x, 9, 0, y)) for f in sets] == [n(9)] * 6


def argument_with_the_head_of_its_node(e):
    for node in subexpressions(e):
        if not node.is_atom and node.head.properties.is_associative:
            for arg in node.args:
                if not arg.is_atom and arg.head == node.head:
                    return arg
    return None


@pytest.mark.fuzz
def test_no_argument_in_a_result_has_the_associative_head_of_its_own_node(fuzz):
    def holds(e, rng):
        normal = normalise(e)
        arg = argument_with_the_head_of_its_node(normal)
        return arg is None or f"normalises to {normal!r}, where {arg!r} is an argument of its own head"

    fuzz.check(anything, holds)


def test_a_sum_that_appears_inside_a_sum_only_once_its_product_with_one_is_gone_is_merged():
    e = Add(x, Mul(1, Add(y, z)))
    assert argument_with_the_head_of_its_node(Add(x, Add(y, z))) == Add(y, z)
    assert argument_with_the_head_of_its_node(normalise(e)) is None


def conditions_that_hold(at):
    return lambda condition: value(condition, at) is True


@pytest.mark.fuzz
def test_telling_normalise_what_holds_at_a_point_neither_adds_nor_removes_nor_changes_the_value_there(fuzz):
    def holds(e, rng):
        for at in points(rng):
            normal = normalise(e, conditions_that_hold(at))
            if value(normal, at) != value(e, at):
                return f"normalises to {normal!r}: {value(normal, at)}, not {value(e, at)}, at {at}"
        return True

    fuzz.check(valued, holds)


def test_zero_times_log_of_x_becomes_zero_only_when_told_what_holds_where_x_is_not_zero():
    e, two, zero = Mul(0, log(x)), {x: Fraction(2)}, {x: Fraction(0)}
    assert normalise(e, conditions_that_hold(two)) == n(0) and value(e, two) == 0
    assert normalise(e, conditions_that_hold(zero)) == e and value(e, zero) is None
