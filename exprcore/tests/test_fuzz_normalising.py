import cmath
from fractions import Fraction
from functools import cmp_to_key
from itertools import combinations, groupby, product

import pytest

from exprcore.assumptions import _has_a_value, evaluate, false, true
from exprcore.core import _compare_expressions
from exprcore.normalising import bottom_up_every_node, declare_properties, normalise
from exprcore_logic import And, Not, Or
from exprcore_numbers import (
    Add,
    BoolKind,
    Eq,
    Ge,
    Gt,
    IsInteger,
    Lambda,
    Le,
    Lt,
    Many,
    Mul,
    Ne,
    NumberKind,
    Pow,
    Rational,
    declare_function,
    log,
    re,
    sin,
)

pytestmark = pytest.mark.fuzz

x, y, z = (NumberKind(name) for name in "xyz")
p, q, r = (BoolKind(name) for name in "pqr")
n = NumberKind
one_copy = Lambda((NumberKind("count"), NumberKind("a")), NumberKind("a"))


def head(name, kind=NumberKind):
    return declare_function(name, Many(kind), returns=kind, domain=true)


Bag = head("FuzzBag")
declare_properties(
    Bag, is_associative=True, is_commutative=True, identity_element=0, absorbing_element=9,
    repetition=one_copy,
)
Seq = head("FuzzSeq")
declare_properties(
    Seq, is_associative=True, identity_element=0, absorbing_element=9, repetition=one_copy,
)
Cat = head("FuzzCat")
declare_properties(Cat, is_associative=True, identity_element=0)
Pair = declare_function("FuzzPair", NumberKind, NumberKind, returns=NumberKind, domain=true)
declare_properties(
    Pair, is_commutative=True, identity_element=0, absorbing_element=1, repetition=one_copy,
)
Plain = head("FuzzPlain")
Max = head("FuzzMax")
declare_properties(
    Max, is_associative=True, is_commutative=True, identity_element=0, repetition=one_copy,
)
Xor = head("FuzzXor", BoolKind)
declare_properties(Xor, is_associative=True, is_commutative=True, identity_element=false)


def tree(rng, depth, leaf, heads):
    if depth == 0 or rng.random() < 0.25:
        return leaf(rng)
    f = rng.choice(heads)
    arity = len(f.kind.inputs) if f.kind.inputs[0].family is not Many else rng.choice([0, 1, 2, 2, 3, 3, 4])
    return f(*(tree(rng, depth - 1, leaf, heads) for _ in range(arity)))


def number_leaf(rng):
    return rng.choice([x, y, z, x, y, n(0), n(1), n(2), n(9)])


def partial_leaf(rng):
    return rng.choice([x, y, z, n(0), n(1), n(2), n(9), log(x), log(y), sin(x)])


total_heads = [Add, Mul, Bag, Seq, Cat, Pair, Plain, Max, sin]
number_heads = [*total_heads, Pow]


def anything(rng):
    if rng.random() < 0.3:
        return tree(rng, 3, boolean_leaf, [And, Or, Xor, Not])
    return tree(rng, 4, partial_leaf, number_heads)


def boolean_leaf(rng):
    if rng.random() < 0.15:
        return Lt(tree(rng, 2, partial_leaf, number_heads), tree(rng, 1, partial_leaf, number_heads))
    return rng.choice([p, q, r, true, false])


def total(rng):
    return tree(rng, 4, number_leaf, total_heads)


def flat_args(f, e):
    if e.is_atom or e.head != f:
        return [e]
    return [leaf for arg in e.args for leaf in flat_args(f, arg)]


def shuffled(e, rng):
    if e.is_atom:
        return e
    args = [shuffled(arg, rng) for arg in e.args]
    if e.head.properties.is_commutative:
        rng.shuffle(args)
    return e.head(*args)


def bracketed(f, args, rng):
    if len(args) <= 2 or rng.random() < 0.3:
        return f(*args)
    i = rng.randrange(len(args) - 1)
    j = rng.randrange(i + 2, len(args) + 1)
    if j - i == len(args):
        return f(*args)
    return bracketed(f, [*args[:i], f(*args[i:j]), *args[j:]], rng)


def rebracketed(e, rng):
    if e.is_atom:
        return e
    if e.head.properties.is_associative:
        args = [rebracketed(arg, rng) for arg in flat_args(e.head, e)]
        if rng.random() < 0.2:
            args.insert(rng.randrange(len(args) + 1), e.head())
        return bracketed(e.head, args, rng)
    return e.head(*(rebracketed(arg, rng) for arg in e.args))


def same_normal_form(e, other):
    a, b = normalise(e), normalise(other)
    return a == b or f"{other!r} normalises to {b!r}, not {a!r}"


def test_shuffling_commutative_arguments_keeps_the_normal_form(fuzz):
    fuzz.check(anything, lambda e, rng: same_normal_form(e, shuffled(e, rng)))


def test_rebracketing_associative_arguments_keeps_the_normal_form(fuzz):
    fuzz.check(total, lambda e, rng: same_normal_form(e, rebracketed(shuffled(e, rng), rng)))


@pytest.mark.xfail(reason="test_an_absorbing_element_inside_brackets_erases_more_when_every_node_is_handled fails")
def test_rebracketing_keeps_the_normal_form_with_arguments_without_a_value(fuzz):
    fuzz.check(anything, lambda e, rng: same_normal_form(e, rebracketed(e, rng)))


def test_normalising_twice_is_normalising_once(fuzz):
    def holds(e, rng):
        once = normalise(e)
        twice = normalise(once)
        return twice == once or f"{once!r} normalises again to {twice!r}"

    fuzz.check(anything, holds)


def sequence_leaf(rng):
    return tree(rng, 2, number_leaf, [Add, Mul, Bag, Pair, Plain, sin])


def cat_and_leaves(rng):
    leaves = [sequence_leaf(rng) for _ in range(rng.randint(0, 6))]
    for _ in range(rng.randint(0, 2)):
        if leaves:
            leaves.insert(rng.randrange(len(leaves)), rng.choice(leaves))
    return bracketed(Cat, leaves, rng)


def test_a_sequence_without_steps_keeps_every_argument_in_order(fuzz):
    def holds(e, rng):
        kept = [normalise(leaf) for leaf in flat_args(Cat, e) if normalise(leaf) != n(0)]
        expected = n(0) if not kept else kept[0] if len(kept) == 1 else Cat(*kept)
        return normalise(e) == expected or f"{normalise(e)!r}, expected {expected!r}"

    fuzz.check(cat_and_leaves, holds)


def seq_and_leaves(rng):
    leaves = [rng.choice([x, y, z, n(0), n(9), sin(x), Add(x, y)]) for _ in range(rng.randint(0, 7))]
    return bracketed(Seq, leaves, rng)


def test_an_idempotent_sequence_merges_only_neighbours(fuzz):
    def holds(e, rng):
        kept = [normalise(leaf) for leaf in flat_args(Seq, e) if leaf != n(0)]
        kept = [arg for arg, _ in groupby(kept)]
        if n(9) in kept:
            expected = n(9)
        else:
            expected = n(0) if not kept else kept[0] if len(kept) == 1 else Seq(*kept)
        return normalise(e) == expected or f"{normalise(e)!r}, expected {expected!r}"

    fuzz.check(seq_and_leaves, holds)


def boolean_value(e, at):
    if e in at:
        return at[e]
    if e == true or e == false:
        return e == true
    args = [boolean_value(arg, at) for arg in e.args]
    if e.head == And:
        return all(args)
    if e.head == Or:
        return any(args)
    if e.head == Xor:
        return sum(args) % 2 == 1
    if e.head == Not:
        return not args[0]
    raise ValueError(f"no value for {e!r}")


def test_normalising_keeps_the_value_of_a_boolean_expression(fuzz):
    def boolean(rng):
        return tree(rng, 4, lambda rng: rng.choice([p, q, r, true, false]), [And, Or, Xor, Not])

    def holds(e, rng):
        normal = normalise(e)
        for values in product([False, True], repeat=3):
            at = dict(zip([p, q, r], values))
            if boolean_value(normal, at) != boolean_value(e, at):
                return f"normalises to {normal!r}, which differs at {at}"
        return True

    fuzz.check(boolean, holds)


def number_value(e, at, pair=None):
    if e.is_literal:
        return Fraction(e.value)
    if e.is_symbol:
        return at[e]
    args = [number_value(arg, at, pair) for arg in e.args]
    if e.head == Add:
        return sum(args, Fraction(0))
    if e.head == Mul:
        product_ = Fraction(1)
        for arg in args:
            product_ *= arg
        return product_
    if e.head == Pow:
        return args[0] ** int(args[1])
    if e.head == Max:
        return max(args, default=Fraction(0))
    if e.head == Pair:
        return pair[int(args[0])][int(args[1])]
    raise ValueError(f"no value for {e!r}")


def test_normalising_keeps_the_value_of_a_polynomial(fuzz):
    def holds(e, rng):
        normal = normalise(e)
        for _ in range(3):
            at = {s: Fraction(rng.randint(-9, 9), rng.randint(1, 4)) for s in (x, y, z)}
            if number_value(normal, at) != number_value(e, at):
                return f"normalises to {normal!r}, which differs at {at}"
        return True

    fuzz.check(polynomial, holds)


PROPERTY_NAMES = [
    "is_associative", "is_commutative", "identity_element", "absorbing_element", "repetition", "applied_twice",
]
EVERY_SUBSET = [list(subset) for size in range(7) for subset in combinations(PROPERTY_NAMES, size)]


def polynomial(rng):
    return tree(rng, 4, lambda rng: rng.choice([x, y, z, n(0), n(1), n(-1), n(2)]), [Add, Mul])


def test_every_subset_of_properties_keeps_the_value_of_a_polynomial_and_normalising_twice_changes_nothing(fuzz):
    def holds(e, rng):
        at = {s: Fraction(rng.randint(-9, 9), rng.randint(1, 4)) for s in (x, y, z)}
        for names in EVERY_SUBSET:
            once = normalise(e, only_properties=names)
            twice = normalise(once, only_properties=names)
            if twice != once:
                return f"with {names}, {once!r} normalises again to {twice!r}"
            if number_value(once, at) != number_value(e, at):
                return f"with {names}, normalises to {once!r}, which differs at {at}"
        return True

    fuzz.check(polynomial, holds)


def test_every_subset_of_properties_normalises_anything_once_for_all(fuzz):
    def holds(e, rng):
        for names in EVERY_SUBSET:
            once = normalise(e, only_properties=names)
            twice = normalise(once, only_properties=names)
            if twice != once:
                return f"with {names}, {once!r} normalises again to {twice!r}"
        return True

    fuzz.check(anything, holds)


def pair_table(rng, size=5):
    table = [[None] * size for _ in range(size)]
    for a in range(size):
        for b in range(a, size):
            if a == b:
                value = a
            elif a == 0:
                value = b
            elif a == 1 or b == 1:
                value = 1
            else:
                value = rng.randrange(size)
            table[a][b] = table[b][a] = Fraction(value)
    return table


def test_normalising_keeps_the_value_of_a_pair_and_a_maximum(fuzz):
    def expression(rng):
        return tree(rng, 4, lambda rng: rng.choice([x, y, z, *map(n, range(5))]), [Pair, Max])

    def holds(e, rng):
        normal = normalise(e)
        for _ in range(4):
            table = pair_table(rng)
            at = {s: Fraction(rng.randrange(5)) for s in (x, y, z)}
            if number_value(normal, at, table) != number_value(e, at, table):
                return f"normalises to {normal!r}, which differs at {at} with {table}"
        return True

    fuzz.check(expression, holds)


_sort_key = cmp_to_key(_compare_expressions)


def normalise_with_the_step_loop_of_main(e, ask=None):
    ask = ask or (lambda condition: False)

    def literal_or_steps(head, args):
        literal = evaluate(head, args)
        return steps_of_main(head, args, has_a_value) if literal is None else literal

    walk = bottom_up_every_node(literal_or_steps)

    def holds(condition):
        condition = walk(condition)
        return condition == true or ask(condition) is True

    def has_a_value(e):
        return _has_a_value(e, holds)

    return walk(e)


def steps_of_main(head, args, has_a_value):
    properties = head.properties
    commutative = properties.is_commutative
    if properties.is_associative or len(args) == 2:
        args = steps_until_unchanged(head, args, commutative, has_a_value)
        if len(args) == 1:
            return args[0]
        if not args and properties.identity_element is not None:
            return properties.identity_element
    if commutative:
        args = sorted(args, key=_sort_key)
    return head(*args)


def steps_until_unchanged(head, args, commutative, has_a_value):
    seen_before = set()
    while True:
        if commutative:
            args = sorted(args, key=_sort_key)
        if tuple(args) in seen_before:
            raise RuntimeError(f"the steps for {head!r} never stop changing {args!r}")
        seen_before.add(tuple(args))
        args_after_steps = args
        for name, value in head.properties:
            args_after_steps = step_of_main(name, value, args_after_steps, has_a_value)
        if args_after_steps == args:
            return args
        args = args_after_steps


def step_of_main(name, value, args, has_a_value):
    if name == "absorbing_element":
        new_args = [value] if value in args else args
        removed = set(args) - set(new_args)
        return new_args if all(map(has_a_value, removed)) else args
    if name == "identity_element":
        copies_to_keep = lambda arg, copies: 0 if arg == value else copies
    elif name == "repetition" and value.args[2] == value.args[1]:
        copies_to_keep = lambda arg, copies: min(copies, 1)
    else:
        return args
    new_args = []
    for arg, equal_args in groupby(args):
        copies = len(list(equal_args))
        kept = copies_to_keep(arg, copies)
        new_args += [arg] * (copies if kept == 0 and not has_a_value(arg) else kept)
    return new_args


def anything_but_add_and_mul(rng):
    if rng.random() < 0.3:
        return tree(rng, 3, lambda rng: rng.choice([p, q, r, true, false]), [And, Or, Xor, Not])
    return tree(rng, 4, partial_leaf, [head for head in number_heads if head not in (Add, Mul)])


def test_normalise_gives_what_the_step_loop_of_main_gives_without_add_and_mul_and_applied_twice(fuzz):
    def holds(e, rng):
        ask = rng.choice([None, lambda condition: condition == Ne(x, 0), lambda condition: True])
        expected = normalise_with_the_step_loop_of_main(e, ask)
        got = normalise(e, ask, without_properties=["applied_twice"])
        return got == expected or f"normalises to {got!r}, the step loop of main gives {expected!r}"

    fuzz.check(anything_but_add_and_mul, holds)


class TooLargeToCompare(Exception):
    pass


def without_rounding_noise(value):
    size = abs(value)
    if size != 0 and not 1e-5 < size < 1e5:
        raise TooLargeToCompare
    real = 0.0 if abs(value.real) <= 1e-12 * size else value.real
    imag = 0.0 if abs(value.imag) <= 1e-12 * size else value.imag
    return complex(real, imag)


def power_value(e, at):
    if e.is_literal:
        return complex(e.value)
    if e.is_symbol:
        return at[e]
    args = [power_value(arg, at) for arg in e.args]
    if None in args:
        return None
    if e.head == Add:
        return without_rounding_noise(sum(args, 0j))
    if e.head == Mul:
        product_ = 1 + 0j
        for arg in args:
            product_ = without_rounding_noise(product_ * arg)
        return product_
    if e.head == re:
        return complex(args[0].real)
    if e.head == Pow:
        base, exponent = args
        if base == 0:
            return 0j if exponent.real > 0 else None
        try:
            if exponent.imag == 0 and exponent.real == int(exponent.real) and abs(exponent.real) < 100:
                power = base ** int(exponent.real)
            else:
                power = cmath.exp(exponent * cmath.log(base))
        except OverflowError:
            raise TooLargeToCompare from None
        if power == 0:
            raise TooLargeToCompare
        return without_rounding_noise(power)
    raise ValueError(f"no value for {e!r}")


ORDERINGS = {Lt: float.__lt__, Gt: float.__gt__, Le: float.__le__, Ge: float.__ge__}


def condition_value(condition, at):
    if condition == true or condition == false:
        return condition == true
    if condition.is_atom:
        return None
    if condition.head in (And, Or, Not):
        args = [condition_value(arg, at) for arg in condition.args]
        if None in args:
            return None
        return {And: all, Or: any, Not: lambda args: not args[0]}[condition.head](args)
    if condition.head not in (Eq, Ne, IsInteger, *ORDERINGS):
        return None
    args = [power_value(arg, at) for arg in condition.args]
    if None in args:
        return None
    if condition.head == IsInteger:
        return args[0].imag == 0 and args[0].real == round(args[0].real)
    if condition.head in ORDERINGS:
        if args[0].imag != 0 or args[1].imag != 0:
            return None
        return ORDERINGS[condition.head](args[0].real, args[1].real)
    return (args[0] == args[1]) == (condition.head == Eq)


def known_at(at):
    def ask(condition):
        try:
            return condition_value(condition, at)
        except (TooLargeToCompare, ValueError):
            return None

    return ask


def powers(rng):
    half = Rational(1, 2)
    leaves = [x, y, z, x, y, n(0), n(1), n(-1), n(2), n(-2), n(3), half, Rational(-1, 2)]
    return tree(rng, 4, lambda rng: rng.choice(leaves), [Pow, Pow, Mul])


def same_value(e, normal, at):
    try:
        expected, got = power_value(e, at), power_value(normal, at)
    except TooLargeToCompare:
        return True
    if expected is None or got is None:
        return expected is None and got is None
    return abs(got - expected) <= 1e-9 * max(1, abs(expected))


def test_normalising_powers_keeps_their_value_and_the_points_where_they_have_none(fuzz):
    def holds(e, rng):
        normal = normalise(e)
        for _ in range(6):
            at = {s: complex(rng.choice([-2, -1, -0.5, 0, 0, 0.5, 1, 2, 3])) for s in (x, y, z)}
            if not same_value(e, normal, at):
                return f"normalises to {normal!r}, which differs at {at}"
            where_known = normalise(e, known_at(at))
            if not same_value(e, where_known, at):
                return f"normalises to {where_known!r} with what holds at {at}, which differs there"
        return True

    fuzz.check(powers, holds)


def test_normalising_powers_twice_is_normalising_once_whatever_ask_answers(fuzz):
    def holds(e, rng):
        at = {s: complex(rng.choice([-2, -1, 0, 0.5, 1, 2])) for s in (x, y, z)}
        for ask in (None, lambda condition: condition == Ne(x, 0), lambda condition: True, known_at(at)):
            once = normalise(e, ask)
            twice = normalise(once, ask)
            if twice != once:
                return f"{once!r} normalises again to {twice!r}"
        return True

    fuzz.check(powers, holds)
