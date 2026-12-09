import hashlib
import operator
import random
from fractions import Fraction
from functools import cmp_to_key

import pytest

from exprcore.assumptions import true
from exprcore.core import FunctionKind, Lambda, declare_constant, declare_kind
from exprcore.core._compiled import (
    _compare_expressions,
    _compare_expressions_walking,
    _order_key,
)
from exprcore_logic import And, Not, Or
from exprcore_numbers import Add, BoolKind, Mul, NumberKind, Pow, Rational, cos, declare_function, sin

SEED = 20261209
X = NumberKind("x")
LONG = "a_name_long_enough_to_fill_the_key_on_its_own_"
NAMES = ["x", "y", "z", "a", "", "a\x00", "a\x01", "a\x00b", "é", "日本", LONG + "1", LONG + "2", LONG + "10"]
INTEGERS = [
    0, 1, -1, 2, 95, 96, -96, -97, 255, 256, -255, -256, 10**18, -(10**18),
    2**63, -(2**63), 2**127 - 1, 2**127, -(2**127), -(2**127) - 1, 2**128, -(2**128),
    2**200, 2**200 + 1, -(2**200), -(2**200) - 1, 2**201,
]

NumToNum = FunctionKind((NumberKind,), NumberKind)
NumNumToNum = FunctionKind((NumberKind, NumberKind), NumberKind)
same_name_function = declare_function("f", NumberKind, returns=NumberKind, domain=true)
same_name_again = declare_function("f", NumberKind, returns=NumberKind, domain=true)
long_function = declare_function(LONG + "function", NumberKind, NumberKind, returns=NumberKind, domain=true)
pi_like = declare_constant("Pi_like", NumberKind)
f_symbol, g_symbol = NumToNum("f"), NumToNum("g")
f_symbol_of_two = NumNumToNum("f")

Reversed = declare_kind("Reversed", literals=int, literal_sort_key=lambda value: -value)
Mixed = declare_kind("Mixed", literals=(int, bool, float))


def rational_near(rng):
    whole, digits = rng.randint(-5, 5), rng.randint(1, 30)
    return Rational(whole * 10**digits + rng.choice([-1, 1]), 10**digits)


def number_atom(rng):
    choice = rng.randrange(8)
    if choice == 0:
        return NumberKind(rng.choice(NAMES))
    if choice == 1:
        return NumberKind(rng.choice(INTEGERS))
    if choice == 2:
        return NumberKind(rng.randint(-300, 300))
    if choice == 3:
        return rational_near(rng)
    if choice == 4:
        return NumberKind(Fraction(rng.randint(-50, 50), rng.randint(1, 50)))
    if choice == 5:
        return pi_like
    return NumberKind(rng.choice("xyz"))


def number_expression(rng, depth):
    if depth == 0 or rng.random() < 0.3:
        return number_atom(rng)
    choice = rng.randrange(9)
    smaller = depth - 1
    if choice == 0:
        return Add(*(number_expression(rng, smaller) for _ in range(rng.randint(0, 4))))
    if choice == 1:
        return Mul(rng.randint(-3, 3), *(number_expression(rng, smaller) for _ in range(rng.randint(0, 2))))
    if choice == 2:
        return Pow(number_expression(rng, smaller), number_expression(rng, smaller))
    if choice == 3:
        return rng.choice([sin, cos, same_name_function, same_name_again])(number_expression(rng, smaller))
    if choice == 4:
        return long_function(number_expression(rng, smaller), number_expression(rng, smaller))
    if choice == 5:
        return rng.choice([f_symbol, g_symbol])(number_expression(rng, smaller))
    if choice == 6:
        return Lambda(NumberKind(rng.choice("xy")), number_expression(rng, smaller))(number_expression(rng, smaller))
    if choice == 7:
        return sin(sin(sin(sin(number_expression(rng, smaller)))))
    return left_nested(rng.randint(5, 40), number_atom(rng), rng.choice([Add, Mul]))


def left_nested(depth, inner, head=Add):
    e = inner
    for _ in range(depth):
        e = head(e, X)
    return e


def bool_expression(rng, depth):
    if depth == 0 or rng.random() < 0.4:
        return BoolKind(rng.choice([True, False, "p", "q", LONG]))
    head = rng.choice([And, Or, Not])
    if head is Not:
        return Not(bool_expression(rng, depth - 1))
    return head(*(bool_expression(rng, depth - 1) for _ in range(rng.randint(0, 3))))


def other_expressions():
    yield f_symbol_of_two(NumberKind("x"), NumberKind("y"))
    yield f_symbol(NumberKind("x"))
    for value in (-3, 0, 2, 7):
        yield Reversed(value)
        yield Mixed(value)
    yield from (Mixed(True), Mixed(False), Mixed(1.0), Mixed(0.5), Mixed("m"), Reversed("r"))


def generated():
    rng = random.Random(SEED)
    numbers = [number_expression(rng, rng.randint(0, 6)) for _ in range(3000)]
    numbers += [Add(sin(sin(NumberKind(LONG + str(i)))), i) for i in range(50)]
    numbers += [left_nested(60, NumberKind(name)) for name in NAMES]
    numbers += [Mul(n, NumberKind(name)) for n in INTEGERS for name in "xy"]
    bools = [bool_expression(rng, rng.randint(0, 4)) for _ in range(300)]
    return numbers, bools, list(other_expressions())


def outcome(compare, a, b):
    try:
        return compare(a, b)
    except (TypeError, ValueError) as error:
        return type(error), str(error)


def decided_by_keys(a, b):
    (key_a, complete_a), (key_b, complete_b) = _order_key(a), _order_key(b)
    shared = min(len(key_a), len(key_b))
    if key_a[:shared] != key_b[:shared]:
        return -1 if key_a[:shared] < key_b[:shared] else 1
    if complete_a and complete_b and len(key_a) == len(key_b):
        return 0
    return None


def pairs():
    numbers, bools, others = generated()
    rng = random.Random(SEED + 1)
    everything = numbers + bools + others
    for a in everything:
        yield a, a
        for _ in range(8):
            yield a, rng.choice(everything)
    for group in (numbers[:300], bools[:100], others):
        for a in group:
            for b in group:
                yield a, b


RECORDED_AT_2116F13 = (131153, "c64660a5d010ec6d28ebd9bded1ace6df3fafc42083a74d960e4ed91c89fe4c2")


def recorded(compare, a, b):
    try:
        return repr(compare(a, b))
    except Exception as error:
        return type(error).__name__


def test_order_and_equality_are_those_recorded_before_the_keys():
    digest, count = hashlib.sha256(), 0
    for a, b in pairs():
        digest.update(f"{recorded(_compare_expressions, a, b)} {recorded(operator.eq, a, b)}\n".encode())
        count += 1
    assert (count, digest.hexdigest()) == RECORDED_AT_2116F13


def test_keys_never_disagree_with_the_comparison():
    settled = compared = 0
    for a, b in pairs():
        walked = outcome(_compare_expressions_walking, a, b)
        assert outcome(_compare_expressions, a, b) == walked, (a, b)
        decided = decided_by_keys(a, b)
        if a.kind == b.kind:
            compared += 1
            settled += decided is not None
        if decided is not None and a.kind == b.kind:
            assert decided == walked, (a, b)
    assert compared > 100_000
    assert settled > compared // 2


def test_sorting_with_keys_gives_the_order_of_the_walk():
    numbers, bools, _ = generated()
    rng = random.Random(SEED + 2)
    for group in (numbers, bools):
        rng.shuffle(group)
        assert sorted(group, key=cmp_to_key(_compare_expressions)) == sorted(
            group, key=cmp_to_key(_compare_expressions_walking)
        )


def test_equal_expressions_built_differently_have_equal_keys():
    x = NumberKind("x")
    built = [
        (Mul(2, x), Mul(NumberKind(2), NumberKind("x"))),
        (NumberKind(Fraction(4, 2)), NumberKind(2)),
        (left_nested(50, x), left_nested(50, NumberKind("x"))),
        (Add(sin(x), 2**200), Add(sin(NumberKind("x")), 2**199 * 2)),
    ]
    for a, b in built:
        assert _order_key(a) == _order_key(b)
        assert _compare_expressions(a, b) == 0


def test_keys_that_share_their_sixteen_bytes_fall_back_to_the_walk():
    a, b = (Add(sin(sin(NumberKind(LONG + suffix))), 1) for suffix in "12")
    (key_a, complete_a), (key_b, complete_b) = _order_key(a), _order_key(b)
    assert key_a == key_b and len(key_a) == 16 and not complete_a and not complete_b
    assert _compare_expressions(a, b) == -1


def test_a_function_symbol_of_two_kinds_is_still_refused():
    x = NumberKind("x")
    a, b = Add(f_symbol(x), 1), Add(f_symbol_of_two(x, x), 2)
    with pytest.raises(TypeError, match="have different kinds and are not ordered"):
        _compare_expressions(a, b)


def test_true_and_one_of_a_kind_with_both_are_still_refused():
    with pytest.raises(ValueError, match="are not ordered by <"):
        _compare_expressions(Mixed(True), Mixed(1))
    assert _compare_expressions(Mixed(True), Mixed(2)) == -1


def test_declarations_have_whole_keys_in_the_order_of_their_names_and_declarations():
    Declared = declare_kind("Declared")
    names = [f"lab_{i:03d}" for i in range(80, 0, -1)] + ["m", "m\x00", "m\x01", "", "é"] * 120
    constants = [declare_constant(name, Declared) for name in names]
    assert all(_order_key(c)[1] for c in constants)
    by_key = sorted(constants, key=lambda c: _order_key(c)[0])
    walked = sorted(constants, key=cmp_to_key(_compare_expressions_walking))
    assert [id(c) for c in by_key] == [id(c) for c in walked]


def test_a_failed_allocation_while_building_a_wide_integer_does_not_change_its_order_or_hash():
    testcapi = pytest.importorskip("_testcapi")
    if not hasattr(testcapi, "set_nomemory"):
        pytest.skip("_testcapi.set_nomemory is missing")
    Wide = declare_kind("Wide", literals=int)
    for value, other in ((2**100, 2**120), (-(2**100), -(2**120)), (2**200, 2**100), (-(2**127), 2**64)):
        expected = _compare_expressions(Wide(value), Wide(other))
        for start in range(40):
            testcapi.set_nomemory(start, start + 1)
            try:
                built = Wide(value)
            except MemoryError:
                continue
            finally:
                testcapi.remove_mem_hooks()
            assert _compare_expressions(built, Wide(other)) == expected, (value, start)
            assert hash(built) == hash(Wide(value))


def test_keys_of_deep_expressions_are_built_without_recursion():
    x, y = NumberKind("x"), NumberKind("y")
    deep_sum, deep_product = left_nested(100_000, x), left_nested(100_000, x, Mul)
    assert len(_order_key(deep_sum)[0]) == 16
    assert _compare_expressions(deep_sum, deep_product) == -1
    assert _compare_expressions(Add(y, deep_sum), Add(x, deep_sum)) == 1
    assert left_nested(100_000, x) == deep_sum
