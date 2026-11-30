from fractions import Fraction

import pytest

from conftest import Fuzz
from exprcore._core import declare_kind
from exprcore.functions import Lambda
from exprcore.logic import And, Not, Or, false, true
from exprcore.normalising import _normalise_in_python, normalise
from exprcore.properties import declare_properties, declare_property
from exprcore.property_steps import step
from exprcore_numbers import (
    Add, BoolKind, Eq, Lt, Many, Mul, Ne, NumberKind, Pow, declare_function, log, sin,
)

x, y, z = (NumberKind(name) for name in "xyz")
p, q = BoolKind("p"), BoolKind("q")
n = NumberKind


def head(name, kind=NumberKind, domain=true):
    return declare_function(name, Many(kind), returns=kind, domain=domain)


declare_property("differential_period")
declare_property("differential_inverse")
declare_property("is_differential_sorted_pairs")
declare_property("is_differential_doubling")
declare_property("is_differential_swinging")
declare_property("is_differential_nesting")


@step("differential_period", per_argument=True)
def _keep_copies_modulo(arg, copies, period):
    return copies % period


@step("differential_inverse", commutative_only=True)
def _cancel_inverses(head, args, inverse):
    for arg in args:
        if inverse(arg) in args:
            return [other for other in args if other not in (arg, inverse(arg))]
    return args


@step("is_differential_sorted_pairs")
def _drop_the_first_of_a_decreasing_pair(head, args):
    for i in range(len(args) - 1):
        if repr(args[i]) > repr(args[i + 1]):
            return args[:i] + args[i + 1:]
    return args


@step("is_differential_doubling", per_argument=True)
def _two_copies_of_a_literal(arg, copies):
    return 2 if arg.is_literal and copies == 1 else (0 if arg == n(1) else copies)


@step("is_differential_swinging")
def _swap_two_and_three(head, args):
    if n(2) in args:
        return [n(3) if arg == n(2) else arg for arg in args]
    return [n(2) if arg == n(3) else arg for arg in args]


@step("is_differential_nesting")
def _nest_the_first_two(head, args):
    if len(args) > 4:
        return [head(*args[:2]), *args[2:]]
    if n(9) in args and len(args) == 3:
        raise ArithmeticError("nine among three")
    return args


undo = declare_function("DiffUndo", NumberKind, returns=NumberKind, domain=true)
Bag = head("DiffBag")
declare_properties(
    Bag, is_associative=True, is_commutative=True, identity_element=0, absorbing_element=9,
    is_idempotent=True,
)
Seq = head("DiffSeq")
declare_properties(Seq, is_associative=True, identity_element=0, absorbing_element=9, is_idempotent=True)
Cat = head("DiffCat")
declare_properties(Cat, is_associative=True, identity_element=0)
Pair = declare_function("DiffPair", NumberKind, NumberKind, returns=NumberKind, domain=true)
declare_properties(Pair, is_commutative=True, identity_element=0, absorbing_element=1, is_idempotent=True)
Plain = head("DiffPlain")
Tally = head("DiffTally")
declare_properties(
    Tally, is_associative=True, is_commutative=True, differential_inverse=undo, identity_element=0,
)
Climb = head("DiffClimb")
declare_properties(Climb, is_associative=True, is_differential_sorted_pairs=True, absorbing_element=9)
Twice = head("DiffTwice")
declare_properties(Twice, is_associative=True, is_commutative=True, is_differential_doubling=True)
Odd = head("DiffOdd")
declare_properties(Odd, is_commutative=True, differential_period=2, identity_element=0)
Xor = head("DiffXor", BoolKind)
declare_properties(Xor, is_associative=True, is_commutative=True, identity_element=false, differential_period=2)
Swing = head("DiffSwing")
declare_properties(Swing, is_associative=True, is_differential_swinging=True)
Nest = head("DiffNest")
declare_properties(Nest, is_associative=True, is_differential_nesting=True, identity_element=0)
Complex = declare_kind("DiffComplex", literals=complex)
Spin = declare_function("DiffSpin", Many(Complex), returns=Complex, domain=true)
declare_properties(Spin, is_associative=True, is_commutative=True, identity_element=Complex(0j))
Listed = declare_kind("DiffListed", literals=list)
Join = declare_function("DiffJoin", Many(Listed), returns=Listed, domain=true)
declare_properties(Join, is_associative=True)
t = NumberKind("t")
reciprocal = declare_function("DiffReciprocal", t, returns=NumberKind, domain=Ne(t, 0))
square = Lambda(t, t * t)
partial = Lambda(t, log(t))

number_heads = [
    Add, Mul, Bag, Seq, Cat, Pair, Plain, Tally, Climb, Twice, Odd, Swing, Nest,
    sin, log, undo, reciprocal, Pow,
]
boolean_heads = [And, Or, Xor, Not]


def number_leaf(rng):
    return rng.choice([
        x, y, z, x, y, n(0), n(1), n(2), n(9), n(-1), n(Fraction(1, 2)),
        log(x), log(y), sin(x), reciprocal(x), square(x), partial(y), undo(x), Pow(x, -1),
    ])


def boolean_leaf(rng):
    roll = rng.random()
    if roll < 0.15:
        return rng.choice([Lt, Eq, Ne])(number_tree(rng, 2), number_tree(rng, 1))
    return rng.choice([p, q, true, false])


def tree(rng, depth, leaf, heads):
    if depth == 0 or rng.random() < 0.25:
        return leaf(rng)
    f = rng.choice(heads)
    inputs = f.kind.inputs
    if inputs[-1].family is Many:
        arity = rng.choice([0, 1, 2, 2, 3, 3, 4, 5])
    else:
        arity = len(inputs)
    return f(*(tree(rng, depth - 1, leaf, heads) for _ in range(arity)))


def number_tree(rng, depth=4):
    return tree(rng, depth, number_leaf, number_heads)


def complex_leaf(rng):
    return Complex(rng.choice([0j, 1j, 2j, 1 + 0j]))


def listed_leaf(rng):
    return rng.choice([Listed([1]), Listed("a"), Listed("b")])


def odd_kinds(rng):
    roll = rng.random()
    if roll < 0.5:
        return tree(rng, 3, complex_leaf, [Spin])
    if roll < 0.8:
        return tree(rng, 3, listed_leaf, [Join])
    return Plain(number_tree(rng, 2), Pow(x, tree(rng, 2, listed_leaf, [Join]) and n(2)))


def anything(rng):
    roll = rng.random()
    if roll < 0.2:
        return tree(rng, 3, boolean_leaf, boolean_heads)
    if roll < 0.25:
        return odd_kinds(rng)
    return number_tree(rng, rng.choice([2, 3, 4, 5]))


def known_functions():
    def nothing(condition):
        return False

    def everything(condition):
        return True

    def x_is_not_zero(condition):
        return condition == Ne(x, 0)

    def by_text(condition):
        return len(repr(condition)) % 3 == 0

    def truthy_but_not_true(condition):
        return 1

    def raising_for_y(condition):
        if "y" in repr(condition):
            raise LookupError(f"nothing known about {condition!r}")
        return True

    return [None, nothing, everything, x_is_not_zero, by_text, truthy_but_not_true, raising_for_y]


KNOWN = known_functions()


def outcome(normaliser, e, known):
    try:
        result = normaliser(e, known)
    except Exception as error:
        return f"raises {type(error).__name__}: {error}"
    return f"{result!r} of kind {result.kind!r}"


def the_same(e, rng):
    for known in KNOWN:
        rust, python = outcome(normalise, e, known), outcome(_normalise_in_python, e, known)
        if rust != python:
            return f"with known={known and known.__name__}, Rust gives {rust}, Python gives {python}"
    return True


@pytest.mark.fuzz
def test_normalise_in_rust_gives_what_normalise_in_python_gives(fuzz):
    fuzz.check(anything, the_same)


def test_normalise_in_rust_gives_what_normalise_in_python_gives_on_fixed_examples(request):
    Fuzz(20261130, 300, request.node.nodeid).check(anything, the_same)


def test_an_unhashable_literal_raises_the_error_python_raises():
    e = Join(Listed([1]), Listed("a"))
    assert outcome(normalise, e, None) == outcome(_normalise_in_python, e, None)
