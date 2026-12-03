import random
from collections import Counter

import pytest

from exprcore.assumptions import false, true
from exprcore.core import Lambda, Many, declare_constant, declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore.normalising._streaming import _normalise_streaming
from exprcore_logic import And, Or
from exprcore_numbers import Add, BoolKind, Mul, Ne, NumberKind, Pow, Rational, declare_function, log, sin

x, y, z = (NumberKind(name) for name in "xyz")
p, q = BoolKind("p"), BoolKind("q")
n = NumberKind
PROPERTIES = ["is_associative", "is_commutative", "identity_element", "absorbing_element", "repetition"]
SHARES = {
    "is_associative": 0.57, "is_commutative": 0.3, "identity_element": 0.2, "absorbing_element": 0.24,
    "repetition": 0.26,
}
DIFFERING = 20


def yes(condition):
    return True


def cannot_tell(condition):
    return None


def x_is_not_zero(condition):
    return condition == Ne(x, 0)


ASKS = [None, yes, x_is_not_zero, cannot_tell]

Bag = declare_function("StreamBag", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(
    Bag, is_associative=True, is_commutative=True, is_idempotent=True, identity_element=0, absorbing_element=9,
)
Heap = declare_function("StreamHeap", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Heap, is_associative=True, is_commutative=True, absorbing_element=9)
Word = declare_kind("StreamWord")
a, b, word = Word("a"), Word("b"), Word("word")
empty, void = declare_constant("stream_empty", Word), declare_constant("stream_void", Word)
Tally = declare_function("StreamTally", Many(Word), returns=Word, domain=true)
Times = declare_function("StreamTimes", NumberKind("times"), word, returns=Word, domain=true)
declare_properties(
    Tally, is_associative=True, is_commutative=True, identity_element=empty, absorbing_element=void,
    repetition=Times(2, word),
)
Gaussian = declare_kind(
    "StreamGaussian", literals=complex, convert={int: complex}, literal_sort_key=lambda value: (value.real, value.imag),
)
g, count = Gaussian("g"), Gaussian("count")
Turn = declare_function("StreamTurn", count, g, returns=Gaussian, domain=true)
Sum = declare_function("StreamSum", Many(Gaussian), returns=Gaussian, domain=true)
declare_properties(Sum, is_associative=True, is_commutative=True, repetition=Lambda((count, g), Turn(count, g)))

NUMBER_LEAVES = [x, y, z, x, y, n(0), n(1), n(2), n(-1), n(9), Rational(1, 2), log(x), log(y), sin(x)]
COLLIDING_LEAVES = [
    x, y, x, n(0), n(1), n(2), n(-1), Mul(x, y), Pow(x, 2), Pow(Mul(x, y), 2), Pow(Mul(x, y), -1),
    Pow(Pow(x, 2), -1), Pow(Pow(x, 2), 3), Mul(2, x), Mul(-1, x), Mul(2, x, y), Mul(-1, x, y), log(x),
    Mul(-1, log(x)), Pow(log(x), -1), Add(x, y), Mul(-1, Add(x, y)),
]
EXPONENTS = [n(2), n(-1), n(3), n(-2), n(0), n(1), y, Rational(1, 2)]
ARITIES = [0, 1, 2, 2, 3, 3, 4, 5]


def number(rng, depth, leaves, heads):
    if depth == 0 or rng.random() < 0.3:
        return rng.choice(leaves)
    kind = rng.random()
    if kind < 0.8:
        return rng.choice(heads)(*(number(rng, depth - 1, leaves, heads) for _ in range(rng.choice(ARITIES))))
    if kind < 0.95:
        return Pow(number(rng, depth - 1, leaves, heads), rng.choice(EXPONENTS))
    return rng.choice([sin, log])(number(rng, depth - 1, leaves, heads))


def boolean(rng, depth):
    if depth == 0 or rng.random() < 0.3:
        return rng.choice([p, q, p, true, false])
    return rng.choice([And, Or])(*(boolean(rng, depth - 1) for _ in range(rng.choice(ARITIES))))


def words(rng, depth):
    if depth == 0 or rng.random() < 0.3:
        return rng.choice([a, b, a, empty, void, Times(2, a), Times(-1, a), Times(3, b), Times(-3, b)])
    return Tally(*(words(rng, depth - 1) for _ in range(rng.choice(ARITIES))))


def turns(rng, depth):
    if depth == 0 or rng.random() < 0.3:
        return rng.choice([g, Gaussian("h"), Turn(1j, g), Turn(-1j, g), Turn(2, g), Turn(-1, Gaussian("h"))])
    return Sum(*(turns(rng, depth - 1) for _ in range(rng.choice(ARITIES))))


GENERATORS = [
    lambda rng: number(rng, 4, NUMBER_LEAVES, [Add, Mul, Add, Mul, Bag, Heap]),
    lambda rng: number(rng, 4, COLLIDING_LEAVES, [Add, Mul]),
    lambda rng: boolean(rng, 4),
    lambda rng: words(rng, 3),
    lambda rng: turns(rng, 3),
]


def cases(count, seed=20261202):
    rng = random.Random(seed)
    return [(GENERATORS[i % len(GENERATORS)](rng), ASKS[i % len(ASKS)]) for i in range(count)]


def colliding_cases(count, seed=3):
    rng = random.Random(seed)
    return [(GENERATORS[1](rng), ASKS[i % len(ASKS)]) for i in range(count)]


def outcome(function, e, ask, **options):
    try:
        return function(e, ask, **options)
    except RecursionError:
        raise
    except Exception as error:
        return type(error), str(error)


def shuffled(e, rng):
    if e.is_atom:
        return e
    args = [shuffled(arg, rng) for arg in e.args]
    if e.head.properties.is_commutative:
        rng.shuffle(args)
    return e.head(*args)


def nested_on_the_left(e, rng):
    if e.is_atom:
        return e
    args = [nested_on_the_left(arg, rng) for arg in e.args]
    if e.head.properties.is_associative and len(args) > 2 and rng.random() < 0.8:
        cut = rng.randrange(2, len(args))
        return e.head(nested_on_the_left(e.head(*args[:cut]), rng), *args[cut:])
    return e.head(*args)


def test_each_property_changes_the_result_in_a_fifth_of_the_cases_or_more():
    changes = Counter()
    found = cases(1500)
    for e, ask in found:
        full = outcome(normalise, e, ask)
        changes.update(
            name for name in PROPERTIES if outcome(normalise, e, ask, without_properties=[name]) != full
        )
    assert {name: round(changes[name] / len(found), 2) for name in PROPERTIES} == SHARES
    assert min(changes.values()) >= len(found) / 5


def test_the_result_is_what_normalise_gives_where_what_a_count_writes_is_left_as_written():
    for e, ask in cases(6000) + colliding_cases(4000):
        assert outcome(_normalise_streaming, e, ask, pushes_again=False) == outcome(normalise, e, ask), e


def test_a_function_nested_in_its_own_first_argument_gives_what_normalise_gives():
    rng = random.Random(11)
    for e, ask in cases(3000) + colliding_cases(2000):
        e = nested_on_the_left(e, rng)
        assert outcome(_normalise_streaming, e, ask, pushes_again=False) == outcome(normalise, e, ask), e


def test_pushing_again_what_a_count_writes_differs_from_normalise_in_20_of_10000_cases():
    found = cases(6000) + colliding_cases(4000)
    differing = [(e, ask) for e, ask in found if outcome(_normalise_streaming, e, ask) != outcome(normalise, e, ask)]
    assert len(differing) == DIFFERING
    for e, ask in differing:
        result = _normalise_streaming(e, ask)
        assert _normalise_streaming(result, ask) is result


@pytest.mark.parametrize("e, ask, as_normalise, pushed_again", [
    (Add(x, Mul(-1, x)), None, n(0), n(0)),
    (Add(x, Mul(-1, x), y), None, y, y),
    (Add(log(x), Mul(-1, log(x))), None, Mul(0, log(x)), Mul(0, log(x))),
    (Add(log(x), Mul(-1, log(x))), x_is_not_zero, n(0), n(0)),
    (Mul(Pow(x, 2), Pow(x, -2)), None, Mul(Pow(x, -2), Pow(x, 2)), Mul(Pow(x, -2), Pow(x, 2))),
    (Mul(Pow(x, 2), Pow(x, -2)), yes, n(1), n(1)),
    (Add(z, Mul(2, Add(x, y)), Mul(-1, Add(x, y))), None, Add(z, Add(x, y)), Add(x, y, z)),
    (Mul(Pow(Mul(x, y), 2), Pow(Mul(x, y), -1), x), yes, Mul(x, Mul(x, y)), Mul(y, Pow(x, 2))),
    (Mul(x, Pow(Pow(x, 2), 3), Pow(Pow(x, 2), -2)), yes, Mul(x, Pow(x, 2)), Pow(x, 3)),
    (Mul(Pow(x, y), Pow(x, 2)), yes, Mul(Pow(x, 2), Pow(x, y)), Mul(Pow(x, 2), Pow(x, y))),
    (Mul(x, Pow(x, y), Pow(x, y)), yes, Mul(x, Pow(Pow(x, y), 2)), Mul(x, Pow(Pow(x, y), 2))),
    (Tally(a, Times(-1, a), b), None, b, b),
    (Tally(a, Times(2, a), Times(-3, a)), None, empty, empty),
    (Sum(g, Turn(1j, g)), None, Turn(1 + 1j, g), Turn(1 + 1j, g)),
])
def test_a_count_of_zero_a_count_of_one_and_a_count_that_is_not_a_literal(e, ask, as_normalise, pushed_again):
    assert normalise(e, ask) == as_normalise
    assert _normalise_streaming(e, ask, pushes_again=False) == as_normalise
    assert _normalise_streaming(e, ask) == pushed_again


def test_the_order_in_which_arguments_arrive_does_not_change_the_result():
    rng = random.Random(7)
    for e, ask in cases(2000) + colliding_cases(1000):
        assert outcome(_normalise_streaming, shuffled(e, rng), ask) == outcome(_normalise_streaming, e, ask), e


def test_a_result_is_returned_as_it_is_when_it_is_normalised_again():
    for e, ask in cases(2000) + colliding_cases(1000):
        result = outcome(_normalise_streaming, e, ask)
        if not isinstance(result, tuple):
            assert _normalise_streaming(result, ask) is result, e


def test_ten_thousand_arguments():
    symbols = [n(f"w{i:05}") for i in range(10_000)]
    mixed = symbols[:]
    random.Random(1).shuffle(mixed)
    assert _normalise_streaming(Add(*mixed)) == Add(*symbols) == normalise(Add(*mixed))
    assert _normalise_streaming(Add(*reversed(symbols), 0)) == Add(*symbols)
    assert _normalise_streaming(Add(*[x] * 10_000)) == Mul(10_000, x)
    few = _normalise_streaming(Add(*(symbols[i % 100] for i in range(10_000))))
    assert few == Add(*(Mul(100, symbol) for symbol in symbols[:100]))
    assert _normalise_streaming(Bag(*mixed, *mixed)) == Bag(*symbols)


def test_a_sum_built_with_the_plus_sign_one_term_at_a_time():
    symbols = [n(f"w{i:03}") for i in range(300)]
    total = symbols[-1]
    for symbol in reversed(symbols[:-1]):
        total = total + symbol
    assert _normalise_streaming(total) == Add(*symbols) == normalise(total)


def test_a_nest_too_deep_for_normalise_is_walked_or_refused_with_a_recursion_error():
    deep = x
    for _ in range(5000):
        deep = sin(deep)
    with pytest.raises(RecursionError):
        normalise(deep)
    try:
        assert _normalise_streaming(deep) is deep
    except RecursionError:
        pass


def test_what_is_not_an_expression_is_refused():
    with pytest.raises(TypeError, match="normalise expects an expression, got 3"):
        _normalise_streaming(3)
